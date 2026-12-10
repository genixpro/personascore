"""Price a custom Judge against Standard using the same measured workload."""

from decimal import Decimal

import pytest

from personascore.general.backend.config import Settings
from personascore.general.backend.llm.judges import JudgeConfiguration


@pytest.mark.unit
def test_identical_config_is_one_and_fewer_slots_cost_fractional_scores():
    from personascore.general.backend.billing.judge_prices import PriceBook, TokenProfile, TokenRate

    standard = JudgeConfiguration.standard(Settings())
    profile = TokenProfile(
        requests=30, input_per_request=Decimal(100), output_per_criterion=Decimal(50), reasoning_per_request=Decimal(10)
    )
    rate = TokenRate(input=Decimal(1), output=Decimal(3), cache_read=Decimal(0), cache_write=Decimal(0), source="fixture")
    book = PriceBook(
        criteria=5,
        visible_per_criterion=Decimal(50),
        rates={m.model: rate for m in standard.models},
        profiles={m.model: {"medium": profile} for m in standard.models},
    )
    single = standard.model_copy(update={"models": (standard.models[0].model_copy(update={"repeats": 1}),)})
    assert book.milliscores(standard, standard) == 1000
    assert book.milliscores(single, standard) == 111
    assert book.cost(single) == Decimal("0.001400")
    grouped = single.model_copy(update={"criteria_per_call": 2})
    assert book.cost(grouped) == Decimal("0.001140")
    # Two extra criteria share existing requests but their rubric text still has an input cost.
    book.rubric_input_per_criterion = {standard.models[0].model: Decimal(100)}
    assert book.cost(grouped) == Decimal("0.001340")
