"""Research sections: which parts of a persona are researched, and the rules every chosen set must keep."""

from __future__ import annotations

import pytest
from pydantic import BaseModel, ValidationError

from personascore.ontology.backend.enums import ClaimKind, ResearchModule
from personascore.ontology.backend.sections import (
    ALL_SECTIONS,
    DEFAULT_SECTIONS,
    KIND_OF_SECTION,
    ResearchModuleSelection,
    kinds_in,
)

pytestmark = pytest.mark.unit


class Holder(BaseModel):
    """A model with a sections field, so the annotated type is checked the way stored models check it."""

    sections: ResearchModuleSelection = list(DEFAULT_SECTIONS)


def test_the_default_sections_are_what_research_wrote_before_sections_could_be_chosen():
    assert (
        ResearchModule.role,
        ResearchModule.pains,
        ResearchModule.triggers,
        ResearchModule.objections,
    ) == DEFAULT_SECTIONS


def test_every_section_but_the_role_is_researched_as_one_kind_of_claim():
    assert set(KIND_OF_SECTION) == set(ALL_SECTIONS) - {ResearchModule.role}
    assert set(KIND_OF_SECTION.values()) == set(ClaimKind)


def test_the_role_is_always_researched():
    with pytest.raises(ValidationError, match="role"):
        Holder(sections=[ResearchModule.pains])


def test_a_choice_needs_at_least_one_section_besides_the_role():
    with pytest.raises(ValidationError, match="besides the role"):
        Holder(sections=[ResearchModule.role])


def test_a_choice_is_kept_once_each_in_the_fixed_order():
    held = Holder(sections=[ResearchModule.demographics, ResearchModule.pains, ResearchModule.role, ResearchModule.pains])
    assert held.sections == [ResearchModule.role, ResearchModule.pains, ResearchModule.demographics]


def test_the_kinds_of_claim_a_choice_asks_for_follow_its_sections():
    assert kinds_in([ResearchModule.role, ResearchModule.tools, ResearchModule.pains]) == {
        ClaimKind.pain,
        ClaimKind.tool,
    }
