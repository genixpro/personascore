"""Taking a capture: which scroll positions are photographed, and that every result is stored with what happened."""

from __future__ import annotations

import hashlib
import itertools

import pytest

from personascore.conftest import PROJECT_ID, WORKSPACE_ID
from personascore.general.backend.store import LocalFileStore, Store
from personascore.general.backend.store.store_testing import SCOPE
from personascore.ontology.backend.enums import CaptureOutcome, Viewport
from personascore.sites.backend.capture import FAILED_DETAIL, frame_stops, take_capture
from personascore.sites.backend.capture_testing import FAKE_PDF, FakeCapturer, captured


@pytest.mark.unit
def test_a_page_no_taller_than_the_screen_is_one_frame():
    assert frame_stops(900, 900) == ([0], 0)
    assert frame_stops(400, 900) == ([0], 0)


@pytest.mark.unit
def test_frames_step_by_a_screen_less_the_overlap_and_end_at_the_bottom():
    # 900 high, 140 repeated: stops every 760, and a last one flush with the bottom of a 2400-high page.
    assert frame_stops(2400, 900) == ([0, 760, 1500], 0)


@pytest.mark.unit
def test_a_long_page_is_sampled_along_its_whole_length_not_cut_short():
    stops, skipped = frame_stops(30_000, 900, max_frames=12)
    assert len(stops) == 12
    assert stops[0] == 0, "the first screen is always kept"
    assert stops[-1] == 30_000 - 900, "and so is the bottom of the page"
    assert stops == sorted(set(stops)), "in reading order, none repeated"
    # 0, 760, ..., 28880 is 39 stops, plus the bottom: 40 in all.
    assert skipped == 40 - 12
    gaps = [b - a for a, b in itertools.pairwise(stops)]
    assert max(gaps) - min(gaps) <= 2 * 760, "the kept frames are spread evenly"


@pytest.mark.unit
def test_a_cap_of_one_frame_keeps_the_top():
    assert frame_stops(5000, 900, max_frames=1) == ([0], 6)


@pytest.mark.record_store
@pytest.mark.component
async def test_a_successful_capture_is_stored_with_its_files(store: Store, files: LocalFileStore):
    capturer = FakeCapturer(captured(frames=3, frames_skipped=2))
    capture = await take_capture(store, files, SCOPE, capturer, url="https://acme.example", viewport=Viewport.desktop)
    assert capturer.asked == [("https://acme.example", Viewport.desktop)]
    assert capture.outcome == CaptureOutcome.ok
    assert (capture.page_count, capture.frames_skipped, capture.page_height) == (3, 2, 2400)
    assert capture.final_url == "https://acme.example/"
    assert capture.pdf_sha256 == hashlib.sha256(FAKE_PDF).hexdigest()
    # Under the project's own folder, so deleting the project removes them and no other tenant's path can match.
    assert capture.pdf_path is not None
    assert capture.pdf_path == f"workspaces/{WORKSPACE_ID}/projects/{PROJECT_ID}/scoring-evidence/{capture.id}/desktop.pdf"
    assert capture.text_path is not None
    assert await files.get_bytes(capture.pdf_path) == FAKE_PDF
    assert (await files.get_bytes(capture.text_path)).decode() == "Acme. Dashboards for small shops."
    assert await store.scoring_evidence.get(SCOPE, capture.id) == capture
    assert [e["topics"] for e in await store.events.since(PROJECT_ID, 0, 10)] == [["scoring_evidence"]]


@pytest.mark.record_store
@pytest.mark.component
async def test_a_refused_capture_is_stored_with_the_reason_and_no_files(store: Store, files: LocalFileStore):
    refused = captured(outcome=CaptureOutcome.blocked, detail="The site turned the capture away (HTTP 403).", pdf=None)
    capture = await take_capture(
        store, files, SCOPE, FakeCapturer(refused), url="https://acme.example", viewport=Viewport.desktop
    )
    assert (capture.outcome, capture.detail) == (CaptureOutcome.blocked, "The site turned the capture away (HTTP 403).")
    assert (capture.pdf_path, capture.text_path, capture.page_count, capture.pdf_sha256) == (None, None, 0, None)
    assert await store.scoring_evidence.get(SCOPE, capture.id) == capture


@pytest.mark.record_store
@pytest.mark.component
async def test_a_capturer_that_crashes_is_recorded_as_a_failed_capture(store: Store, files: LocalFileStore):
    crashing = FakeCapturer(error=RuntimeError("browser closed unexpectedly at /private/path"))
    capture = await take_capture(store, files, SCOPE, crashing, url="https://acme.example", viewport=Viewport.desktop)
    assert capture.outcome == CaptureOutcome.failed
    # The user is told it failed, never the exception's own text.
    assert capture.detail == FAILED_DETAIL
