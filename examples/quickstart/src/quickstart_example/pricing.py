"""Pricing helpers used by the quickstart worked example."""

from decimal import Decimal


def total_with_tax(subtotal: Decimal, tax_rate: Decimal) -> Decimal:
    """Return subtotal plus tax, rounded to cents."""
    if subtotal < 0:
        raise ValueError("subtotal must not be negative")
    if tax_rate < 0:
        raise ValueError("tax_rate must not be negative")
    return (subtotal * (Decimal(1) + tax_rate)).quantize(Decimal("0.01"))
