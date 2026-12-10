# pyright: strict
"""Agreement of repeated scores and evidence-based model assessments."""

from collections.abc import Sequence
from statistics import stdev
from typing import Literal

from pydantic import BaseModel, Field

Level = Literal[1, 2, 3, 4, 5]


class Agreement(BaseModel):
    """Sample standard deviation in score points across successful gradings."""

    samples: int = Field(ge=2, description="Number of successful gradings.")
    sd: float = Field(ge=0, description="Sample standard deviation in score points.")
    level: Level = Field(description="Five ordered levels from very low to very high.")


def grading_agreement(scores: Sequence[float]) -> Agreement | None:
    """One judgment has no measurable repeatability."""
    if len(scores) < 2:
        return None
    sd = stdev(scores)
    # Empirical quintiles of repeated grading, rounded to half-points (docs/design/grading-agreement.md).
    bands: tuple[tuple[float, Level], ...] = ((0.5, 5), (1.5, 4), (3, 3), (4.5, 2))
    level: Level = 1
    for ceiling, band in bands:
        if sd <= ceiling:
            level = band
            break
    return Agreement(samples=len(scores), sd=sd, level=level)


class ResearchConfidence(BaseModel):
    """How strongly the model thinks the cited evidence supports this statement."""

    level: Level = Field(description="Five ordered levels from very low to very high.")
    reason: str = Field(min_length=1, max_length=300, description="Short evidence-based explanation for this assessment.")
