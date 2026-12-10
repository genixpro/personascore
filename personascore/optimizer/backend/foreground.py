# pyright: strict
"""Run the shared optimizer in memory and return one validated report."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import Field

from personascore.general.backend.store.optimizations import (
    MAX_SCORECARDS,
    Candidate,
    OptimizationPlan,
    OptimizationState,
    PinnedCard,
    Standing,
)
from personascore.general.backend.store.scoped import ProjectDocument
from personascore.general.backend.store.scorecards import Scorecard
from personascore.ontology.backend.enums import CandidateOrigin, OptimizationSize
from personascore.ontology.backend.ids import new_id
from personascore.optimizer.backend.content import check_content
from personascore.optimizer.backend.runs import FINALISTS, SIZES, optimize_content

if TYPE_CHECKING:
    from personascore.general.backend.config import Settings
    from personascore.general.backend.llm.runtime import LlmRun
    from personascore.general.backend.store.projects import Project
    from personascore.optimizer.backend.runs import OptimizationProgress, OptimizationRequest


class OptimizationReport(ProjectDocument):
    """The plan, exact rubric revisions, candidates, and results of a foreground invocation."""

    plan: OptimizationPlan = Field(description="Pinned inputs and final optimization standing.")
    scorecards: list[Scorecard] = Field(description="The exact rubric revisions used, in selection order.")
    candidates: list[Candidate] = Field(description="Every candidate and every usable grading.")


class _MemoryState(OptimizationState):
    """Store intermediate results for one foreground operation."""

    def __init__(self, plan: OptimizationPlan) -> None:
        self.plan = plan
        self._rows: dict[str, Candidate] = {}

    async def candidates(self) -> list[Candidate]:
        """Return candidates in insertion order."""
        return list(self._rows.values())

    async def append(self, candidate: Candidate) -> None:
        """Add a candidate from the current invocation."""
        self._rows[candidate.id] = Candidate.model_validate(candidate.model_dump())

    async def evaluated(self, candidate: Candidate) -> None:
        """Replace a candidate with its validated evaluation."""
        self._rows[candidate.id] = Candidate.model_validate(candidate.model_dump())

    async def standing(self, standing: Standing) -> None:
        """Keep the latest leader and completed work."""
        self.plan = OptimizationPlan.model_validate({**self.plan.model_dump(), **standing.model_dump()})


async def optimize_foreground(
    llm: LlmRun,
    settings: Settings,
    project: Project,
    cards: list[Scorecard],
    request: OptimizationRequest,
    *,
    progress: OptimizationProgress,
) -> OptimizationReport:
    """Use the normal optimization rounds and final check without a job or wallet."""
    if not 1 <= len(cards) <= MAX_SCORECARDS or [card.id for card in cards] != request.scorecard_ids:
        raise ValueError("Select the scorecards named in the optimization request.")
    if any(card.archived or card.scope != project.scope for card in cards):
        raise ValueError("Select active scorecards from the project.")
    # Give the operator's starting copy the same checks as generated finalists.
    optimization_id = new_id("opt")
    own = None
    if request.starting is not None:
        content, issues = check_content(request.format.fields, request.starting)
        if issues:
            raise ValueError("Your current version does not fit the format. " + " ".join(issues))
        own = Candidate(
            id=new_id("cand"),
            org_id=project.org_id,
            project_id=project.id,
            optimization_id=optimization_id,
            round=0,
            origin=CandidateOrigin.starting,
            idea="Your version",
            content=content,
        )
    # The same size, round counts, finalists and model settings apply in either runtime.
    size = SIZES[OptimizationSize(request.size)]
    plan = OptimizationPlan(
        id=optimization_id,
        org_id=project.org_id,
        project_id=project.id,
        request_id=request.request_id,
        name=request.name,
        goal=request.goal,
        format=request.format,
        cards=[PinnedCard(card_id=card.id, name=card.name) for card in cards],
        size=request.size,
        rounds=size.rounds,
        per_round=size.per_round,
        finalists=FINALISTS,
        model=settings.model_analysis,
        effort=settings.effort_analysis,
        starting_id=own.id if own else None,
        created_by="local",
    )
    state = _MemoryState(plan)
    if own is not None:
        await state.append(own)
    await optimize_content(llm, project, plan, cards, state, progress=progress)
    return OptimizationReport(
        id=plan.id,
        org_id=project.org_id,
        project_id=project.id,
        plan=state.plan,
        scorecards=cards,
        candidates=await state.candidates(),
    )
