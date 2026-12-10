# pyright: strict
"""Run AI writes in memory, in a terminal, and return one validated report."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import Field

from personascore.general.backend.store.improvements import (
    MAX_SCORECARDS,
    AiPlan,
    Improvement,
    ImprovementState,
    PinnedScorecardRevision,
    Standing,
    Version,
    with_standing,
)
from personascore.general.backend.store.scoped import ProjectDocument
from personascore.general.backend.store.scorecards import ScorecardRevision
from personascore.improvements.backend.content import check_content
from personascore.improvements.backend.writing import FINALISTS, SIZES, write_versions
from personascore.ontology.backend.enums import ImprovementMode, ImprovementSize, VersionOrigin
from personascore.ontology.backend.ids import new_id

if TYPE_CHECKING:
    from personascore.general.backend.config import Settings
    from personascore.general.backend.llm.runtime import LlmRun
    from personascore.general.backend.store.projects import Project
    from personascore.improvements.backend.writing import AiImprovementRequest, WritingProgress


class AiImprovementReport(ProjectDocument):
    """The plan, exact rubric revisions, versions, and results of a foreground invocation."""

    improvement: Improvement = Field(description="Pinned inputs and final standing.")
    scorecards: list[ScorecardRevision] = Field(description="The exact rubric revisions used, in selection order.")
    versions: list[Version] = Field(description="Every version and every usable grading.")


class _MemoryState(ImprovementState):
    """Store intermediate results for one foreground operation."""

    def __init__(self, improvement: Improvement) -> None:
        self.improvement = improvement
        self._rows: dict[str, Version] = {}

    async def versions(self) -> list[Version]:
        """Return versions in insertion order."""
        return list(self._rows.values())

    async def append(self, version: Version) -> None:
        """Add a version from the current invocation."""
        self._rows[version.id] = Version.model_validate(version.model_dump())

    async def evaluated(self, version: Version) -> None:
        """Replace a version with its validated evaluation."""
        self._rows[version.id] = Version.model_validate(version.model_dump())

    async def standing(self, standing: Standing) -> None:
        """Keep the latest leader and completed work."""
        self.improvement = with_standing(self.improvement, standing)


async def write_foreground(
    llm: LlmRun,
    settings: Settings,
    project: Project,
    cards: list[ScorecardRevision],
    request: AiImprovementRequest,
    *,
    progress: WritingProgress,
) -> AiImprovementReport:
    """Use the normal improvement rounds and final check without a job or wallet."""
    if not 1 <= len(cards) <= MAX_SCORECARDS or [card.id for card in cards] != request.scorecard_revision_ids:
        raise ValueError("Select the scorecards named in the improvement request.")
    if any(card.archived or card.scope != project.scope for card in cards):
        raise ValueError("Select active scorecards from the project.")
    # Give the operator's starting copy the same checks as generated finalists.
    improvement_id = new_id("imp")
    own = None
    if request.starting is not None:
        content, issues = check_content(request.format.fields, request.starting)
        if issues:
            raise ValueError("Your current version does not fit the format. " + " ".join(issues))
        own = Version(
            id=new_id("ver"),
            workspace_id=project.workspace_id,
            project_id=project.id,
            improvement_id=improvement_id,
            round=0,
            origin=VersionOrigin.starting,
            idea="Your version",
            content=content,
        )
    # The same size, round counts, finalists and model settings apply in either runtime.
    size = SIZES[ImprovementSize(request.size)]
    improvement = Improvement(
        id=improvement_id,
        workspace_id=project.workspace_id,
        project_id=project.id,
        mode=ImprovementMode.ai,
        name=request.name,
        goal=request.goal,
        cards=[PinnedScorecardRevision(scorecard_revision_id=card.id, name=card.name) for card in cards],
        starting_version_id=own.id if own else None,
        created_by="local",
        ai=AiPlan(
            request_id=request.request_id,
            format=request.format,
            size=ImprovementSize(request.size),
            rounds=size.rounds,
            per_round=size.per_round,
            finalists=FINALISTS,
            model=settings.model_analysis,
            effort=settings.effort_analysis,
        ),
    )
    state = _MemoryState(improvement)
    if own is not None:
        await state.append(own)
    await write_versions(llm, project, improvement, cards, state, progress=progress)
    return AiImprovementReport(
        id=improvement.id,
        workspace_id=project.workspace_id,
        project_id=project.id,
        improvement=state.improvement,
        scorecards=cards,
        versions=await state.versions(),
    )
