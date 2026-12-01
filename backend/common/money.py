"""Decimal money helpers. All monetary maths in Fodee goes through here."""
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def D(value) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def q(value) -> Decimal:
    """Quantize to 2 decimal places using commercial rounding."""
    return D(value).quantize(CENT, rounding=ROUND_HALF_UP)


def percent_of(amount, percent) -> Decimal:
    return q(D(amount) * D(percent) / Decimal("100"))
