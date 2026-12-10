# pyright: strict
"""Credit amounts stored at thousandth precision and transmitted as decimal strings."""

from decimal import Decimal
from typing import Annotated

from pydantic import Field, PlainSerializer

CreditAmount = Annotated[Decimal, Field(decimal_places=3, allow_inf_nan=False)]


def _credit_text(amount: Decimal) -> str:
    text = format(amount, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


CreditText = Annotated[CreditAmount, PlainSerializer(_credit_text, when_used="json")]
