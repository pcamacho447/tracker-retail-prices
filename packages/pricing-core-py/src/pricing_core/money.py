"""Exact integer-cent money conversion helpers."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math


def pen_to_cents(value: float | int | Decimal | None) -> int | None:
    """Converts a PEN amount to exact integer cents using ROUND_HALF_UP."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
        if not dec.is_finite():
            return None
        quantized = dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return int(quantized * 100)
    except (InvalidOperation, ValueError):
        return None


def cents_to_pen(cents: int | None) -> float | None:
    """Converts integer cents back to PEN rounded to 2 decimals."""
    if cents is None:
        return None
    return round(int(cents) / 100.0, 2)
