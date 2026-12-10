"""Workspace credit accounting. A unique sequence serializes competing writers on standalone MongoDB."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator
from pymongo.errors import DuplicateKeyError

from personascore.general.backend.billing.catalog import STARTER
from personascore.general.backend.config import ModelEffort
from personascore.general.backend.llm.judges import JudgeConfiguration
from personascore.general.backend.store.database_types import Db
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend.credits import CreditAmount
from personascore.ontology.backend.ids import JobId, ProjectId, WorkspaceId
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.stored import now

Tier = Literal["standard", "premium"]
EntryKind = Literal["grant", "reserve", "settle", "purchase"]


class BillingConflictError(Exception):
    """The quoted work cannot be purchased on the terms presented."""


def _from_millicredits(row: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    """Read credit amounts stored as integer thousandths."""
    return {**row, **{key: Decimal(row[f"{key}_millicredits"]) / 1000 for key in fields}}


def _to_millicredits(row: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    stored = dict(row)
    for key in fields:
        amount = stored.pop(key)
        stored[f"{key}_millicredits"] = int(amount * 1000)
    return stored


class Entry(BaseModel):
    """Immutable financial movement plus the resulting available balance."""

    workspace_id: WorkspaceId = Field(description="Workspace that owns this balance.")
    project_id: ProjectId | None = Field(default=None, description="Project whose job used the credits.")
    sequence: int = Field(description="Contiguous workspace ledger position.")
    key: str = Field(description="Unique operation, allowing safe redelivery.")
    kind: EntryKind = Field(description="Grant, purchase, reservation or settlement.")
    delta: CreditAmount = Field(description="Signed change to spendable credits.")
    balance: CreditAmount = Field(ge=0, description="Spendable credits after this movement.")
    free_available: bool = Field(description="Whether the first research entitlement is available.")
    created_at: datetime = Field(default_factory=now, description="UTC time of the movement.")
    charged: CreditAmount = Field(default=Decimal(0), description="Final usage on settlement.")
    grant_reason: str | None = Field(default=None, description="Internal operator note for a complimentary grant.")

    @classmethod
    def from_record(cls, row: dict[str, Any]) -> Entry:
        """Read a ledger movement stored in integer thousandths."""
        return cls.model_validate(_from_millicredits(row, ("delta", "balance", "charged")))

    def record(self) -> dict[str, Any]:
        """Encode the ledger movement in integer thousandths."""
        return _to_millicredits(self.model_dump(), ("delta", "balance", "charged"))


class Quote(ProjectDocument):
    """Server-issued terms, including the exact participants and grader the worker will use."""

    job_id: JobId = Field(description="Job identifier reserved for the work these terms authorize.")
    subject: str = Field(description="Page address, persona id, or an AI improvement's terms.")
    action: Literal["research", "score", "improve"] = Field(description="Kind of work.")
    judge_id: str | None = Field(default=None, description="Workspace Judge selected for this quote or run.")
    judge_name: str | None = Field(default=None, description="Judge display name when the work was quoted.")
    judge_revision: int | None = Field(default=None, description="Workspace definition revision at quotation.")
    price_version: str | None = Field(default=None, description="Published pricing snapshot at quotation.")
    judge: JudgeConfiguration | None = Field(default=None, description="Grading configuration pinned at quotation.")
    tier: Tier = Field(default="standard", description="Selected grading tier.")
    scorecard_revision_ids: list[str] = Field(default_factory=list, description="Sorted ids pinned at quotation.")
    model: str = Field(description="Configured model at quotation.")
    effort: ModelEffort = Field(description="Grading effort at quotation.")
    repeats: int = Field(ge=1, description="Maximum charged repetitions per persona.")
    gradings: int = Field(default=0, ge=0, description="For an AI improvement: the most gradings it may make.")
    unit: CreditAmount = Field(ge=0, description="Price per evaluation or research packet.")
    maximum: CreditAmount = Field(ge=0, description="Maximum charge.")
    free: bool = Field(description="Whether this quote uses the research entitlement.")
    catalog: str = Field(description="Price book version.")
    expires: datetime = Field(description="Last time the quote may be accepted.")

    def to_record(self) -> dict[str, Any]:
        """Store the exact accepted amounts as integer thousandths."""
        return _to_millicredits(super().to_record(), ("unit", "maximum"))

    @model_validator(mode="before")
    @classmethod
    def _decode_amounts(cls, row: object) -> object:
        return _from_millicredits(row, ("unit", "maximum")) if isinstance(row, dict) and "unit_millicredits" in row else row


class QuoteRepository(ScopedRepository[Quote]):
    """Quotes can only be redeemed inside the issuing project."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, "billing_quotes", Quote)

    async def ensure_indexes(self) -> None:
        """Index job IDs for reservation settlement and billing history."""
        await super().ensure_indexes()
        await self._coll.create_index([("workspace_id", 1), ("project_id", 1), ("job_id", 1)], unique=True)

    async def for_jobs(self, scope: ProjectScope, job_ids: list[str]) -> list[Quote]:
        """Find the terms for these jobs, including a reservation whose job insert failed."""
        return await self._find(scope, {"job_id": {"$in": job_ids}})


