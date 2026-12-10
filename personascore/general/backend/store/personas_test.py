"""The persona model: what a persona must have and the limits on how much it counts."""

from __future__ import annotations

from uuid import UUID

import pytest
from pydantic import ValidationError

from personascore.general.backend.store.personas import draft_persona_id
from personascore.general.backend.store.store_testing import SCOPE, persona
from personascore.ontology.backend.enums import BuyingRole, ResearchModule
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.sections import DEFAULT_SECTIONS

pytestmark = pytest.mark.unit


def test_a_persona_defaults_to_a_user_of_middling_weight():
    p = persona()
    assert (p.buying_role, p.default_committee_weight, p.description) == (BuyingRole.user, 2, "")


def test_a_persona_needs_a_name_and_a_weight_from_0_to_4():
    for bad in ({"name": ""}, {"default_committee_weight": -1}, {"default_committee_weight": 5}, {"buying_role": "king"}):
        with pytest.raises(ValidationError):
            persona(**bad)
    assert persona(default_committee_weight=0).default_committee_weight == 0
    assert persona(default_committee_weight=4).default_committee_weight == 4


def test_a_persona_id_is_checked_by_kind():
    with pytest.raises(ValidationError):
        persona("proj_1")


def test_a_persona_without_chosen_sections_is_researched_as_before_sections_could_be_chosen():
    """Old documents and the public API's personas carry no choice; they read as the default sections."""
    assert persona().research_modules == list(DEFAULT_SECTIONS)


def test_a_persona_s_sections_keep_the_role_and_one_more():
    chosen = persona(research_modules=[ResearchModule.role, ResearchModule.demographics])
    assert chosen.research_modules == [ResearchModule.role, ResearchModule.demographics]
    with pytest.raises(ValidationError):
        persona(research_modules=[ResearchModule.role])


def test_a_drafted_persona_s_id_is_fixed_by_its_request_and_its_project():
    request = UUID("6f1c2b8e-0d5e-4b7a-9f3e-2a1d4c5b6e7f")
    assert draft_persona_id(SCOPE, request) == draft_persona_id(SCOPE, request)
    assert draft_persona_id(SCOPE, request) != draft_persona_id(SCOPE, UUID(int=1))
    elsewhere = ProjectScope(workspace_id=SCOPE.workspace_id, project_id="proj_other")
    assert draft_persona_id(elsewhere, request) != draft_persona_id(SCOPE, request)
    assert persona(draft_persona_id(SCOPE, request)).id.startswith("per_")
