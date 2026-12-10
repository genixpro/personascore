"""LlmCallLog: logged calls read back as LlmCall models, per run, oldest first."""

from datetime import timedelta

import pytest

from personascore.general.backend.llm.calls import LlmCall
from personascore.general.backend.store import Store

# A repository against a real MongoDB (test-tags.toml).
pytestmark = [pytest.mark.component, pytest.mark.record_store]


async def test_calls_are_logged_and_listed_by_job(store: Store):
    """`for_job` returns the job's calls in the order they were made, and no other job's."""
    a = LlmCall(id="llm_a", job_id="job_1", purpose="split", model="m")
    b = LlmCall(id="llm_b", job_id="job_1", purpose="extract", model="m", created_at=a.created_at + timedelta(seconds=1))
    for call in (a, b, LlmCall(id="llm_c", job_id="job_2", purpose="split", model="m")):
        await store.llm_calls.record(call)
    assert [c.id for c in await store.llm_calls.for_job("job_1")] == ["llm_a", "llm_b"], "expected job_1's calls"
