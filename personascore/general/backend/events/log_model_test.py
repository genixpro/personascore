"""The event log's models: an event names only topics browsers know, and counters start at zero."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from personascore.general.backend.events.log import Event, EventCounter

# Model validation in memory (test-tags.toml).
pytestmark = pytest.mark.unit


def test_an_event_only_carries_known_topics():
    """A topic browsers do not know would make them refetch nothing; it fails when the event is built or read."""
    at = datetime(2026, 1, 1, tzinfo=UTC)
    Event(id="proj_1:1", project_id="proj_1", seq=1, topics=["score_runs", "scoring_evidence"], at=at)
    with pytest.raises(ValidationError, match="unknown topics"):
        Event(id="proj_1:2", project_id="proj_1", seq=2, topics=["users"], at=at)


def test_a_counter_reads_with_its_project_id_as_the_id():
    """`event_seqs` documents are keyed by project id and hold the last sequence number."""
    counter = EventCounter.model_validate({"_id": "proj_1", "seq": 7})
    assert (counter.id, counter.seq) == ("proj_1", 7), f"unexpected counter: {counter}"