class WalletRepository:
    """Append-only ledger with optimistic serialization and permanent idempotency keys."""

    def __init__(self, db: Db) -> None:
        self._entries = db["credit_ledger"]

    async def ensure_indexes(self) -> None:
        """One winner per sequence and per logical operation."""
        await self._entries.create_index([("workspace_id", 1), ("sequence", -1)], unique=True)
        await self._entries.create_index([("workspace_id", 1), ("key", 1)], unique=True)
        await self._entries.create_index([("kind", 1), ("closed", 1), ("created_at", 1)])

    async def history(self, scope: WorkspaceScope, limit: int = 100, *, before: int | None = None) -> list[Entry]:
        """Newest entries first, with a stable sequence cursor."""
        where = scope.filter() | ({"sequence": {"$lt": before}} if before is not None else {})
        return [Entry.from_record(d) async for d in self._entries.find(where).sort("sequence", -1).limit(limit)]

    async def activity(self, scope: WorkspaceScope, limit: int = 100, *, before: int | None = None) -> list[Entry]:
        """Newest grants, purchases and reservations first: every entry but settlements, which belong to a job.

        The score history shows a job at its reservation and joins the settlement to it (`settlements`), so a
        settlement must not take a place on a page. The cursor is the sequence, as in `history`.
        """
        where: dict[str, object] = {**scope.filter(), "kind": {"$ne": "settle"}}
        if before is not None:
            where["sequence"] = {"$lt": before}
        return [Entry.from_record(d) async for d in self._entries.find(where).sort("sequence", -1).limit(limit)]

    async def settlements(self, scope: WorkspaceScope, job_ids: list[str]) -> dict[str, Entry]:
        """The settlement of each of these jobs that has one, by job id (a settlement's key is `settle:<job id>`)."""
        keys = [f"settle:{job_id}" for job_id in job_ids]
        rows = self._entries.find(scope.filter() | {"kind": "settle", "key": {"$in": keys}})
        found: dict[str, Entry] = {}
        async for row in rows:
            entry = Entry.from_record(row)
            found[entry.key.removeprefix("settle:")] = entry
        return found

    async def open(self, scope: WorkspaceScope, *, starter_scores: int = STARTER) -> Entry:
        """Grant starter usage once, including for workspaces created before billing."""
        rows = await self.history(scope, 1)
        return rows[0] if rows else await self.post(scope, "starter", "grant", starter_scores, free_change=1)

    async def get(self, scope: WorkspaceScope, key: str) -> Entry | None:
        """Find a previous operation without revealing another tenant's ledger."""
        row = await self._entries.find_one({**scope.filter(), "key": key})
        return Entry.from_record(row) if row else None

    async def post(
        self,
        scope: WorkspaceScope,
        key: str,
        kind: EntryKind,
        delta: Decimal | int,
        *,
        project_id: str | None = None,
        free_change: int = 0,
        charged: Decimal | int = 0,
        grant_reason: str | None = None,
    ) -> Entry:
        """Atomically validate funds and append. Recompute from the new head when another writer wins."""
        while True:
            rows = await self.history(scope, 1)
            previous = rows[0] if rows else None
            existing = await self.get(scope, key)
            if existing:
                if kind == "reserve":
                    raise BillingConflictError("This quote has already been used.")
                return existing
            balance = (previous.balance if previous else 0) + delta
            free = int(previous.free_available if previous else False) + free_change
            if free not in (0, 1):
                raise BillingConflictError("The free research allowance changed. Refresh the quote.")
            if balance < 0:
                raise BillingConflictError(f"This workspace needs {-balance} more credits.")
            entry = Entry(
                workspace_id=scope.workspace_id,
                project_id=project_id,
                sequence=previous.sequence + 1 if previous else 1,
                key=key,
                kind=kind,
                delta=Decimal(delta),
                balance=Decimal(balance),
                free_available=bool(free),
                charged=Decimal(charged),
                grant_reason=grant_reason,
            )
            try:
                await self._entries.insert_one({**entry.record(), "_id": f"{scope.workspace_id}:{entry.sequence}"})
                return entry
            except DuplicateKeyError:
                continue

    async def outstanding(self, cutoff: datetime, scope: ProjectScope | None) -> list[Entry]:
        """Unreconciled older reservations; unscoped iteration is exclusively for the worker sweep."""
        where = {"kind": "reserve", "closed": {"$ne": True}, "created_at": {"$lt": cutoff}}
        return [Entry.from_record(d) async for d in self._entries.find(where | (scope.filter() if scope else {}))]

    async def close_hold(self, scope: ProjectScope, key: str) -> None:
        """Mark the reservation reconciled only after its immutable settlement exists."""
        await self._entries.update_one({**scope.filter(), "key": key, "kind": "reserve"}, {"$set": {"closed": True}})
