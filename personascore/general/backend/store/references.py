# pyright: strict
"""Resolve project references and present stable names for scoped database identities."""

from personascore.general.backend.store.sids import COLLECTION_KINDS, register, storage_id_kind
from personascore.general.backend.store.store import Store
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.sids import SidKind, parse_sid, sid

_COLLECTIONS = {kind: collection for collection, kind in COLLECTION_KINDS.items()}


async def target(store: Store, scope: WorkspaceScope | ProjectScope, kind: SidKind, value: str) -> str | None:
    """Resolve the exact namespace. Storage IDs are used by authorized app callers."""
    if storage_id_kind(value) == kind:
        if kind == SidKind.scorecard and isinstance(scope, ProjectScope) and value.startswith("scl_"):
            current = await store.scorecards.current(scope, value)
            return current.id if current else None
        return value
    # Semantic scorecard names resolve through the saved library entry.
    if (parsed := parse_sid(value, kind)) is None:
        return None
    slug, revision = parsed
    found = await store.sids.resolve(scope, kind, slug)
    if found is None or kind != SidKind.scorecard or not isinstance(scope, ProjectScope):
        return found
    card = (
        await store.scorecards.revision(scope, found, revision)
        if revision is not None
        else await store.scorecards.current(scope, found)
    )
    return card.id if card else None


async def reference(
    store: Store, scope: WorkspaceScope | ProjectScope, kind: SidKind, internal: str, *, segment: bool = False
) -> str:
    """Name a scoped record, repairing an older row or retaining a deleted record's identity."""
    if kind in {SidKind.workspace, SidKind.project}:
        scope = scope.workspace if isinstance(scope, ProjectScope) else scope
    if kind == SidKind.scorecard and isinstance(scope, ProjectScope) and not internal.startswith("scl_"):
        card = await store.scorecards.get(scope, internal)
        if card:
            slug = await reference(store, scope, kind, card.scorecard_id, segment=True)
            return f"{slug}@{card.revision_number}" if segment else sid(kind, slug, card.revision_number)
    # The registry outlives the record, so past results still identify deleted inputs.
    slug = await store.sids.name(scope, kind, internal)
    if slug is None:
        query = {"_id": internal, **scope.filter()}
        if kind == SidKind.workspace:
            query = (
                {"_id": scope.workspace_id}
                if internal == scope.workspace_id
                else {"_id": internal, "workspace_id": scope.workspace_id}
            )
        row = await store.db[_COLLECTIONS[kind]].find_one(query)
        slug = (
            await register(store.sids, _COLLECTIONS[kind], row)
            if row
            else await store.sids.reserve(scope, kind, internal, f"former-{kind}")
        )
    return slug if segment or kind in {SidKind.workspace, SidKind.project} else sid(kind, slug)


async def address_target(store: Store, scope: ProjectScope, kind: SidKind, value: str) -> tuple[str, str] | None:
    """Find a live resource and give it a browser segment without minting names for guesses."""
    internal = await target(store, scope, kind, value)
    if internal is None:
        return None
    collection = "scorecard_revisions" if kind == SidKind.scorecard else _COLLECTIONS[kind]
    row = await store.db[collection].find_one({"_id": internal, **scope.filter()})
    if row is None:
        return None
    # Browser links to a family remain stable when the current revision changes.
    parsed = parse_sid(value, kind)
    if kind == SidKind.scorecard and parsed and parsed[1] is None:
        return internal, parsed[0]
    return internal, await reference(store, scope, kind, internal, segment=True)
