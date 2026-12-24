"""Generated artwork is stored only as a small square WebP this code encoded; anything else is refused."""

import base64
import re
from io import BytesIO

import pytest
from PIL import Image, UnidentifiedImageError

from personascore.general.backend.llm import artwork
from personascore.general.backend.llm.artwork import (
    FACE_SIDE,
    THUMBNAIL_MAX_LENGTH,
    THUMBNAIL_PATTERN,
    THUMBNAIL_SIDE,
    face_data,
    thumbnail_data,
)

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


def test_a_judge_can_ask_for_a_larger_bounded_copy():
    """The grader reads a sharper copy than the stored thumbnail, still square and re-encoded here."""
    data = thumbnail_data(png(900, 900), 512)
    with Image.open(BytesIO(base64.b64decode(data.split(",")[1]))) as copy:
        assert (copy.format, copy.size) == ("WEBP", (512, 512))


def test_the_face_is_cut_from_the_top_centre_of_a_waist_up_portrait():
    """Small chips show the head, which a waist-up portrait places in the top centre, not the whole figure."""
    figure = Image.new("RGB", (640, 640), "white")
    figure.paste("red", (128, 13, 512, 397))  # the head box: 20% to 80% across, 2% to 62% down
    out = BytesIO()
    figure.save(out, "PNG")
    face = face_data(thumbnail_data(out.getvalue()))
    assert re.fullmatch(THUMBNAIL_PATTERN, face)
    with Image.open(BytesIO(base64.b64decode(face.split(",")[1]))) as crop:
        assert (crop.format, crop.size) == ("WEBP", (FACE_SIDE, FACE_SIDE))
        red, green, blue = crop.convert("RGB").resize((1, 1)).getpixel((0, 0))  # pyright: ignore[reportGeneralTypeIssues]
        assert red > 200 and green < 60 and blue < 60, "the crop holds the head box and none of the white around it"
