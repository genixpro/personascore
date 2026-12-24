# pyright: strict
"""Choose a persona's portrait with the product's own grader, and run the queued character job.

A character job draws three candidates (personas/backend/characters.py) and needs to know which to keep. That is a
scoring question, so it is answered the way every other one is: the grader reads the picture as a one-page capture
and scores it against a scorecard. Two fixed rubrics are used (rubrics.py):

- Portrait defects comes first: malformed anatomy, or lettering. Scorecards have no veto criterion, so the reject
  line is applied here and in `characters.choose`: a candidate below 50 on either criterion is rejected, and its
  appeal is not graded at all.
- Persona portrait grades the survivors: does the job read at a glance, is this a distinct person, is it
  professional, kind, readable small and on style. Its description names the job the picture should show.

Each card is graded once by the analysis model, the designer's own, because three candidates are compared against
each other and the decision does not need a quoted Judge. The persona module cannot import this one
(pyproject.toml, tool.pscore.boundaries), so importing this module installs the judge there. The worker and the API
both import it; a process that does not would draw one candidate per character.
"""

from __future__ import annotations

import base64
from io import BytesIO

from PIL import Image

from personascore.general.backend.config import Settings
from personascore.general.backend.llm.artwork import thumbnail_data
from personascore.general.backend.llm.errors import ModelUnavailable
from personascore.general.backend.llm.features import feature_issues
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store.scorecards import CardContent
from personascore.personas.backend.characters import PASSING, PortraitJudge, PortraitScore, judge_with
from personascore.scorecards.backend.grading import GradingFailedError, grade
from personascore.scorecards.backend.rubrics import PORTRAIT, PORTRAIT_DEFECTS

JUDGED_SIDE = 512
"""The width and height of the copy the grader reads: enough to see a sixth finger or small lettering."""
_TITLE_SHOWN = 160
"""The most of a job title the card quotes. A title is the team's own text and reaches the grader as data."""

DEFECTS_CARD = CardContent(
    name="Portrait defects",
    description="Screens a cartoon avatar of one fictional person for malformed anatomy and for any lettering, "
    "before the avatar is shown to users.",
    criteria=PORTRAIT_DEFECTS,
)


def portrait_card(job_title: str) -> CardContent:
    """The portrait scorecard for one persona: the fixed rubric, told which job the picture should show."""
    return CardContent(
        name="Persona portrait",
        description="Judges a cartoon avatar of one fictional working adult. The intended job is: "
        f"{job_title.strip()[:_TITLE_SHOWN]}. The avatar appears on persona cards and as a small round chip in "
        "business software, and must let a viewer recognise the job at a glance while looking professional.",
        criteria=PORTRAIT,
    )


def _capture(raw: bytes) -> bytes:
    """The candidate as the one-page PDF the grader reads, re-encoded here from a bounded copy."""
    copy = thumbnail_data(raw, JUDGED_SIDE)
    with Image.open(BytesIO(base64.b64decode(copy.partition(",")[2])), formats=["WEBP"]) as image:
        out = BytesIO()
        image.convert("RGB").save(out, "PDF")
    return out.getvalue()


async def judge_portrait(llm: LlmRun, settings: Settings, job_title: str, raw: bytes) -> PortraitScore | None:
    """Score one drawn candidate, defects first. None means it could not be judged, which is not a rejection."""
    try:
        pdf = _capture(raw)
    except (ValueError, OSError):
        return None
    # Candidates are compared with each other, so one grading each is enough to rank them.
    once = settings.model_copy(update={"grade_repeats": 1})
    try:
        defects, _ = await grade(llm, once, DEFECTS_CARD, pdf=pdf, pages=1)
        floor = min(result.score for result in defects)
        # A rejected candidate is never kept over a clean one, so its appeal is not worth a second request.
        if floor < PASSING:
            return PortraitScore(total=0, defect_floor=floor)
        _, totals = await grade(llm, once, portrait_card(job_title), pdf=pdf, pages=1)
    except (GradingFailedError, ModelUnavailable):
        return None
    return PortraitScore(total=sum(totals) / len(totals), defect_floor=floor)


def available_judge(settings: Settings) -> PortraitJudge | None:
    """The judge, where this installation's analysis model can grade a capture; otherwise one candidate is drawn."""
    return None if feature_issues(settings, grade=settings.model_analysis)["scoring"] else judge_portrait


judge_with(available_judge)
