# pyright: strict
"""Publish weekly estimates from numeric grading usage, falling back to the benchmark per model and effort."""

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256

from personascore.general.backend.billing.judge_prices import PriceBook, TokenProfile, repository_book
from personascore.general.backend.config import Settings
from personascore.general.backend.llm.judges import JudgeConfiguration
from personascore.general.backend.store import Store
from personascore.general.backend.work.queue import sweeper
from personascore.ontology.backend.stored import now


async def published_prices(store: Store) -> tuple[str, PriceBook]:
    """Return an immutable weekly version or identify the measured fallback by its contents."""
    current = await store.judges.active_book()
    if current:
        return current
    book = repository_book()
    latest = max(profile.measured_at or "" for levels in book.profiles.values() for profile in levels.values())
    digest = sha256(book.model_dump_json().encode()).hexdigest()[:12]
    return f"benchmark/{latest[:10]}/{digest}", book


def custom_price(book: PriceBook, config: JudgeConfiguration, settings: Settings) -> int:
    """Price only deployment-enabled entries against the complete Standard reference."""
    allowed = settings.judge_models
    if allowed is None and settings.deployment_preset in ("local", "self-hosted"):
        allowed = [entry.model for entry in JudgeConfiguration.standard(settings).models]
    if allowed is not None and any(entry.model not in allowed for entry in config.models):
        raise ValueError("Choose a model enabled for custom Judges on this deployment.")
    if settings.billing_mode == "unmetered":
        return 0
    return book.milliscores(
        config, JudgeConfiguration.standard_terms(settings.effort_analysis, settings.grading_criteria_per_call)
    )


async def refresh(store: Store, today: datetime) -> None:
    """Publish at most one snapshot for the most recent complete UTC week."""
    end = (today - timedelta(days=today.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    current = await store.judges.active_book()
    if current and current[0] >= end.date().isoformat():
        return
    book = repository_book()
    totals: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    runs: dict[tuple[str, str], set[str]] = defaultdict(set)
    async for row in store.llm_calls.reference_usage(end - timedelta(days=28), end):
        if not row.job_id or not row.effort or row.effort not in book.profiles.get(row.model, {}):
            continue
        # Three distinct job identifiers suffice; memory stays bounded as traffic grows.
        key = (row.model, row.effort)
        if len(runs[key]) < 3:
            runs[key].add(row.job_id)
        t = totals[key]
        t["requests"] += 1
        t["criteria"] += row.criteria_count or 1
        t["input"] += row.input_tokens or 0
        t["read"] += row.cache_read_input_tokens or 0
        t["write"] += row.cache_write_input_tokens or 0
        # Keep the reported total when a provider omits the reasoning breakdown.
        t["output"] += row.output_tokens or 0
        t["reasoning"] += row.reasoning_tokens or 0
        t["known"] += int(row.reasoning_tokens is not None)
    visible = observations = 0
    for (model, effort), t in totals.items():
        count = t["requests"]
        if count < 30 or len(runs[model, effort]) < 3:
            continue
        # Low-volume combinations continue using the measured repository profile.
        divisor = Decimal(count)
        known = t["known"] == count
        # Normalize multi-criterion prompts to the single-criterion reference used by the estimator.
        extra = book.rubric_input_per_criterion.get(model, Decimal(0)) * (t["criteria"] - count)
        book.profiles[model][effort] = TokenProfile(
            requests=count,
            input_per_request=max(Decimal(0), (t["input"] - extra) / divisor),
            cache_read_per_request=t["read"] / divisor,
            cache_write_per_request=t["write"] / divisor,
            output_per_criterion=Decimal(t["output"]) / t["criteria"],
            reasoning_per_request=t["reasoning"] / divisor if known else None,
            measured_at=end.isoformat(),
        )
        if known:
            visible += t["output"] - t["reasoning"]
            observations += t["criteria"]
    if observations:
        book.visible_per_criterion = Decimal(visible) / observations
    await store.judges.publish(end, book)


@sweeper
async def refresh_judge_prices() -> None:
    """Refresh deployment prices on the first worker sweep of the week."""
    await refresh(Store(), now())
