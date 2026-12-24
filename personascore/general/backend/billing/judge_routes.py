# pyright: strict
"""Workspace Judge management and per-card price previews."""

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from personascore.general.backend.billing.catalog import PREMIUM
from personascore.general.backend.billing.judge_refresh import custom_price, published_prices
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.llm.judges import JudgeConfiguration
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Project
from personascore.general.backend.tenancy.auth import get_store
from personascore.general.backend.tenancy.scope import WorkspaceAccess, load_project, load_workspace
from personascore.ontology.backend.credits import CreditText
from personascore.ontology.backend.scope import WorkspaceScope

router = APIRouter(prefix="/api", tags=["judges"])


class JudgeEdit(BaseModel):
    """A named workspace configuration and its expected edit revision."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] = Field(
        description="Workspace display name."
    )
    config: JudgeConfiguration = Field(description="Ordered grading slots and criteria per request.")
    revision: int = Field(default=1, ge=1, description="Revision required for an edit.")
    archived: bool = Field(default=False, description="Whether the Judge was removed from selection.")


class JudgeView(JudgeEdit):
    """A library entry with its published cost per completed card."""

    id: str = Field(description="Stable identifier accepted by scoring requests.")
    credits_per_scorecard: CreditText | None = Field(description="Published price per completed card, when available.")


class JudgeLibrary(BaseModel):
    """The selectable Judges and measured model capabilities in this workspace."""

    judges: list[JudgeView] = Field(description="Selectable configurations in the workspace.")
    models: dict[str, list[str]] = Field(description="Selectable reasoning levels by supported model.")
    version: str = Field(description="Effective price book version.")
    owner: bool = Field(description="Whether this member can manage Judges.")


class JudgeEstimate(BaseModel):
    """What an unsaved configuration would cost, whole and by model entry."""

    credits_per_scorecard: CreditText = Field(description="Price per completed card for the whole Judge.")
    models: list[CreditText] = Field(
        description="Price of each model entry on its own, in the configuration's order. Rounding can differ from the whole."
    )


async def _library(store: Store, scope: WorkspaceScope, settings: Settings, owner: bool) -> JudgeLibrary:
    version, book = await published_prices(store)
    standard = JudgeConfiguration.standard(settings)
    items = [
        JudgeView(
            id="standard",
            name="Standard",
            config=standard,
            credits_per_scorecard=Decimal(int(settings.billing_mode == "prepaid")),
        )
    ]
    items.append(
        JudgeView(
            id="premium",
            name="Premium",
            config=JudgeConfiguration.premium(settings),
            credits_per_scorecard=Decimal(settings.grade_repeats * PREMIUM if settings.billing_mode == "prepaid" else 0),
        )
    )
    # Display existing Judges even when their configuration can no longer be quoted.
    for saved in await store.judges.list(scope):
        try:
            price = Decimal(custom_price(book, saved.config, settings)) / 1000
        except ValueError:
            price = None
        items.append(
            JudgeView(
                id=saved.id, name=saved.name, config=saved.config, revision=saved.revision, credits_per_scorecard=price
            )
        )
    allowed = settings.judge_models if settings.judge_models is not None else book.profiles
    models = {k: list(v) for k, v in book.profiles.items() if k in allowed}
    # Self-hosted installations can expose model identifiers outside the hosted benchmark catalog.
    if settings.deployment_preset in ("local", "self-hosted"):
        choices = settings.judge_models if settings.judge_models is not None else [entry.model for entry in standard.models]
        models = {name: models.get(name, [settings.effort_analysis]) for name in choices}
    return JudgeLibrary(judges=items, models=models, version=version, owner=owner)


@router.get("/workspaces/{workspace_id}/judges")
async def library(
    access: WorkspaceAccess = Depends(load_workspace),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JudgeLibrary:
    """List the member's workspace Judges and management access."""
    return await _library(store, access.scope, settings, access.membership.role == "owner")


@router.get("/projects/{project_id}/judges")
async def project_judges(
    project: Project = Depends(load_project), store: Store = Depends(get_store), settings: Settings = Depends(get_settings)
) -> JudgeLibrary:
    """Resolve the project's workspace library for the scoring form."""
    return await _library(store, project.scope.workspace, settings, False)


@router.post("/workspaces/{workspace_id}/judges/preview")
async def preview(
    body: JudgeConfiguration,
    _access: WorkspaceAccess = Depends(load_workspace),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> CreditText:
    """Estimate the charge per completed card without saving a Judge."""
    if len(body.models) > 10 or any(entry.repeats > 20 for entry in body.models):
        raise HTTPException(422, "Choose at most ten model entries and twenty repeats per entry.")
    _, book = await published_prices(store)
    try:
        return Decimal(custom_price(book, body, settings)) / 1000
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.post("/workspaces/{workspace_id}/judges/estimate")
async def estimate(
    body: JudgeConfiguration,
    access: WorkspaceAccess = Depends(load_workspace),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JudgeEstimate:
    """Estimate the charge per completed card with each model entry's share, without saving a Judge."""
    whole = await preview(body, access, store, settings)
    _, book = await published_prices(store)
    # The whole configuration was priced above, so every entry in it can be priced too.
    alone = [body.model_copy(update={"models": (entry,)}) for entry in body.models]
    return JudgeEstimate(
        credits_per_scorecard=whole, models=[Decimal(custom_price(book, part, settings)) / 1000 for part in alone]
    )


@router.post("/workspaces/{workspace_id}/judges", status_code=201)
async def create(
    body: JudgeEdit,
    access: WorkspaceAccess = Depends(load_workspace),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JudgeView:
    """Save a measured configuration in the owner's workspace."""
    if access.membership.role != "owner":
        raise HTTPException(403, "Only workspace owners can manage Judges.")
    price = await preview(body.config, access, store, settings)
    item = await store.judges.create(access.scope, body.name, body.config)
    return JudgeView(id=item.id, name=item.name, config=item.config, credits_per_scorecard=price)


@router.put("/workspaces/{workspace_id}/judges/{judge_id}")
async def update(
    judge_id: str,
    body: JudgeEdit,
    access: WorkspaceAccess = Depends(load_workspace),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JudgeView:
    """Replace or archive the specified revision of a workspace Judge."""
    if access.membership.role != "owner":
        raise HTTPException(403, "Only workspace owners can manage Judges.")
    price = None if body.archived else await preview(body.config, access, store, settings)
    item = await store.judges.revise(access.scope, judge_id, body.revision, body.name, body.config, archived=body.archived)
    if item is None:
        raise HTTPException(409, "Refresh the Judge library before saving.")
    return JudgeView(
        id=item.id,
        name=item.name,
        config=item.config,
        revision=item.revision,
        archived=item.archived,
        credits_per_scorecard=price,
    )
