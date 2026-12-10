"""The capture model: a capture that succeeded has its frames, and one that did not has none."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from personascore.general.backend.store.store_testing import capture
from personascore.ontology.backend.enums import CaptureOutcome

pytestmark = pytest.mark.unit


def test_a_successful_capture_needs_its_pdf_and_a_frame():
    assert capture().page_count == 3
    for missing in ({"pdf_path": None}, {"page_count": 0}):
        with pytest.raises(ValidationError, match="needs its PDF"):
            capture(**missing)


def test_a_capture_that_did_not_succeed_holds_no_frames():
    refused = capture(outcome=CaptureOutcome.blocked, detail="The site answered 403.", pdf_path=None, page_count=0)
    assert refused.outcome == CaptureOutcome.blocked
    with pytest.raises(ValidationError, match="holds no pages"):
        capture(outcome=CaptureOutcome.blocked)
