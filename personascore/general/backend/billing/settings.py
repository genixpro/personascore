# pyright: strict
"""Installation settings owned by billing."""

from typing import Literal

from pydantic import BaseModel, Field


class BillingSettings(BaseModel):
    """Settings declared in the `[billing]` section."""

    billing_mode: Literal["prepaid", "unmetered"] = Field(default="prepaid", description="Workspace credit policy.")
    personal_starter_scores: int | None = Field(
        default=None, ge=1, description="One-time starter scores for newly created personal prepaid workspaces."
    )
    stripe_mode: Literal["test", "live"] = Field(default="test", description="Stripe environment for score purchases.")
    stripe_secret_key: str = Field(default="", repr=False, description="Stripe API key for the selected mode.")
    stripe_webhook_secret: str = Field(default="", repr=False, description="Signing secret for this Stripe endpoint.")
    billing_origin: str = Field(default="http://localhost:5470", description="Trusted app origin for Checkout returns.")
