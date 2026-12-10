"""Workspace score accounting. A unique sequence serializes competing writers on standalone MongoDB."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, model_validator
from pymongo.errors import DuplicateKeyError

from personascore.general.backend.billing.catalog import STARTER
from personascore.general.backend.config import ModelEffort
from personascore.general.backend.llm.judges import JudgeConfiguration
from personascore.general.backend.store.mongo import Db
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend.ids import OrgId, ProjectId
from personascore.ontology.backend.scope import OrgScope, ProjectScope
from personascore.ontology.backend.stored import now

Tier = Literal["standard", "premium"]
EntryKind = Literal["grant", "reserve", "settle", "purchase"]


class BillingConflictError(Exception):
    """The quoted work cannot be purchased on the terms presented."""


ScoreAmount = Annotated[Decimal, Field(decimal_places=3, allow_inf_nan=False)]


def _from_milliscores(row: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    """Existing ledger and quote records predate fractional prices and contain whole scores."""
    if row.get("score_scale") != 1000:
        return row
    return {**row, **{key: Decimal(row[f"{key}_milliscores"]) / 1000 for key in fields}}


def _to_milliscores(row: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    stored = {**row, "score_scale": 1000}
    for key in fields:
        amount = stored.pop(key)
        stored[f"{key}_milliscores"] = int(amount * 1000)
        # A worker from before fractional pricing can still read whole-score records during rollout.
        if amount == int(amount):
            stored[key] = int(amount)
    return stored


class Entry(BaseModel):
    """Immutable financial movement plus the resulting available balance."""

    org_id: OrgId = Field(description="Workspace that owns this balance.")
    project_id: ProjectId | None = Field(default=None, description="Project whose job used the scores.")
    sequence: int = Field(description="Contiguous workspace ledger position.")
    key: str = Field(description="Unique operation, allowing safe redelivery.")
    kind: EntryKind = Field(description="Grant, purchase, reservation or settlement.")
    delta: ScoreAmount = Field(description="Signed change to spendable scores.")
    balance: ScoreAmount = Field(ge=0, description="Spendable scores after this movement.")
    free_available: bool = Field(description="Whether the first research entitlement is available.")
    created_at: datetime = Field(default_factory=now, description="UTC time of the movement.")
    charged: ScoreAmount = Field(default=Decimal(0), description="Final usage on settlement.")
    grant_reason: str | None = Field(default=None, description="Internal operator note for a complimentary grant.")

    @classmethod
    def from_record(cls, row: dict[str, Any]) -> Entry:
        """Read a whole-score or scaled integer ledger movement."""
        return cls.model_validate(_from_milliscores(row, ("delta", "balance", "charged")))

    def record(self) -> dict[str, Any]:
        """Encode the ledger movement in integer thousandths."""
        return _to_milliscores(self.model_dump(), ("delta", "balance", "charged"))


class Quote(ProjectDocument):
    """Server-issued terms, including the exact participants and grader the worker will use."""

    subject: str = Field(description="Page address, persona id, or an optimization's terms.")
    action: Literal["research", "score", "optimize"] = Field(description="Kind of work.")
    judge_id: str | None = Field(default=None, description="Workspace Judge selected for this quote or run.")
    judge_name: str | None = Field(default=None, description="Judge display name when the work was quoted.")
    judge_revision: int | None = Field(default=None, description="Workspace definition revision at quotation.")
    price_version: str | None = Field(default=None, description="Published pricing snapshot at quotation.")
    judge: JudgeConfiguration | None = Field(default=None, description="Grading configuration pinned at quotation.")
    tier: Tier = Field(default="standard", description="Selected grading tier.")
    scorecard_ids: list[str] = Field(default_factory=list, description="Sorted ids pinned at quotation.")
    model: str = Field(description="Configured model at quotation.")
    effort: ModelEffort = Field(description="Grading effort at quotation.")
    repeats: int = Field(ge=1, description="Maximum charged repetitions per persona.")
    gradings: int = Field(default=0, ge=0, description="For an optimization: the most gradings it may make.")
    unit: ScoreAmount = Field(ge=0, description="Price per evaluation or research packet.")
    maximum: ScoreAmount = Field(ge=0, description="Maximum charge.")
    free: bool = Field(description="Whether this quote uses the research entitlement.")
    catalog: str = Field(description="Price book version.")
    expires: datetime = Field(description="Last time the quote may be accepted.")

    def to_mongo(self) -> dict[str, Any]:
        """Store the exact accepted amounts as integer thousandths."""
        return _to_milliscores(super().to_mongo(), ("unit", "maximum"))

    @model_validator(mode="before")
    @classmethod
    def _decode_amounts(cls, row: object) -> object:
        return _from_milliscores(row, ("unit", "maximum")) if isinstance(row, dict) else row


class QuoteRepository(ScopedRepository[Quote]):
    """Quotes can only be redeemed inside the issuing project."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, "score_quotes", Quote)

    async def many(self, scope: ProjectScope, quote_ids: list[str]) -> list[Quote]:
        """The project's quotes among `quote_ids`, in no particular order, for describing jobs in the history."""
        return await self._find(scope, {"_id": {"$in": quote_ids}})


