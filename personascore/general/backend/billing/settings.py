# pyright: strict
"""Installation settings owned by billing."""

from typing import Literal

from pydantic import BaseModel, Field


class BillingSettings(BaseModel):
    """Settings declared in the `[billing]` section."""

    billing_mode: Literal["prepaid", "unmetered"] = Field(default="prepaid", description="Workspace credit policy.")
    personal_starter_credits: int | None = Field(
        default=None, ge=1, description="One-time starter credits for newly created personal prepaid workspaces."
    )
    stripe_mode: Literal["test", "live"] = Field(default="test", description="Stripe environment for credit purchases.")
    stripe_secret_key: str = Field(default="", repr=False, description="Stripe API key for the selected mode.")
    stripe_webhook_secret: str = Field(default="", repr=False, description="Signing secret for this Stripe endpoint.")
    checkout_return_origin: str | None = Field(
        default=None, description="Optional trusted origin for Checkout returns. Defaults to the public origin."
    )
