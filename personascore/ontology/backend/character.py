# pyright: strict
"""An invented name and its small illustrated portrait travel together in persona snapshots."""

from pydantic import BaseModel, Field


class PersonaCharacter(BaseModel):
    """A fictional visual identity generated from a persona's professional context."""

    first_name: str = Field(min_length=1, max_length=40, description="The character's invented first name.")
    portrait: str = Field(
        pattern=r"^data:image/webp;base64,[A-Za-z0-9+/]+=*$",
        max_length=200_000,
        description="A resized WebP portrait embedded in the snapshot so shared profiles survive deletion.",
    )
    # Left out when absent: directory versions hash the character, and an older portrait must keep its version.
    face: str | None = Field(
        default=None,
        pattern=r"^data:image/webp;base64,[A-Za-z0-9+/]+=*$",
        max_length=200_000,
        exclude_if=lambda value: value is None,
        description="A close crop of the head for small chips. Absent on a portrait that frames only the head.",
    )
