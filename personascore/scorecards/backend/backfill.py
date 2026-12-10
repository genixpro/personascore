# pyright: strict
"""Inventory existing scorecards and queue scoped jobs for current, pre-calibration revisions."""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import AsyncIterator

from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store, close_clients
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.scorecards import ScorecardRevision
from personascore.general.backend.store.store import database_ready
from personascore.general.backend.work import MemoryQueue, set_queue
from personascore.general.backend.work.jobs import JobRefusedError
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.scorecards.backend.calibration import POLICY_VERSION
from personascore.scorecards.backend.drafts import DraftRequest, start_draft


async def pending_cards(store: Store, workspace: str | None) -> AsyncIterator[tuple[Project, ScorecardRevision]]:
    """Read current old revisions without changing legacy records in inventory mode."""
    workspace_ids = [workspace] if workspace else await store.workspaces.maintenance_ids()
    for workspace_id in workspace_ids:
        scope = WorkspaceScope(workspace_id=workspace_id)
        cursor = None
        # Enumerate projects in pages while applying every card read within its project scope.
        while True:
            projects, cursor = await store.projects.page(scope, cursor, 100)
            for project in projects:
                cards = await store.scorecards.list(project.scope, newest_first=True)
                # The stored version is authoritative even if created_at ties after a retried append.
                current: dict[str, ScorecardRevision] = {}
                for card in cards:
                    existing = current.get(card.scorecard_id)
                    if existing is None or existing.revision_number < card.revision_number:
                        current[card.scorecard_id] = card
                for card in current.values():
                    if card.calibration is None or card.calibration.policy < POLICY_VERSION:
                        yield project, card
            if cursor is None:
                break


async def backfill(store: Store, settings: Settings, workspace: str | None, *, apply: bool, limit: int) -> tuple[int, int]:
    """Report pending revisions, enqueue a bounded batch and return (pending, queued)."""
    pending = queued = 0
    async for project, card in pending_cards(store, workspace):
        pending += 1
        sys.stdout.write(f"Pending {project.workspace_id}/{project.id}/{card.id}\n")
        if not apply or queued >= limit:
            continue
        # Operators can resume without launching duplicate active jobs for the same revision.
        async with store.leases.hold(f"scorecard_backfill:{card.id}") as held:
            if held is None:
                continue
            request = DraftRequest(
                request_id=card.id,
                base_scorecard_revision_id=card.id,
                name=card.name,
                description=card.description or f"Evaluate pages using the existing {card.name} rubric.",
                authoring_source=card.authoring_source,
            )
            # start_draft enforces the ordinary tenant-specific spend cap.
            try:
                job = await start_draft(store, settings, project, project.created_by, request, backfill=True)
            except JobRefusedError as error:
                sys.stdout.write(f"Deferred {card.id}: {error}\n")
                continue
            queued += 1
            sys.stdout.write(f"Queued {job.id}\n")
    return pending, queued


async def run(workspace: str | None, *, apply: bool, limit: int) -> None:
    """Dispatch to the configured queue, draining in-process development work before closing."""
    store, settings = Store(), get_settings()
    local = MemoryQueue() if apply and settings.task_queue_backend != "cloud_tasks" else None
    if local is not None:
        set_queue(local)
    # Production work runs in separate processes; only a local queue needs draining here.
    try:
        # Direct VPC egress can come up after the container starts. Probe without touching any scorecard records.
        if settings.runtime_environment == "cloud":
            async with asyncio.timeout(150):
                while not await database_ready():  # noqa: ASYNC110 - MongoDB has no readiness event.
                    await asyncio.sleep(2)
        pending, queued = await backfill(store, settings, workspace, apply=apply, limit=limit)
        if local is not None:
            await local.run()
        sys.stdout.write(f"Pending at start: {pending}. Queued: {queued}. Re-run to check for remaining revisions.\n")
    finally:
        if local is not None:
            set_queue(None)
        await close_clients()


def main() -> None:
    """Run the inventory or an explicitly requested backfill."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.workspace, apply=args.apply, limit=args.limit))


if __name__ == "__main__":
    main()
