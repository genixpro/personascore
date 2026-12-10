# pyright: strict
"""Apply semantic path references only after tenancy has established the caller's scope."""

from fastapi import HTTPException, Request

from personascore.general.backend.api.schemas import AddressedOut
from personascore.general.backend.store import Store
from personascore.general.backend.store.references import reference, target
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.sids import SidKind

PATH_KINDS = {
    "workspace_slug": SidKind.workspace,
    "project_id": SidKind.project,
    "persona_id": SidKind.persona,
    "card_id": SidKind.scorecard,
    "scorecard_revision_id": SidKind.scorecard,
    "draft_id": SidKind.draft,
    "committee_id": SidKind.committee,
    "run_id": SidKind.run,
    "evidence_id": SidKind.evidence,
    "job_id": SidKind.job,
    "improvement_id": SidKind.improvement,
}


async def bind_project(request: Request, store: Store, scope: ProjectScope) -> None:
    """Give route handlers their usual storage keys after checking the caller's project reach."""
    request.path_params["project_id"] = scope.project_id
    for key, kind in PATH_KINDS.items():
        if kind in {SidKind.project, SidKind.workspace} or key not in request.path_params:
            continue
        resolved = await target(store, scope, kind, request.path_params[key])
        if resolved is None:
            raise HTTPException(404, "Resource not found.")
        request.path_params[key] = resolved
    bind_scope(request, store, scope)


def bind_scope(request: Request, store: Store, scope: WorkspaceScope | ProjectScope) -> None:
    """Make authorized identity projection and legacy retry fingerprints available to the route."""
    request.state.sid_scope = scope
    request.state.sid_store = store
    route = request.scope.get("route")
    if route is not None:
        request.state.legacy_path = route.path_format.format_map(request.path_params)


async def addressed[T: AddressedOut](
    store: Store, scope: WorkspaceScope | ProjectScope, kind: SidKind, model: T, *, latest: bool = False
) -> T:
    """Attach a browser segment while retaining the cache identity and response type."""
    name = await reference(store, scope, kind, model.id, segment=True)
    return model.model_copy(update={"url_segment": name.split("@", 1)[0] if latest else name})
