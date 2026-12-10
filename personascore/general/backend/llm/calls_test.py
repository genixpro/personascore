"""The LlmCall model reads every call the client has logged, including those stored with ObjectIds."""

import pytest
from bson import ObjectId

from personascore.general.backend.llm.calls import LlmCall

# The LlmCall model in memory (test-tags.toml).
pytestmark = pytest.mark.unit


def test_calls_logged_before_the_model_read_with_their_objectid_as_the_id():
    """Older calls were inserted without an id, so MongoDB gave them ObjectIds; they must still load."""
    oid = ObjectId()
    call = LlmCall.model_validate({"_id": oid, "purpose": "extract CIM.pdf", "model": "claude", "input_tokens": 10})
    assert call.id == str(oid), f"expected the ObjectId's hex string as the id, got {call.id!r}"


def test_a_call_round_trips_with_its_id_as_underscore_id():
    """What the client writes reads back unchanged, with the id stored as `_id`."""
    call = LlmCall(id="llm_1", project_id="proj_1", purpose="split", model="claude", stop_reason="end_turn")
    written = call.to_record()
    assert written["_id"] == "llm_1", f"expected _id to hold the id, got {written}"
    assert "id" not in written, "the id must be written as `_id` only"
    assert LlmCall.model_validate(written) == call, "reading back what was written must give the same call"
