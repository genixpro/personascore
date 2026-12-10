"""Versioned sandbox fixtures in whole scores and US cents. Bump VERSION when changing the price book."""

from pydantic import BaseModel, Field

VERSION = "sandbox-v2"
STARTER = 8
STANDARD = 1
PREMIUM = 3
RESEARCH = 100


class Pack(BaseModel):
    """One test price denominated in USD cents."""

    id: str = Field(description="Catalog key.")
    scores: int = Field(description="Number of scores in the pack.")
    cents: int = Field(description="Total sandbox price in USD cents.")


PACKS = [
    Pack(id="small", scores=100, cents=500),
    Pack(id="medium", scores=500, cents=2500),
    Pack(id="bulk", scores=2000, cents=10000),
]
