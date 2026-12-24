# pyright: strict
"""Redraw the shared directory's portraits in the current style: list them first, replace them only with --apply.

Portraits drawn before personas/backend/characters.py cast people in code show only a head and look alike. This
command redraws them for published directory listings, once:

    python -m personascore.scorecards.backend.portrait_backfill                  # list what would be redrawn
    python -m personascore.scorecards.backend.portrait_backfill --apply --limit 5

A listing is pending while its portrait has no face crop, which every portrait in the current style carries, so a
re-run continues where the last one stopped. `--listing` redraws one listing whatever its state, for a portrait
that came out badly. Each portrait is three image requests and their grading, paid by this installation and made in
this process, one listing at a time; the total is printed at the end.

What changes: the published snapshot's picture and, because a version hashes its content, its snapshot_version.
The name, the evidence and the review state do not change. A scorecard that pinned the earlier version shows that
source's initials instead of a picture, as it does after any newer approval. Personas already copied into a project
keep the portrait they were copied with.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from hashlib import sha256
from string import ascii_uppercase

from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.llm.features import feature_issues
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store import Store, close_clients
from personascore.general.backend.store.directory import Publication, SharedPersonaSnapshot
from personascore.general.backend.store.store import database_ready
from personascore.personas.backend.characters import ACCENTS, Subject, draw_character
from personascore.scorecards.backend.portraits import available_judge


def pending(listings: list[Publication], listing: str | None) -> list[tuple[str, SharedPersonaSnapshot]]:
    """Published listings still showing an old-style portrait or none, or the one listing asked for by id."""
    published = [(entry.id, entry.published) for entry in listings if entry.published]
    if listing:
        return [(key, snapshot) for key, snapshot in published if key == listing]
    return [(key, snapshot) for key, snapshot in published if not (snapshot.character and snapshot.character.face)]


def subject(key: str, snapshot: SharedPersonaSnapshot) -> Subject:
    """What to draw for a listing: its public role, cast from its id, keeping any name it already has."""
    roll = sha256(key.encode()).digest()
    name = snapshot.character.first_name if snapshot.character else None
    return Subject(
        job_title=snapshot.name,
        segment=snapshot.segment,
        description=snapshot.description,
        seed=key,
        accent=list(ACCENTS.values())[roll[0] % len(ACCENTS)],
        first_initial=name[0].upper() if name else ascii_uppercase[roll[1] % len(ascii_uppercase)],
        first_name=name,
    )


async def regenerate(
    store: Store, settings: Settings, llm: LlmRun, *, apply: bool, limit: int, listing: str | None = None
) -> tuple[int, int]:
    """Report the pending listings, redraw a bounded batch and return (pending, redrawn)."""
    waiting = pending(await store.directory.listings(), listing)
    redrawn = 0
    judge = available_judge(settings)
    for key, snapshot in waiting:
        # Every pending listing is reported, including those beyond this run's limit, so the count is the whole job.
        name = snapshot.character.first_name if snapshot.character else "unnamed"
        sys.stdout.write(f"Pending {key}: {snapshot.name} ({name})\n")
        if not apply or redrawn >= limit:
            continue
        try:
            character = await draw_character(llm, settings, subject(key, snapshot), judge)
        except Exception as error:
            # One failed drawing must not end the batch. The listing stays pending and a re-run retries it.
            sys.stdout.write(f"Failed {key}: {error}\n")
            continue
        # A reviewer may have approved a newer version while this one was being drawn.
        if await store.directory.replace_character(key, snapshot.snapshot_version, character):
            redrawn += 1
            sys.stdout.write(f"Redrawn {key}\n")
        else:
            sys.stdout.write(f"Skipped {key}: the listing changed while its portrait was drawn\n")
    return len(waiting), redrawn


async def run(*, apply: bool, limit: int, listing: str | None) -> None:
    """Wait for the database, run the inventory or the batch, and report what it cost."""
    store, settings = Store(), get_settings()
    if apply and (issue := feature_issues(settings)["artwork"]):
        raise SystemExit(f"Configure {issue} for artwork.")
    llm = LlmRun()
    try:
        # Direct VPC egress can come up after the container starts. Probe without touching any listing.
        if settings.runtime_environment == "cloud":
            async with asyncio.timeout(150):
                while not await database_ready():  # noqa: ASYNC110 - MongoDB has no readiness event.
                    await asyncio.sleep(2)
        waiting, redrawn = await regenerate(store, settings, llm, apply=apply, limit=limit, listing=listing)
        sys.stdout.write(
            f"Pending at start: {waiting}. Redrawn: {redrawn}. Estimated model cost: ${llm.cost_usd:.2f}. "
            "Re-run to check for remaining listings.\n"
        )
    finally:
        await llm.aclose()
        await close_clients()


def main() -> None:
    """Run the inventory, or an explicitly requested batch."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--listing", help="redraw this one listing, even if it was already regenerated")
    parser.add_argument("--limit", type=int, default=5, help="the most portraits to redraw in this run (default 5)")
    parser.add_argument("--apply", action="store_true", help="draw and replace; without it nothing is changed")
    args = parser.parse_args()
    asyncio.run(run(apply=args.apply, limit=args.limit, listing=args.listing))


if __name__ == "__main__":
    main()
