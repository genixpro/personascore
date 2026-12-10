"""Generated artwork is stored only as a small square WebP this code encoded; anything else is refused."""

import base64
import re
from io import BytesIO

import pytest
from PIL import Image, UnidentifiedImageError

from personascore.general.backend.llm import artwork
from personascore.general.backend.llm.artwork import THUMBNAIL_MAX_LENGTH, THUMBNAIL_PATTERN, THUMBNAIL_SIDE, thumbnail_data

pytestmark = pytest.mark.unit


def png(width: int, height: int) -> bytes:
    """A plain PNG of this size, as an image model might return."""
    out = BytesIO()
    Image.new("RGB", (width, height), "teal").save(out, "PNG")
    return out.getvalue()


def test_an_image_of_any_shape_becomes_a_square_webp_address_a_stored_field_accepts():
    """A tall answer is cropped square, shrunk and re-encoded, and fits the pattern and length the models require."""
    data = thumbnail_data(png(800, 1200))
    assert re.fullmatch(THUMBNAIL_PATTERN, data), "the address must match the pattern stored fields check"
    assert len(data) <= THUMBNAIL_MAX_LENGTH
    with Image.open(BytesIO(base64.b64decode(data.split(",")[1]))) as thumbnail:
        assert (thumbnail.format, thumbnail.size) == ("WEBP", (THUMBNAIL_SIDE, THUMBNAIL_SIDE))


@pytest.mark.parametrize("raw", [b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"GIF89a" + b"\0" * 32, b""])
def test_an_answer_that_is_not_a_raster_image_is_refused(raw: bytes):
    """Markup, an unlisted format and an empty answer never become stored artwork."""
    with pytest.raises(UnidentifiedImageError):
        thumbnail_data(raw)


def test_an_answer_too_large_to_decode_safely_is_refused_before_decoding(monkeypatch: pytest.MonkeyPatch):
    """Both limits apply: the bytes received, and the pixels they claim to hold."""
    monkeypatch.setattr(artwork, "_RAW_LIMIT", 10_000)
    with pytest.raises(ValueError, match="pixel limit"):
        thumbnail_data(png(200, 200))
    with pytest.raises(ValueError, match="download limit"):
        thumbnail_data(b"\0" * 10_001)
