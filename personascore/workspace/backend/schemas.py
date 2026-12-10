# pyright: strict
"""The workspace module's request and response shapes: the signed-in user, their organizations and projects."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from personascore.general.backend.api.schemas import AddressedOut, JobOut, Out
from personascore.ontology.backend.enums import MemberRole
from personascore.ontology.backend.ids import AnalysisId, OrgId, ProjectId

# Limits on what the new-project form accepts. Generous for real input, small enough that a brief can always be
# put in a model prompt whole.
NAME_MAX = 120
URL_MAX = 2000
BRIEF_MAX = 2000
CATEGORY_MAX = 80
ALTERNATIVE_MAX = 60
MOST_ALTERNATIVES = 5


class OrgOut(AddressedOut):
    """An organization the signed-in user belongs to."""

    id: OrgId = Field(description="The organization's id.")
    name: str = Field(description="The name shown in the app.")
    role: MemberRole = Field(description="What the user may do there.")
    manage_api_keys: bool = Field(
        default=False, description="Whether this member, an owner, can manage the workspace's API keys."
    )
    personal: bool = Field(description="Whether this is the user's own personal organization.")


class MeOut(Out):
    """GET /api/me: the signed-in user and the organizations they can work in."""

    uid: str = Field(description="The user's id.")
    email: str | None = Field(default=None, description="The account's email address, when it has one.")
    name: str | None = Field(default=None, description="The account's display name, when it has one.")
    orgs: list[OrgOut] = Field(description="The user's organizations, personal one first. Never empty.")


class ProductOut(Out):
    """What a project's product is, as the user described it."""

    url: str | None = Field(default=None, description="The product's website, if the user gave one.")
    brief: str = Field(default="", description="A short description of the product in the user's words.")
    category: str = Field(default="", description="The kind of product in a few words.")
    alternatives: list[str] = Field(
        default_factory=list[str], description="The named products a buyer would compare it with."
    )


class ProjectOut(AddressedOut):
    """One project."""

    id: ProjectId = Field(description="The project's id.")
    org_id: OrgId = Field(description="The organization it belongs to.")
    name: str = Field(description="The project's name.")
    product: ProductOut = Field(description="The product the project studies.")
    created_by: str = Field(description="The uid of the user who made it.")
    created_at: datetime = Field(description="When it was made (UTC).")


# A request body, so a plain BaseModel: `Out`'s defaults-are-present rule only describes responses.
class MarketContext(BaseModel):
    """Portable market context shared by project creation and product editing."""

    category: Annotated[str, StringConstraints(strip_whitespace=True, max_length=CATEGORY_MAX)] = Field(
        default="", description='The kind of product in a few words: "product analytics".'
    )
    alternatives: list[
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=ALTERNATIVE_MAX)]
    ] = Field(
        default_factory=list[str],
        max_length=MOST_ALTERNATIVES,
        description="Up to five named products a buyer would compare it with.",
    )


class ProjectCreate(MarketContext):
    """The body of POST /api/orgs/{org_id}/projects: what the new-project form collects. Unknown fields are refused."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX)] = Field(
        description='The project\'s name, e.g. "Acme onboarding".'
    )
    product_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=URL_MAX)] | None = Field(
        default=None, description="The product's website. Optional; http or https only."
    )
    brief: Annotated[str, StringConstraints(strip_whitespace=True, max_length=BRIEF_MAX)] = Field(
        default="", description="A short description of the product. Optional."
    )

    @field_validator("product_url")
    @classmethod
    def _web_address(cls, value: str | None) -> str | None:
        """Keep only http and https addresses; an empty field means none was given.

        The address is later opened by the server to read the product's site, so any other scheme (`file:`,
        `javascript:`) is refused here, at the first place it could enter.
        """
        if not value:
            return None
        if not value.lower().startswith(("http://", "https://")):
            raise ValueError("Enter a web address starting with http:// or https://.")
        return value


def _web_address(value: str | None) -> str | None:
    """Keep only http and https addresses; an empty field means none was given."""
    if not value:
        return None
    if not value.lower().startswith(("http://", "https://")):
        raise ValueError("Enter a web address starting with http:// or https://.")
    return value


class ProductUpdate(MarketContext):
    """The body of PUT /api/projects/{project_id}/product: the product's whole description, as the form holds it."""

    model_config = ConfigDict(extra="forbid")

    url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=URL_MAX)] | None = Field(
        default=None, description="The product's website. Optional; http or https only."
    )
    brief: Annotated[str, StringConstraints(strip_whitespace=True, max_length=BRIEF_MAX)] = Field(
        default="", description="What the product is, who it is for and what it does for them."
    )

    @field_validator("url")
    @classmethod
    def _address(cls, value: str | None) -> str | None:
        """Keep only http and https addresses; an empty field means none."""
        return _web_address(value)


class AnalysisCreate(BaseModel):
    """The body of POST /api/projects/{project_id}/product/analysis."""

    model_config = ConfigDict(extra="forbid")

    url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=URL_MAX)] | None = Field(
        default=None, description="The website to read. Optional: the project's own website when left out."
    )

    @field_validator("url")
    @classmethod
    def _address(cls, value: str | None) -> str | None:
        """Keep only http and https addresses; an empty field means the project's own website."""
        return _web_address(value)


class ProductAnalysisOut(Out):
    """How a reading of the product's website proposed to describe the product. Nothing in it is saved yet."""

    id: AnalysisId = Field(description="The reading's id.")
    created_at: datetime = Field(description="When the reading finished (UTC).")
    url: str = Field(description="The website that was read.")
    brief: str = Field(description="What the product is, who it is for and what it does for them.")
    category: str = Field(description="The kind of product in a few words.")
    alternatives: list[str] = Field(description="The named products a buyer would compare it with.")


class ProductSetupOut(Out):
    """The project's product description, and the newest reading of its website if one was asked for."""

    product: ProductOut = Field(description="The description as saved.")
    analysis: ProductAnalysisOut | None = Field(
        default=None, description="What the newest finished reading proposed; null if the site was never read."
    )
    analysis_job: JobOut | None = Field(default=None, description="The newest reading's job; null if none was started.")


class AddressIdentity(Out):
    """A public URL component and the database identity used by the browser's live cache."""

    segment: str = Field(description="Canonical URL segment.")
    id: str = Field(description="Identity for app requests and subscriptions.")


class ProjectAddress(Out):
    """Resolved components of a project URL."""

    project: AddressIdentity = Field(description="The project component.")
    resources: dict[str, AddressIdentity] = Field(description="Resource components resolved within this project.")
