# pyright: strict
"""Generated artwork as the app keeps it: a small square WebP embedded in the document that shows it.

An image model's answer is untrusted bytes of any size. `thumbnail_data` is the one way they become something the
app stores: decoded as a raster image only, bounded before and after decoding, cropped square and re-encoded, so
what reaches the database and the browser is always a few kilobytes of WebP that this code wrote itself. Persona
portraits (personas/backend/characters.py) and scorecard avatars (scorecards/backend/avatars.py) both use it.

A persona portrait shows its subject from the waist up, which is too much figure for a chip a few dozen pixels
wide. `face_data` cuts the head from a stored portrait for those sizes.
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
FACE_SIDE = 160
"""A face crop's width and height in pixels: sharp on a dense screen in the largest chip that shows one."""
_FACE_BOX = (0.20, 0.02, 0.80, 0.62)
"""Where a waist-up portrait's head sits, as fractions of its side: left, top, right, bottom. The illustrator is told
to centre the head in the top half at a third of the image height (personas/backend/characters.py)."""
_RAW_LIMIT = 16_000_000
"""The most bytes, and the most pixels, an answer may have before it is refused undecoded."""


def thumbnail_data(raw: bytes, side: int = THUMBNAIL_SIDE) -> str:
    """Decode only raster formats and return a bounded square thumbnail as a WebP data address.

    `side` is the thumbnail's width and height: the stored size by default, larger for the copy a grader reads.

    Raises ValueError for an answer too large to decode safely; an answer that is not an image raises Pillow's own
    error. Either way nothing is stored.
    """
    if len(raw) > _RAW_LIMIT:
        raise ValueError("Artwork exceeds the download limit")
    with Image.open(BytesIO(raw), formats=["PNG", "JPEG", "WEBP"]) as image:
        if image.width * image.height > _RAW_LIMIT:
            raise ValueError("Artwork exceeds the pixel limit")
        thumbnail = ImageOps.fit(image.convert("RGB"), (side, side), method=Image.Resampling.LANCZOS)
        out = BytesIO()
        thumbnail.save(out, "WEBP", quality=82)
    return "data:image/webp;base64," + base64.b64encode(out.getvalue()).decode("ascii")


def face_data(portrait: str) -> str:
    """Cut the head from a waist-up portrait thumbnail and return it as a smaller WebP data address.

    `portrait` is an address this module made, so it decodes as WebP or raises Pillow's own error.
    """
    with Image.open(BytesIO(base64.b64decode(portrait.partition(",")[2])), formats=["WEBP"]) as image:
        left, top, right, bottom = _FACE_BOX
        box = (
            round(left * image.width),
            round(top * image.height),
            round(right * image.width),
            round(bottom * image.height),
        )
        face = ImageOps.fit(image.convert("RGB").crop(box), (FACE_SIDE, FACE_SIDE), method=Image.Resampling.LANCZOS)
        out = BytesIO()
        face.save(out, "WEBP", quality=82)
    return "data:image/webp;base64," + base64.b64encode(out.getvalue()).decode("ascii")
