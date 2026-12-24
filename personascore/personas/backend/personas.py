# pyright: strict
"""Adding and removing personas: the rules the routes apply, kept apart from HTTP so they can be tested directly."""

from __future__ import annotations

from personascore.general.backend.config import Settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.personas import Persona
from personascore.ontology.backend.enums import ResearchModule
from personascore.ontology.backend.ids import new_id
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.sections import default_sections
from personascore.personas.backend.schemas import PersonaCreate


class PersonaCapReachedError(Exception):
    """The project already holds as many personas as it may."""


async def add_persona(
    store: Store,
    settings: Settings,
    scope: ProjectScope,
    user_id: str,
    body: PersonaCreate,
    *,
    persona_id: str | None = None,
    research_modules: list[ResearchModule] | None = None,
) -> Persona:
    """Add a persona to the project and tell the project's event stream.

    `persona_id` is given by the wizard, whose ids are fixed by its request (store/personas.py); `research_modules` by the
    wizard too, and left out for the default ones. Raises PersonaCapReachedError at the project's persona cap. As
    with projects, the count and the insert are two steps and the cap only bounds spend (each persona is one more
    grading per run), so one over it in a race is acceptable.
    """
    if await store.personas.count(scope) >= settings.max_personas_per_project:
        raise PersonaCapReachedError
    persona = Persona(
        id=persona_id or new_id("per"),
        workspace_id=scope.workspace_id,
        project_id=scope.project_id,
        name=body.name,
        segment=body.segment,
        description=body.description,
        buying_role=body.buying_role,
        purchase_context=body.purchase_context,
        default_committee_weight=body.default_committee_weight,
        research_modules=research_modules if research_modules is not None else default_sections(),
        created_by=user_id,
    )
    persona = await store.personas.insert(scope, persona)
    await store.events.append(scope.project_id, ["personas"])
    return persona


async def remove_persona(store: Store, scope: ProjectScope, persona_id: str) -> bool:
    """Remove a persona from the project. Returns whether there was one.

    Published scorecard revisions and their evaluations keep their original scoring criteria.
    The persona leaves every committee it sat on, so no committee names someone who is gone.
    """
    removed = await store.personas.delete(scope, persona_id)
    if removed:
        await store.committees.remove_member(scope, persona_id)
        await store.events.append(scope.project_id, ["personas"])
    return removed
