"""A capturer for tests: returns what it was told to, and records what it was asked for. No browser, no network."""

from __future__ import annotations

from personascore.ontology.backend.enums import CaptureOutcome, Viewport
from personascore.sites.backend.capture import Captured

# Not a real PDF: nothing in the tests opens it, they only check it is stored and handed to the grader unchanged.
FAKE_PDF = b"%PDF-1.7 fake capture"


def captured(**fields: object) -> Captured:
    """A successful three-frame capture; override what the test is about."""
    base: dict[str, object] = {
        "outcome": CaptureOutcome.ok,
        "final_url": "https://acme.example/",
        "pdf": FAKE_PDF,
        "text": "Acme. Dashboards for small shops.",
        "frames": 3,
        "page_height": 2400,
    }
    return Captured(**(base | fields))  # type: ignore[arg-type]


class FakeCapturer:
    """Answers every capture with `result`, or raises `error` if one is given."""

    def __init__(self, result: Captured | None = None, error: Exception | None = None) -> None:
        self.result = result or captured()
        self.error = error
        self.asked: list[tuple[str, Viewport]] = []

    async def capture(self, url: str, viewport: Viewport) -> Captured:
        self.asked.append((url, viewport))
        if self.error is not None:
            raise self.error
        return self.result
