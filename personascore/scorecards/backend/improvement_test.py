"""Comparison keys follow the effective Judge configuration across saved revisions."""

import pytest

from personascore.general.backend.config import STANDARD_PANEL, Settings
from personascore.general.backend.llm.judges import JudgeConfiguration
from personascore.general.backend.store.store_testing import score_run
from personascore.scorecards.backend.improvement import review_web_run


@pytest.mark.unit
def test_older_standard_runs_match_a_renamed_equivalent_judge():
    config = JudgeConfiguration.standard(Settings(grading_criteria_per_call=2))
    older = score_run(model=STANDARD_PANEL, effort="medium", grading_criteria_per_call=2)
    renamed = older.model_copy(update={"model": "Review", "judge": config})
    assert review_web_run(older) == review_web_run(renamed)
    other = renamed.model_copy(update={"judge": config.model_copy(update={"criteria_per_call": 1})})
    assert review_web_run(renamed) != review_web_run(other)
