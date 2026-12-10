"""LeaseState: a lease document reads with defaults for what an older or partial document lacks."""

import pytest

from personascore.general.backend.work.leases import FREE, LeaseState

# Model validation in memory (test-tags.toml).
pytestmark = pytest.mark.unit


def test_a_partial_lease_reads_as_free_with_no_failures():
    """A lease that only ever had its back-off reset still reads: free, epoch 0, no failures."""
    state = LeaseState.model_validate({"_id": "project:project_1", "not_before": None})
    assert (state.until, state.epoch, state.failures, state.owner) == (FREE, 0, 0, None), f"unexpected state: {state}"
