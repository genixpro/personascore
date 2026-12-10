# pyright: strict
"""Installation settings owned by tenancy."""

from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field


class AuthSettings(BaseModel):
    """Settings declared in the `[auth]` section."""

    auth_mode: Literal["shared_identity", "password", "oidc", "firebase"] | None = Field(
        default=None, description="Human sign-in mode: shared identity, password, OIDC or Firebase."
    )
    auth_allow_private_network: bool = Field(default=False, description="Allow the shared identity beyond loopback.")
    oidc_issuer: str = Field(default="", description="Trusted OIDC issuer URL.")
    oidc_client_id: str = Field(default="", description="Registered OIDC client identifier.")
    oidc_client_secret: str = Field(default="", repr=False, description="OIDC confidential client secret.")
    oidc_session_key: str = Field(default="", repr=False, description="Operator secret for temporary OIDC state cookies.")
    firebase_api_key: str = Field(
        default="", description="Firebase web API key, sent to the browser by /api/config. Public by design."
    )
    firebase_auth_domain: str = Field(default="", description="Firebase Auth domain the browser signs in through.")
    firebase_app_id: str = Field(default="", description="Firebase web app id sent to the browser.")
    auth_dev_user: str | None = Field(
        default=None,
        description="Skip sign-in and act as this email address when `runtime_environment` is `local`.",
    )
    directory_reviewer_user_ids: list[str] = Field(
        default_factory=list, description="User ids permitted to review directory submissions."
    )

    def oidc_issue(self, canonical_origin: str | None) -> str | None:
        """Return the first configuration requirement for enabling OIDC."""
        issuer = urlsplit(self.oidc_issuer)
        if issuer.scheme != "https" or not issuer.hostname or issuer.query or issuer.fragment:
            return "Set OIDC_ISSUER to the provider's HTTPS issuer."
        if not self.oidc_client_id or len(self.oidc_session_key) < 32:
            return "Configure OIDC_CLIENT_ID and a random OIDC_SESSION_KEY of at least 32 characters."
        if not canonical_origin:
            return "Set PUBLIC_ORIGIN to the canonical origin for OIDC callbacks."
        return None
