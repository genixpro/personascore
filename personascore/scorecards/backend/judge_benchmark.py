# pyright: strict
"""Developer benchmark for the repository Judge price book using synthetic grading evidence."""

from __future__ import annotations

import argparse
import asyncio
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import yaml
from genai_prices import Usage, __version__, calc_price
from PIL import Image, ImageDraw, ImageFont

from personascore.general.backend.billing.judge_prices import BOOK, PriceBook, TokenProfile, TokenRate, measure
from personascore.general.backend.config import REPO_ROOT, STANDARD_MODELS, ModelEffort, Settings, get_settings
from personascore.general.backend.llm.calls import LlmCall
from personascore.general.backend.llm.judges import JudgeConfiguration, JudgeModel
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store.local_records import atomic_write
from personascore.general.backend.store.scorecards import CardContent
from personascore.scorecards.backend.grading import grade


def token_rate(model: str) -> TokenRate:
    """Read the pinned provider price snapshot at the reference workload's short-context tier."""
    provider = "openai" if model.startswith("gpt-") else "google"

    def per_million(usage: Usage) -> Decimal:
        return calc_price(usage, model, provider_id=provider).total_price * 1000000

    return TokenRate(
        input=per_million(Usage(input_tokens=1)),
        output=per_million(Usage(output_tokens=1)),
        cache_read=per_million(Usage(input_tokens=1, cache_read_tokens=1)),
        cache_write=per_million(Usage(input_tokens=1, cache_write_tokens=1)),
        source=f"genai-prices {__version__}, {provider}/{model}",
    )


def evidence() -> bytes:
    """A fixed warehouse handover page usable without a browser or remote assets."""
    sheet = Image.new("RGB", (900, 1100), "white")
    drawing = ImageDraw.Draw(sheet)
    drawing.multiline_text(
        (48, 64),
        "Shift handover for warehouse supervisors\n\n"
        "Give the incoming shift a clear list of open incidents,\n"
        "stock exceptions and equipment checks.\n\n"
        "Every issue has an owner and a due time.\n"
        "Print the handover or send it to the shift lead.\n\n"
        "Plans start at $20 per warehouse per month.\n"
        "Try a sample shift without signing up.",
        font=ImageFont.load_default(size=25),
        fill="black",
        spacing=16,
    )
    stream = BytesIO()
    sheet.save(stream, format="PDF")
    return stream.getvalue()


def _load_book(output: Path, criteria: int) -> PriceBook:
    if output.exists():
        return PriceBook.model_validate_json(output.read_bytes())
    return PriceBook(criteria=criteria, visible_per_criterion=Decimal(0), rates={}, profiles={})


async def _sample(settings: Settings, card: CardContent, pdf: bytes, config: JudgeConfiguration) -> TokenProfile:
    rows: list[LlmCall] = []

    async def record(row: LlmCall) -> None:
        if row.input_tokens is not None and row.output_tokens is not None and row.criteria_count:
            rows.append(row)

    llm = LlmRun(record_call=record)
    try:
        await grade(llm, settings, card, pdf=pdf, pages=1, judge=config)
    finally:
        await llm.aclose()
    return measure(rows)


def rubric_slope(single: TokenProfile, grouped: TokenProfile, criteria: int) -> Decimal:
    """Measure rubric growth independently of which prompt tokens hit the provider cache."""

    def prompt(profile: TokenProfile) -> Decimal:
        return profile.input_per_request + profile.cache_read_per_request + profile.cache_write_per_request

    return max(Decimal(0), (prompt(grouped) - prompt(single)) / (criteria - 1))


async def benchmark(models: list[str], efforts: list[ModelEffort], repeats: int, output: Path) -> None:
    """Publish the entire candidate book only after all requested measurements succeed."""
    settings = get_settings()
    if any(model.startswith("gpt-") for model in models) and not settings.openai_api_key:
        raise ValueError("Set OPENAI_API_KEY for the OpenAI benchmark.")
    if any(not model.startswith("gpt-") for model in models):
        settings.vertex_project()
    if any(not m.startswith(("gpt-", "gemini-", "claude-")) for m in models):
        raise ValueError("Select a model supported by the PDF grading adapters.")
    # All models receive the same rubric and PDF.
    card = CardContent.model_validate(yaml.safe_load((REPO_ROOT / "examples/landing-page/card.yaml").read_bytes()))
    book = await asyncio.to_thread(_load_book, output, len(card.criteria))
    pdf = evidence()
    for model in models:
        book.rates[model] = token_rate(model)
        # Unsupported reasoning levels must never silently benchmark a different effective level.
        for effort in efforts:
            if model.startswith("gemini-") and effort in ("max", "xhigh"):
                raise ValueError(f"{model} does not support {effort} reasoning.")
            entry = JudgeModel(model=model, effort=effort, repeats=repeats)
            profile = await _sample(settings, card, pdf, JudgeConfiguration(models=(entry,), criteria_per_call=1))
            book.profiles.setdefault(model, {})[effort] = profile
        # Pair one full-rubric request with the single-criterion baseline using the same evidence and model.
        grouped = await _sample(
            settings,
            card,
            pdf,
            JudgeConfiguration(
                models=(JudgeModel(model=model, effort=efforts[0], repeats=1),), criteria_per_call=len(card.criteria)
            ),
        )
        book.rubric_input_per_criterion[model] = rubric_slope(book.profiles[model][efforts[0]], grouped, len(card.criteria))
    known = [p for levels in book.profiles.values() for p in levels.values() if p.reasoning_per_request is not None]
    if known:
        # Benchmark requests contain exactly one criterion.
        book.visible_per_criterion = sum(
            (p.output_per_criterion - (p.reasoning_per_request or 0)) * p.requests for p in known
        ) / Decimal(sum(p.requests for p in known))
    atomic_write(output, book.model_dump_json(indent=2).encode() + b"\n", overwrite=True)


def main() -> None:
    """Parse operator selections and run the live grading benchmark."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", action="append", help="Model to measure. Repeat to select more than one.")
    parser.add_argument("--effort", action="append", choices=("low", "medium", "high", "xhigh", "max"))
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--out", type=Path, default=BOOK)
    # Validate the selection before issuing paid requests.
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Choose a positive repeat count.")
    try:
        asyncio.run(
            benchmark(args.model or list(STANDARD_MODELS), args.effort or ["low", "medium", "high"], args.repeats, args.out)
        )
    except ValueError as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