class WalletRepository:
    """Append-only ledger with optimistic serialization and permanent idempotency keys."""

    def __init__(self, db: Db) -> None:
        self._entries = db["score_ledger"]

    async def ensure_indexes(self) -> None:
        """One winner per sequence and per logical operation."""
        await self._entries.create_index([("org_id", 1), ("sequence", -1)], unique=True)
        await self._entries.create_index([("org_id", 1), ("key", 1)], unique=True)
        await self._entries.create_index([("kind", 1), ("closed", 1), ("created_at", 1)])

    async def history(self, scope: OrgScope, limit: int = 100, *, before: int | None = None) -> list[Entry]:
        """Newest entries first, with a stable sequence cursor."""
        where = scope.filter() | ({"sequence": {"$lt": before}} if before is not None else {})
        return [Entry.from_record(d) async for d in self._entries.find(where).sort("sequence", -1).limit(limit)]

    async def activity(self, scope: OrgScope, limit: int = 100, *, before: int | None = None) -> list[Entry]:
        """Newest grants, purchases and reservations first: every entry but settlements, which belong to a job.

        The score history shows a job at its reservation and joins the settlement to it (`settlements`), so a
        settlement must not take a place on a page. The cursor is the sequence, as in `history`.
        """
        where: dict[str, object] = {**scope.filter(), "kind": {"$ne": "settle"}}
        if before is not None:
            where["sequence"] = {"$lt": before}
        return [Entry.from_record(d) async for d in self._entries.find(where).sort("sequence", -1).limit(limit)]

    async def settlements(self, scope: OrgScope, job_ids: list[str]) -> dict[str, Entry]:
        """The settlement of each of these jobs that has one, by job id (a settlement's key is `settle:<job id>`)."""
        keys = [f"settle:{job_id}" for job_id in job_ids]
        rows = self._entries.find(scope.filter() | {"kind": "settle", "key": {"$in": keys}})
        found: dict[str, Entry] = {}
        async for row in rows:
            entry = Entry.from_record(row)
            found[entry.key.removeprefix("settle:")] = entry
        return found

    async def open(self, scope: OrgScope, *, starter_scores: int = STARTER) -> Entry:
        """Grant starter usage once, including for workspaces created before billing."""
        rows = await self.history(scope, 1)
        return rows[0] if rows else await self.post(scope, "starter", "grant", starter_scores, free_change=1)

    async def get(self, scope: OrgScope, key: str) -> Entry | None:
        """Find a previous operation without revealing another tenant's ledger."""
        row = await self._entries.find_one({**scope.filter(), "key": key})
        return Entry.from_record(row) if row else None

    async def post(
        self,
        scope: OrgScope,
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
                raise BillingConflictError(f"This workspace needs {-balance} more scores.")
            entry = Entry(
                org_id=scope.org_id,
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
                await self._entries.insert_one({**entry.record(), "_id": f"{scope.org_id}:{entry.sequence}"})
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
