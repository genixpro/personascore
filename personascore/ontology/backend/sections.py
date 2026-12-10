# pyright: strict
"""Which parts of a persona are researched, and the rules a chosen set of sections always keeps.

A persona carries the sections its user chose; its research records the sections it was asked for, so "not asked
for" can be told apart from "nothing found". Every set holds the role, which anchors everything else, and at
least one kind of claim, because a run that may write no claim can only fail. Documents written before sections
could be chosen carry none and read as `DEFAULT_SECTIONS`: exactly what research wrote then.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Annotated

from pydantic import AfterValidator

from personascore.ontology.backend.enums import ClaimKind, ResearchModule

ALL_SECTIONS: tuple[ResearchModule, ...] = tuple(ResearchModule)
DEFAULT_SECTIONS: tuple[ResearchModule, ...] = (
    ResearchModule.role,
    ResearchModule.pains,
    ResearchModule.triggers,
    ResearchModule.objections,
)
# The kind of claim each section is researched as. The role is a summary, not claims, so it has none.
KIND_OF_SECTION: dict[ResearchModule, ClaimKind] = {
    ResearchModule.pains: ClaimKind.pain,
    ResearchModule.triggers: ClaimKind.trigger,
    ResearchModule.objections: ClaimKind.objection,
    ResearchModule.demographics: ClaimKind.demographic,
    ResearchModule.psychographics: ClaimKind.psychographic,
    ResearchModule.tools: ClaimKind.tool,
    ResearchModule.buying: ClaimKind.buying_step,
}


def checked_sections(chosen: list[ResearchModule]) -> list[ResearchModule]:
    """The chosen sections once each, in the fixed order, after checking the role and one claim section are there."""
    unique = set(chosen)
    if ResearchModule.role not in unique:
        raise ValueError("the role is always researched")
    if not unique & set(KIND_OF_SECTION):
        raise ValueError("choose at least one section besides the role")
    return [s for s in ALL_SECTIONS if s in unique]


ResearchModuleSelection = Annotated[list[ResearchModule], AfterValidator(checked_sections)]
"""A checked choice of sections, for any model field that holds one."""


def default_sections() -> list[ResearchModule]:
    """A fresh list of the default sections, for a field's `default_factory`."""
    return list(DEFAULT_SECTIONS)


def kinds_in(sections: Iterable[ResearchModule]) -> set[ClaimKind]:
    """The kinds of claim these sections ask for."""
    return {KIND_OF_SECTION[s] for s in sections if s in KIND_OF_SECTION}
