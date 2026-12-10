# pyright: strict
"""The workspace's billing history as a founder reads it: one row per job, plus the credits added to the workspace.

The ledger (store/wallet.py) records a job twice: a reservation of the quoted maximum when it starts and a
settlement returning what was not delivered when it ends. Shown as they are, a founder saw "Job reservation -6"
and "Completed · 3 credits used +3" as two unrelated lines, linked to the word "Project". This module joins each
reservation to its settlement and names what ran and where, for display only; the ledger is unchanged.
"""

from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from personascore.general.backend.billing.usage import Action
from personascore.general.backend.store import Store
from personascore.general.backend.store.wallet import Entry, Quote
from personascore.ontology.backend.credits import CreditText
from personascore.ontology.backend.ids import ProjectId
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope

ActivityKind = Literal["grant", "purchase", "job"]
"""Granted credits, a bought pack, or one job's use of credits."""

_ADDED: dict[str, ActivityKind] = {"grant": "grant", "purchase": "purchase", "reserve": "job"}


class Activity(BaseModel):
    """One line of the billing history: credits added to the workspace, or one job and what it cost."""

    sequence: int = Field(description="Ledger position of the row's first entry; pass it as `before` for older rows.")
    kind: ActivityKind = Field(description="Granted credits, a pack purchase, or a job.")
    created_at: datetime = Field(description="When the credits were added or the job reserved them.")
    credit_change: CreditText = Field(
        description="Net change to the balance: added credits, a finished job's cost, or a running job's hold."
    )
    settled: bool = Field(description="False while a job still holds its reservation; true for everything else.")
    starter: bool = Field(default=False, description="Whether this grant is the workspace's starter credits.")
    returned_credits: CreditText = Field(
        default=Decimal(0), ge=0, description="Scores a finished job returned because less was delivered."
    )
    free: bool = Field(default=False, description="Whether the job used the workspace's free research.")
    job_id: str | None = Field(default=None, description="The job, for job rows.")
    action: Action | None = Field(default=None, description="What the job did, when its quote is known.")
    subject: str | None = Field(
        default=None, description="What it was done to: the page address scored or the persona researched, by name."
    )
    project_id: ProjectId | None = Field(default=None, description="The project the job ran in.")
    project_name: str | None = Field(default=None, description="That project's name, unless it has been deleted.")


async def activity(store: Store, scope: WorkspaceScope, limit: int = 100, *, before: int | None = None) -> list[Activity]:
    """A page of the history, newest first. Each job appears once, at its reservation, with its settlement joined."""
    entries = await store.wallet.activity(scope, limit, before=before)
    jobs = [e for e in entries if e.kind == "reserve"]
    settled = await store.wallet.settlements(scope, [e.key for e in jobs])
    projects = {p.id: p.name for p in await store.projects.list(scope)}
    quotes = await _quotes(store, scope, jobs)
    personas = await _persona_names(store, scope, quotes.values())
    rows: list[Activity] = []
    for entry in entries:
        # Grants and purchases add credits and stand alone; only a reservation starts a job's row.
        if entry.kind != "reserve":
            rows.append(
                Activity(
                    sequence=entry.sequence,
                    kind=_ADDED[entry.kind],
                    created_at=entry.created_at,
                    credit_change=entry.delta,
                    settled=True,
                    starter=entry.kind == "grant" and entry.key == "starter",
                )
            )
            continue
        quote = quotes.get(entry.key)
        settlement = settled.get(entry.key)
        # A hold is the quoted maximum (a negative delta); the settlement gives back what was not delivered.
        returned = settlement.delta if settlement else Decimal(0)
        rows.append(
            Activity(
                sequence=entry.sequence,
                kind="job",
                created_at=entry.created_at,
                credit_change=entry.delta + returned,
                settled=settlement is not None,
                returned_credits=returned,
                free=bool(quote and quote.free),
                job_id=entry.key,
                action=quote.action if quote else None,
                subject=_subject(quote, personas),
                project_id=entry.project_id,
                project_name=projects.get(entry.project_id) if entry.project_id else None,
            )
        )
    return rows


async def _quotes(store: Store, scope: WorkspaceScope, jobs: list[Entry]) -> dict[str, Quote]:
    """Each job's quote by job ID, read project by project."""
    by_project: dict[ProjectId, list[str]] = {}
    for job in jobs:
        if job.project_id:
            by_project.setdefault(job.project_id, []).append(job.key)
    found: dict[str, Quote] = {}
    for project_id, ids in by_project.items():
        # The entries were read under this workspace's scope, so these project scopes stay inside it.
        for quote in await store.quotes.for_jobs(ProjectScope(scope.workspace_id, project_id), ids):
            found[quote.job_id] = quote
    return found


async def _persona_names(store: Store, scope: WorkspaceScope, quotes: Iterable[Quote]) -> dict[str, str]:
    """The name of each persona researched, by persona id. A deleted persona is left out."""
    names: dict[str, str] = {}
    for quote in quotes:
        if quote.action == "research" and quote.subject not in names:
            person = await store.personas.get(ProjectScope(scope.workspace_id, quote.project_id), quote.subject)
            if person:
                names[quote.subject] = person.name
    return names


def _subject(quote: Quote | None, personas: dict[str, str]) -> str | None:
    """What the job was done to, in words: a page address, or a persona's name. None when nothing readable is known.

    An improvement run's subject is its terms, not something to show, so it has none.
    """
    if quote is None or quote.action == "optimize":
        return None
    return personas.get(quote.subject) if quote.action == "research" else quote.subject
