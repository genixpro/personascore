"""The weekly refresh promotes well-sampled grading usage into a deployment price book."""

import pytest


@pytest.mark.component
@pytest.mark.record_store
async def test_weekly_refresh_requires_enough_requests_and_independent_runs(store):
    from datetime import timedelta

    from personascore.general.backend.billing.judge_refresh import refresh
    from personascore.general.backend.llm.calls import LlmCall
    from personascore.ontology.backend.stored import now

    today = now()
    monday = (today - timedelta(days=today.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    for n in range(30):
        await store.llm_calls.record(
            LlmCall(
                id=f"llm_{n}",
                job_id=f"job_{n % 3}",
                purpose="grade",
                model="gpt-6-luna",
                effort="medium",
                delivery="online",
                criteria_count=1,
                input_tokens=400,
                output_tokens=100,
                reasoning_tokens=20,
                created_at=monday - timedelta(days=5),
            )
        )
    await refresh(store, today)
    await refresh(store, today)
    week, book = await store.judges.active_book()
    assert week == monday.date().isoformat()
    assert book.profiles["gpt-6-luna"]["medium"].input_per_request == 400
