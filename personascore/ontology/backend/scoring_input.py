# pyright: strict
"""Scoring inputs shared by quoting and execution."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from personascore.ontology.backend.enums import Viewport


class WebScoringInput(BaseModel):
    """A web page to capture in the selected browser viewport."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["web"] = Field(default="web", description="Web page input.")
    url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = Field(
        default=None, description="Web address. Omit it to use the project's website."
    )
    viewport: Viewport | None = Field(default=None, description="Browser viewport, defaulting to desktop.")

    @field_validator("url")
    @classmethod
    def web_address(cls, value: str | None) -> str | None:
        """Accept HTTP(S) inputs and default an empty address to the project website."""
        if not value:
            return None
        if not value.lower().startswith(("http://", "https://")):
            raise ValueError("Enter a web address starting with http:// or https://.")
        return value


class DocumentScoringInput(BaseModel):
    """A prepared native document to score."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["document"] = Field(description="Native document input.")
    document_id: str = Field(pattern=r"^doc_[0-9a-f]{16}$", description="Prepared document ID.")


type ScoringInput = Annotated[WebScoringInput | DocumentScoringInput, Field(discriminator="kind")]
