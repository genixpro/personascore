"""Versioned prices in credits and US cents. Bump VERSION when changing the price book."""

from decimal import Decimal

from pydantic import BaseModel, Field

from personascore.ontology.backend.credits import CreditText

VERSION = "sandbox-v2"
STARTER = 8
STANDARD = 1
PREMIUM = 3
RESEARCH = 100


class CreditPack(BaseModel):
    """One pack price denominated in USD cents."""

    id: str = Field(description="Catalog key.")
    credits: CreditText = Field(description="Number of credits in the pack.")
    cents: int = Field(description="Total price in USD cents.")


PACKS = [
    CreditPack(id="small", credits=Decimal(100), cents=500),
    CreditPack(id="medium", credits=Decimal(500), cents=2500),
    CreditPack(id="bulk", credits=Decimal(2000), cents=10000),
]
