"""Portrait candidates are judged by the product's grader against two fixed rubrics, defects first."""

from io import BytesIO

import pytest
from PIL import Image

from personascore.general.backend import work
from personascore.general.backend.config import Settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.scorecards import require_calibrated_scale
from personascore.general.backend.store.store_testing import SCOPE, persona
from personascore.personas.backend import characters
from personascore.personas.backend.characters import CANDIDATES, PASSING, PortraitScore, request_character
from personascore.personas.backend.characters_testing import studio
from personascore.scorecards.backend import portraits
from personascore.scorecards.backend.calibration import WORD_FLOOR, word_distance
from personascore.scorecards.backend.grading import Finding, GradingFailedError
from personascore.scorecards.backend.grading_testing import replying_with_findings
from personascore.scorecards.backend.portraits import DEFECTS_CARD, judge_portrait, portrait_card
from personascore.scorecards.backend.rubrics import PORTRAIT, PORTRAIT_DEFECTS


def drawing() -> bytes:
    out = BytesIO()
    Image.new("RGB", (1024, 1024), "teal").save(out, "PNG")
    return out.getvalue()


def findings(**scores: int) -> list[Finding]:
    """One finding per criterion on both cards, 70 unless a score is named."""
    ids = [c.id for c in (*PORTRAIT, *PORTRAIT_DEFECTS)]
    return [Finding(criterion=i, score=scores.get(i, 70), page=1, evidence="Seen.", improvement="None.") for i in ids]


@pytest.mark.unit
@pytest.mark.parametrize("rubric", [PORTRAIT, PORTRAIT_DEFECTS])
def test_the_portrait_rubrics_meet_the_house_rules_for_a_calibrated_scale(rubric):
    """Every scale point describes its own observable case in one or two sentences, like the other fixed rubrics."""
    require_calibrated_scale(rubric)
    for criterion in rubric:
        assert 2 <= len(criterion.title.split()) <= 6
        for anchor in criterion.anchors:
            assert 14 <= len(anchor.text.split()) <= 60, f"{criterion.id} at {anchor.score}"
        for lower, higher in zip(criterion.anchors, criterion.anchors[1:], strict=False):
            assert word_distance(lower.text, higher.text) >= WORD_FLOOR, f"{criterion.id} at {lower.score}/{higher.score}"


@pytest.mark.unit
def test_the_portrait_card_names_the_job_as_data_and_weighs_the_job_read_most():
    """The grader is told which job the picture should show; a long title cannot crowd out the description."""
    card = portrait_card("Chief Financial Officer")
    assert "Chief Financial Officer" in (card.description or "")
    weights = {c.id: c.weight for c in card.criteria}
    assert max(weights, key=lambda k: weights[k]) == "job_at_a_glance" and "professional_polish" in weights
    assert len(portrait_card("x" * 5000).description or "") <= 2000
    assert {c.id for c in DEFECTS_CARD.criteria} == {"anatomy", "lettering"}


@pytest.mark.unit
async def test_a_clean_candidate_gets_the_weighted_total_and_its_lowest_defect_score():
    llm = replying_with_findings(findings(job_at_a_glance=90, anatomy=72, lettering=64))
    score = await judge_portrait(llm, Settings(), "HR Director", drawing())
    weights = {c.id: c.weight for c in PORTRAIT}
    expected = sum(w * (90 if i == "job_at_a_glance" else 70) for i, w in weights.items()) / sum(weights.values())
    assert score and score.passed
    assert (score.total, score.defect_floor) == (pytest.approx(expected), 64)


@pytest.mark.unit
async def test_a_candidate_with_a_defect_is_rejected_without_grading_its_appeal():
    """A third hand or drawn lettering ends the judging: the appeal card is never asked."""
    answers = [f for f in findings(anatomy=30) if f.criterion in {"anatomy", "lettering"}]
    score = await judge_portrait(replying_with_findings(answers), Settings(), "HR Director", drawing())
    assert score == PortraitScore(total=0, defect_floor=30)
    assert score and score.defect_floor < PASSING and not score.passed


@pytest.mark.unit
async def test_an_answer_that_is_not_an_image_is_left_unjudged():
    assert await judge_portrait(replying_with_findings(findings()), Settings(), "HR Director", b"not an image") is None


@pytest.mark.unit
async def test_a_candidate_the_grader_could_not_score_is_left_unjudged(monkeypatch: pytest.MonkeyPatch):
    """Too few usable grades is not a verdict on the drawing, so the candidate stays eligible as ungraded."""

    async def failing(*_args: object, **_options: object) -> object:
        raise GradingFailedError("Too few usable grades came back.")

    monkeypatch.setattr(portraits, "grade", failing)
    assert await judge_portrait(replying_with_findings(findings()), Settings(), "HR Director", drawing()) is None


@pytest.mark.component
@pytest.mark.record_store
async def test_the_queued_character_job_draws_three_candidates_and_has_them_judged(
    store: Store, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    """The worker's task is the one that brings the judge: a new persona gets the best of three, not the only one."""
    llm, prompts = studio()
    judged: list[str] = []

    async def judge(_llm: object, _settings: object, job_title: str, _raw: bytes) -> PortraitScore:
        judged.append(job_title)
        return PortraitScore(total=60 + len(judged), defect_floor=80)

    member = await store.personas.insert(SCOPE, persona())
    await request_character(store, Settings(), member, member.created_by)
    monkeypatch.setattr(characters, "Store", lambda: store)
    monkeypatch.setattr(characters, "LlmRun", lambda *args, **kwargs: llm)
    assert characters._judge_source == [portraits.available_judge], "importing the scorecards module installs it"
    monkeypatch.setattr(characters, "_judge_source", [lambda _settings: judge])
    await queue.run()
    saved = await store.personas.get(SCOPE, member.id)
    assert saved and saved.character and saved.character.face
    assert len(prompts) == 1 + CANDIDATES and judged == [member.name] * CANDIDATES


@pytest.mark.unit
def test_an_installation_that_cannot_grade_draws_without_a_judge():
    """Self-hosted installations without a grading model still get portraits, one candidate each."""
    text_only = Settings(
        deployment_preset="self-hosted", model_analysis="compatible:local-model", compatible_base_url="http://localhost:1"
    )
    assert portraits.available_judge(text_only) is None, "an endpoint that cannot read a PDF cannot judge a picture"
    assert portraits.available_judge(Settings()) is judge_portrait
