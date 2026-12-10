"""Research sections: which parts of a persona are researched, and the rules every chosen set must keep."""

from __future__ import annotations

import pytest
from pydantic import BaseModel, ValidationError

from personascore.ontology.backend.enums import ClaimKind, ResearchSection
from personascore.ontology.backend.sections import (
    ALL_SECTIONS,
    DEFAULT_SECTIONS,
    KIND_OF_SECTION,
    Sections,
    kinds_in,
)

pytestmark = pytest.mark.unit


class Holder(BaseModel):
    """A model with a sections field, so the annotated type is checked the way stored models check it."""

    sections: Sections = list(DEFAULT_SECTIONS)


def test_the_default_sections_are_what_research_wrote_before_sections_could_be_chosen():
    assert (
        ResearchSection.role,
        ResearchSection.pains,
        ResearchSection.triggers,
        ResearchSection.objections,
    ) == DEFAULT_SECTIONS


def test_every_section_but_the_role_is_researched_as_one_kind_of_claim():
    assert set(KIND_OF_SECTION) == set(ALL_SECTIONS) - {ResearchSection.role}
    assert set(KIND_OF_SECTION.values()) == set(ClaimKind)


def test_the_role_is_always_researched():
    with pytest.raises(ValidationError, match="role"):
        Holder(sections=[ResearchSection.pains])


def test_a_choice_needs_at_least_one_section_besides_the_role():
    with pytest.raises(ValidationError, match="besides the role"):
        Holder(sections=[ResearchSection.role])


def test_a_choice_is_kept_once_each_in_the_fixed_order():
    held = Holder(
        sections=[ResearchSection.demographics, ResearchSection.pains, ResearchSection.role, ResearchSection.pains]
    )
    assert held.sections == [ResearchSection.role, ResearchSection.pains, ResearchSection.demographics]


def test_the_kinds_of_claim_a_choice_asks_for_follow_its_sections():
    assert kinds_in([ResearchSection.role, ResearchSection.tools, ResearchSection.pains]) == {
        ClaimKind.pain,
        ClaimKind.tool,
    }
