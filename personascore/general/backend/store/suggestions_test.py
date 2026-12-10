"""Proposals the user has yet to accept: the newest of a project's is the one read, and only that project's."""

from __future__ import annotations

from datetime import timedelta

import pytest
from pydantic import ValidationError

from personascore.conftest import USER_ID, WORKSPACE_ID
from personascore.general.backend.store import Store
from personascore.general.backend.store.store_testing import SCOPE
from personascore.general.backend.store.suggestions import PersonaSuggestion, PersonaSuggestionSet, ProductAnalysis
from personascore.ontology.backend.enums import BuyingRole
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.stored import now

pytestmark = [pytest.mark.record_store, pytest.mark.component]

OTHER = ProjectScope(workspace_id=WORKSPACE_ID, project_id="proj_other")


def _analysis(analysis_id: str, scope: ProjectScope = SCOPE, **fields: object) -> ProductAnalysis:
    base = {
        "job_id": "job_1",
        "model": "m",
        "url": "https://acme.example",
        "description": "A product.",
        "created_by": USER_ID,
    }
    return ProductAnalysis.model_validate(
        {"id": analysis_id, "workspace_id": scope.workspace_id, "project_id": scope.project_id} | base | fields
    )


async def test_the_newest_reading_of_a_project_s_website_is_the_one_read(store: Store):
    assert await store.product_analyses.latest(SCOPE) is None
    await store.product_analyses.insert(SCOPE, _analysis("pan_old", created_at=now() - timedelta(hours=1)))
    await store.product_analyses.insert(SCOPE, _analysis("pan_new", description="Newer."))
    await store.product_analyses.insert(OTHER, _analysis("pan_theirs", OTHER, description="Another project's."))
    latest = await store.product_analyses.latest(SCOPE)
    assert latest is not None and (latest.id, latest.description) == ("pan_new", "Newer.")


async def test_the_newest_suggestions_are_read_whole_and_only_within_their_project(store: Store):
    candidate = PersonaSuggestion(id="suggestion_1", name="Head of Product", buying_role=BuyingRole.evaluator, weight=3)
    suggestions = PersonaSuggestionSet(
        id="sug_1",
        workspace_id=SCOPE.workspace_id,
        project_id=SCOPE.project_id,
        job_id="job_1",
        model="m",
        suggestions=[candidate],
        created_by=USER_ID,
    )
    await store.persona_suggestion_sets.insert(SCOPE, suggestions)
    assert await store.persona_suggestion_sets.latest(SCOPE) == suggestions
    assert await store.persona_suggestion_sets.latest(OTHER) is None
    with pytest.raises(ValueError, match="not to the scope"):
        await store.persona_suggestion_sets.insert(OTHER, suggestions.model_copy(update={"id": "sug_2"}))


def test_a_suggested_persona_needs_a_name_and_a_weight_in_range():
    for bad in ({"name": ""}, {"weight": 5}, {"weight": -1}):
        with pytest.raises(ValidationError):
            PersonaSuggestion.model_validate({"id": "suggestion_1", "name": "CTO", "buying_role": "user", "weight": 2} | bad)
