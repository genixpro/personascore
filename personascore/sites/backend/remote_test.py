"""The isolated capture service must return identical page evidence across its process boundary."""

import pytest

from personascore.ontology.backend.enums import CaptureOutcome
from personascore.sites.backend.capture import Captured
from personascore.sites.backend.remote import CapturePacket

pytestmark = [pytest.mark.unit]


def test_arbitrary_pdf_bytes_survive_transport():
    page = Captured(outcome=CaptureOutcome.ok, pdf=b"%PDF-\xff", text="Café", frames=1)
    packed = CapturePacket.model_validate(page)
    assert CapturePacket.model_validate_json(packed.model_dump_json()).captured() == page


def test_cover_survives_capture_transport():
    page = Captured(outcome=CaptureOutcome.ok, pdf=b"%PDF", frames=1, cover=b"RIFF\xffWEBP")
    assert CapturePacket.model_validate_json(CapturePacket.model_validate(page).model_dump_json()).captured() == page
