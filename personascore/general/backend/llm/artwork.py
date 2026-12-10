# pyright: strict
"""Generated artwork as the app keeps it: a small square WebP embedded in the document that shows it.

An image model's answer is untrusted bytes of any size. `thumbnail_data` is the one way they become something the
app stores: decoded as a raster image only, bounded before and after decoding, cropped square and re-encoded, so
what reaches the database and the browser is always a few kilobytes of WebP that this code wrote itself. Persona
portraits (personas/backend/characters.py) and scorecard avatars (scorecards/backend/avatars.py) both use it.
"""

from __future__ import annotations

import base64
from io import BytesIO

from PIL import Image, ImageOps

THUMBNAIL_PATTERN = r"^data:image/webp;base64,[A-Za-z0-9+/]+=*$"
"""What a stored thumbnail looks like: a WebP data address and nothing else, so a field can refuse any other."""
THUMBNAIL_MAX_LENGTH = 200_000
"""The longest stored thumbnail, in characters: several times what a 320-pixel WebP needs."""
THUMBNAIL_SIDE = 320
"""A thumbnail's width and height in pixels: sharp on a dense screen at every size the app shows artwork."""
_RAW_LIMIT = 16_000_000
"""The most bytes, and the most pixels, an answer may have before it is refused undecoded."""


def thumbnail_data(raw: bytes) -> str:
    """Decode only raster formats and return a bounded square thumbnail as a WebP data address.

    Raises ValueError for an answer too large to decode safely; an answer that is not an image raises Pillow's own
    error. Either way nothing is stored.
    """
    if len(raw) > _RAW_LIMIT:
        raise ValueError("Artwork exceeds the download limit")
    with Image.open(BytesIO(raw), formats=["PNG", "JPEG", "WEBP"]) as image:
        if image.width * image.height > _RAW_LIMIT:
            raise ValueError("Artwork exceeds the pixel limit")
        side = (THUMBNAIL_SIDE, THUMBNAIL_SIDE)
        thumbnail = ImageOps.fit(image.convert("RGB"), side, method=Image.Resampling.LANCZOS)
        out = BytesIO()
        thumbnail.save(out, "WEBP", quality=82)
    return "data:image/webp;base64," + base64.b64encode(out.getvalue()).decode("ascii")
