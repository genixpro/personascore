# pyright: strict
"""Project-owned improvement goals and the decision reached after scoring a revision."""

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from personascore.general.backend.store.mongo import Db
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend.ids import ScoreRunId, id_pattern
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.stored import StoredId


class LoopGoal(BaseModel):
    """The question a team wants to pursue after reviewing a baseline."""

    goal: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)] = Field(
        description="Name of the improvement the team wants to make."
    )
    baseline: ScoreRunId = Field(description="Completed score that prompted this goal.")


class LoopDecision(BaseModel):
    """The team's recorded judgment after reviewing a revised page."""

    revision: ScoreRunId = Field(description="Later score for the same page.")
    decision: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)] = Field(
        description="What the team decided about the change and why."
    )


class ImprovementLoop(ProjectDocument, LoopGoal):
    """A saved project goal with a baseline and an optional final decision."""

    id: Annotated[StoredId, id_pattern("loop")] = Field(description="Stable improvement loop identifier.")
    outcome: LoopDecision | None = Field(default=None, description="Final decision, present once the loop closes.")


class LoopRepository(ScopedRepository[ImprovementLoop]):
    """Store goals within the project and preserve the first decision when two members finish together."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, "improvement_loops", ImprovementLoop)

    async def finish(self, scope: ProjectScope, loop_id: str, decision: LoopDecision) -> bool:
        """Only an open loop in this project can accept a decision."""
        result = await self._coll.update_one(
            {**scope.filter(), "_id": loop_id, "outcome": None}, {"$set": {"outcome": decision.model_dump()}}
        )
        return bool(result.modified_count)
