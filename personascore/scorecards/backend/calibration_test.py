"""Scorecard calibration keeps the required scale independent of quality exceptions."""

import pytest

from personascore.general.backend.store.scorecards import CALIBRATED_SCORES, Anchor, Criterion, require_calibrated_scale
from personascore.scorecards.backend.calibration import cosine_distance, word_distance

pytestmark = pytest.mark.unit


def test_calibration_requires_every_score():
    """Old criteria still parse, but a new rubric cannot omit any anchor."""
    criterion = Criterion(
        id="proof",
        question="Is there proof?",
        weight=1,
        anchors=[Anchor(score=score, text="A concrete example.") for score in CALIBRATED_SCORES],
    )
    require_calibrated_scale([criterion])
    with pytest.raises(ValueError, match="proof"):
        require_calibrated_scale([criterion.model_copy(update={"anchors": criterion.anchors[:-1]})])


def test_word_distance_ignores_case_and_punctuation():
    """Cosmetic changes must not make two descriptions count as distinct."""
    assert word_distance("A case study!", "a case study.") == 0
    assert word_distance("a case study", "a case report") == pytest.approx(1 / 3)


def test_embedding_distance_is_independent_of_vector_magnitude():
    """Only the angle between the embeddings affects similarity."""
    assert cosine_distance([1, 0], [8, 0]) == 0
    assert cosine_distance([1, 0], [0, 8]) == 1


def test_meta_total_uses_declared_weights_and_checks_criterion_ids():
    """A model cannot omit a quality criterion or supply its own total."""
    from personascore.scorecards.backend.calibration import META_SCORECARD, MetaFinding, MetaGrade, meta_result

    findings = [
        MetaFinding(criterion=c.id, score=score, feedback="An actionable note.")
        for c, score in zip(META_SCORECARD.criteria, [90, 70, 80, 100], strict=True)
    ]
    assert meta_result(MetaGrade(findings=findings))[0] == 83
    with pytest.raises(ValueError, match="exactly one"):
        meta_result(MetaGrade(findings=[*findings[:-1], findings[0]]))


async def test_neighbor_checks_catch_paraphrases_and_reuse_embeddings():
    """Lexically distinct paraphrases are caught by distance even when each description has adequate length."""
    from personascore.scorecards.backend.calibration import anchor_issues

    first = (
        "The pricing table names one customer on a plan. Their results appear below the price but lack a measurement date."
    )
    second = "A buyer is identified beside a subscription's cost. The page shows their outcome without explaining when it was measured or who verified it."
    card = Criterion(
        id="proof",
        question="Does the claim have support?",
        weight=1,
        anchors=[
            Anchor(score=50, text=first),
            Anchor(score=55, text=second),
        ],
    )
    seen = []

    async def embed(text):
        seen.append(text)
        return [1.0, 0.0]

    cache = {}
    for _ in range(2):
        (issue,) = await anchor_issues([card], embed, cache)
        assert "50/55" in issue and "cosine distance 0.000" in issue
    assert seen == [first, second]


def test_anchor_length_rejects_short_and_overlong_descriptions():
    """Sentence count and word count constrain separate aspects of an anchor."""
    from personascore.scorecards.backend.calibration import good_length

    assert good_length(
        "The visitor can inspect a worked example before signing up. A brief note shows which outcomes depend on the buyer's inputs."
    )
    assert good_length("The pricing table lists monthly fees for each plan alongside its included seat count.")
    assert not good_length("ordinary " * 60 + "input.")
    assert not good_length("It works. Very well.")
    assert not good_length("This is part of the example. " * 4)
    assert not good_length("ordinary " * 80 + "input. Then a second sentence adds more than five words.")


def test_invalid_embedding_cannot_confirm_anchor_quality():
    """A zero vector or mismatched vectors provide no semantic evidence."""
    for left, right in (([1, 2], [0, 0]), ([1], [1, 2])):
        with pytest.raises(ValueError, match="Invalid anchor embeddings"):
            cosine_distance(left, right)


async def test_an_unavailable_embedding_is_not_treated_as_a_pass():
    """A provider error cannot leave an unchecked anchor pair marked as passing."""
    from personascore.scorecards.backend.calibration import META_SCORECARD, anchor_issues

    async def embed(text):
        raise ValueError("embedding unavailable")

    with pytest.raises(ValueError, match="embedding unavailable"):
        await anchor_issues(META_SCORECARD.criteria[:1], embed, {})


async def test_meta_assessment_uses_the_rubric_and_checks_code_issues():
    """A numerically passing meta grade still reports anchors that failed deterministic validation."""
    from personascore.general.backend.llm.llm_testing import replying
    from personascore.scorecards.backend.calibration import META_SCORECARD, MetaFinding, MetaGrade, assess

    answer = MetaGrade(
        findings=[MetaFinding(criterion=c.id, score=85, feedback="Concrete feedback.") for c in META_SCORECARD.criteria]
    )
    llm, seen = replying(answer)
    chosen = META_SCORECARD.criteria[:1]
    unchanged = {a.text: [1.0, 0.0] for a in chosen[0].anchors}
    result = await assess(llm, "test", chosen, "Draft for this audience", 2, cache=unchanged)
    assert result.round == 2 and result.score == 85 and len(result.issues) == 15
    assert '"quality_rubric"' in str(seen)
    assert "Draft for this audience" in str(seen)


@pytest.mark.parametrize("title", ["?", "Does this work?", "This criterion title takes far too many words"])
def test_even_fallback_rubrics_need_a_short_title(title):
    from personascore.scorecards.backend.drafts import _check_candidate
    from personascore.scorecards.backend.rubrics import FIRST_IMPRESSION

    with pytest.raises(ValueError, match="title"):
        _check_candidate([FIRST_IMPRESSION[0].model_copy(update={"question": title})], migrating=False)


def test_an_existing_card_cannot_migrate_with_an_overlong_anchor():
    from personascore.scorecards.backend.drafts import _check_candidate
    from personascore.scorecards.backend.rubrics import FIRST_IMPRESSION

    criterion = FIRST_IMPRESSION[0].model_copy(deep=True)
    criterion.anchors[0].text = "word " * 60 + "end."
    with pytest.raises(ValueError, match=criterion.id):
        _check_candidate([criterion], migrating=True)
