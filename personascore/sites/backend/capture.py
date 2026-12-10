# pyright: strict
"""Taking a capture: ask a capturer for a page as a visitor would scroll it, then store what came back.

A capture is a PDF of overlapping screenshots, one per PDF page in reading order, plus the page's visible text.
What takes the screenshots is behind the `Capturer` protocol: the real one drives a browser (browser.py), and tests
pass a fake. This module decides which scroll positions are photographed and turns any result, including a site
that refuses, into a stored `ScoringEvidence` that says what happened.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from personascore.ontology.backend.enums import CaptureOutcome, Viewport
from personascore.ontology.backend.ids import new_id
from personascore.ontology.backend.scope import ProjectScope

if TYPE_CHECKING:
    from personascore.general.backend.store import FileStore, Store
    from personascore.general.backend.store.scoring_evidence import ScoringEvidence

log = logging.getLogger(__name__)

# Width and height of each screen size, in CSS pixels.
VIEWPORTS: dict[Viewport, tuple[int, int]] = {Viewport.desktop: (1440, 900), Viewport.phone: (390, 844)}
# The most screenshots one capture holds: each is an image the grader reads, so this bounds a grading's cost.
MAX_FRAMES = 12
# Each frame repeats this much of the one before, so nothing under a sticky header is lost between frames.
OVERLAP = 140

FAILED_DETAIL = "The page could not be loaded."


@dataclass(frozen=True)
class Captured:
    """What a capturer brings back from one page. Only an `ok` outcome carries a PDF."""

    outcome: CaptureOutcome
    detail: str | None = None
    final_url: str | None = None
    pdf: bytes | None = None
    text: str = ""
    frames: int = 0
    frames_skipped: int = 0
    page_height: int | None = None
    cover: bytes | None = None


class Capturer(Protocol):
    """Something that can capture a page. A Protocol, so the browser and test fakes share no base class."""

    async def capture(self, url: str, viewport: Viewport) -> Captured:
        """Capture `url` at `viewport`. A page that refuses or fails is an outcome, not an exception."""
        ...


def frame_stops(
    page_height: int, viewport_height: int, *, max_frames: int = MAX_FRAMES, overlap: int = OVERLAP
) -> tuple[list[int], int]:
    """The scroll positions to photograph, top first, and how many more a page this long would have needed.

    A visitor scrolling by just under a screen at a time stops at 0, then every `viewport_height - overlap`, and
    finally at the bottom. When that is more stops than `max_frames`, the stops kept are spread evenly from top to
    bottom, always with the first and the last, so a long page is sampled along its whole length rather than cut
    off part-way (the phase 0 capture spike lost the lower two fifths of a phone page to a plain cut).
    """
    last = max(0, page_height - viewport_height)
    step = max(1, viewport_height - overlap)
    stops = sorted({0, last, *range(step, last, step)})
    if len(stops) <= max_frames:
        return stops, 0
    if max_frames == 1:
        return [0], len(stops) - 1
    # Evenly spaced indexes over the full list; rounding can never repeat one because there are more stops than
    # frames, and the first and last indexes are exact.
    kept = [stops[round(i * (len(stops) - 1) / (max_frames - 1))] for i in range(max_frames)]
    return kept, len(stops) - max_frames


def scoring_evidence_folder(scope: ProjectScope, evidence_id: str) -> str:
    """Where one capture's files are kept, under its project's folder."""
    from personascore.general.backend.store import project_folder  # noqa: PLC0415  # Only the worker stores captures.

    return f"{project_folder(scope.workspace_id, scope.project_id)}scoring-evidence/{evidence_id}/"


async def take_capture(
    store: Store, files: FileStore, scope: ProjectScope, capturer: Capturer, *, url: str, viewport: Viewport
) -> ScoringEvidence:
    """Capture `url` and store the result in the project, whatever it was.

    Never raises for a page that cannot be captured: a capturer that crashes is recorded as a failed capture, so
    the caller always has a record to show. The crash itself is logged with its traceback, not shown to the user.
    """
    from personascore.general.backend.store.scoring_evidence import ScoringEvidence  # noqa: PLC0415  # Browser has no store.

    try:
        got = await capturer.capture(url, viewport)
    except Exception:
        log.exception("capture of %s failed", url)
        got = Captured(outcome=CaptureOutcome.failed, detail=FAILED_DETAIL)
    evidence_id = new_id("evd")
    pdf_path = text_path = digest = None
    cover_path = None
    if got.outcome == CaptureOutcome.ok and got.pdf:
        folder = scoring_evidence_folder(scope, evidence_id)
        pdf_path, text_path = f"{folder}{viewport}.pdf", f"{folder}{viewport}.txt"
        await files.put_bytes(pdf_path, got.pdf, "application/pdf")
        await files.put_bytes(text_path, got.text.encode("utf-8"), "text/plain; charset=utf-8")
        if got.cover:
            cover_path = f"{folder}cover.webp"
            await files.put_bytes(cover_path, got.cover, "image/webp")
        digest = hashlib.sha256(got.pdf).hexdigest()
    capture = ScoringEvidence(
        id=evidence_id,
        workspace_id=scope.workspace_id,
        project_id=scope.project_id,
        url=url,
        final_url=got.final_url,
        viewport=viewport,
        outcome=got.outcome,
        detail=got.detail,
        pdf_path=pdf_path,
        text_path=text_path,
        page_count=got.frames if pdf_path else 0,
        frames_skipped=got.frames_skipped if pdf_path else 0,
        page_height=got.page_height,
        pdf_sha256=digest,
        cover_path=cover_path,
    )
    await store.scoring_evidence.insert(scope, capture)
    await store.events.append(scope.project_id, ["scoring_evidence"])
    return capture
