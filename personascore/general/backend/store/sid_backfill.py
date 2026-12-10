# pyright: strict
"""Audit and backfill the semantic registry from persisted documents."""

import argparse
import asyncio
from collections import Counter

from personascore.general.backend.store.mongo import Db
from personascore.general.backend.store.scorecards import legacy_fields
from personascore.general.backend.store.sids import COLLECTION_KINDS, identity, register
from personascore.general.backend.store.store import Store, close_clients, get_db
from personascore.ontology.backend.scope import OrgScope, ProjectScope
from personascore.ontology.backend.sids import SidKind


async def backfill(db: Db, *, apply: bool = False) -> dict[str, int]:
    """Count missing logical records and optionally allocate names in creation order."""
    store = Store(db)
    if apply:
        await store.sids.ensure_indexes()
    counts: Counter[str] = Counter()
    for collection, kind in COLLECTION_KINDS.items():
        rows = db[collection].find().sort([("created_at", 1), ("_id", 1)])
        seen: set[tuple[OrgScope | ProjectScope, str]] = set()
        # The scan is repeatable, and a crash preserves every committed reservation.
        async for row in rows:
            if kind == SidKind.workspace:
                scope = OrgScope(str(row["_id"]))
            elif kind == SidKind.project:
                scope = OrgScope(str(row["org_id"]))
            else:
                scope = ProjectScope(str(row["org_id"]), str(row["project_id"]))
            if kind == SidKind.scorecard and not row.get("lineage") and isinstance(scope, ProjectScope):
                row.update(legacy_fields(row))
            # Count a lineage once, keeping the oldest revision as the initial label.
            _, target, _ = identity(collection, row)
            if (scope, target) not in seen:
                seen.add((scope, target))
                if await store.sids.name(scope, kind, target) is None:
                    counts[kind.value] += 1
                    if apply:
                        await register(store.sids, collection, row)
        counts.setdefault(kind.value, 0)
    return dict(counts)


async def _main(apply: bool) -> None:
    try:
        counts = await backfill(get_db(), apply=apply)
    finally:
        await close_clients()
    print("Allocated identities:" if apply else "Missing identities (dry run):")  # noqa: T201
    for kind, count in counts.items():
        print(f"  {kind}: {count}")  # noqa: T201


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write missing names to the configured database.")
    args = parser.parse_args()
    asyncio.run(_main(args.apply))
