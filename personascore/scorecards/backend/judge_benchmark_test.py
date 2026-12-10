"""Benchmark the real fixture through offline, deterministic grading usage."""

import sys
from pathlib import Path

import pytest

from personascore.general.backend.billing.judge_prices import PriceBook
from personascore.general.backend.config import Settings
from personascore.general.backend.llm.calls import LlmCall
from personascore.scorecards.backend import judge_benchmark

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("model", ["gpt-6-luna", "gemini-3.1-flash-lite"])
def test_benchmark_regenerates_selected_model_and_keeps_prior_measurements(tmp_path: Path, monkeypatch, model):
    output = tmp_path / "book.json"
    monkeypatch.setattr(judge_benchmark, "get_settings", lambda: Settings(openai_api_key="test", gcp_project="test"))

    async def respond(llm, settings, card, *, pdf, pages, judge):
        assert pdf.startswith(b"%PDF") and pages == 1
        for i, _ in enumerate(card.criteria):
            await llm.record_call(
                LlmCall(
                    id=f"llm_{i}",
                    purpose="grade",
                    model=judge.models[0].model,
                    criteria_count=1,
                    input_tokens=200,
                    output_tokens=80,
                    reasoning_tokens=30,
                )
            )

    monkeypatch.setattr(judge_benchmark, "grade", respond)
    for effort in ("medium", "low"):
        monkeypatch.setattr(sys, "argv", ["benchmark", "--model", model, "--effort", effort, "--out", str(output)])
        judge_benchmark.main()
    book = PriceBook.model_validate_json(output.read_bytes())
    assert set(book.profiles[model]) == {"medium", "low"}
    assert book.visible_per_criterion == 50
    assert book.profiles[model]["medium"].requests == 5


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["--repeats", "0"], "positive repeat count"),
        (["--model", "gpt-example"], "OPENAI_API_KEY"),
        (["--model", "unknown-model"], "supported by the PDF grading adapters"),
        (["--model", "gemini-3.1-flash-lite", "--effort", "max"], "does not support max"),
    ],
)
def test_invalid_benchmark_keeps_the_existing_book(tmp_path, monkeypatch, capsys, arguments, message):
    output = tmp_path / "book.json"
    original = judge_benchmark.BOOK.read_bytes()
    output.write_bytes(original)
    monkeypatch.setattr(judge_benchmark, "get_settings", lambda: Settings(openai_api_key="", gcp_project="test"))
    monkeypatch.setattr(sys, "argv", ["benchmark", "--out", str(output), *arguments])
    with pytest.raises(SystemExit) as error:
        judge_benchmark.main()
    assert error.value.code != 0
    assert message in capsys.readouterr().err
    assert output.read_bytes() == original
