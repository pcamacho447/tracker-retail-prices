"""Deterministic multi-unit promotion parser in integer cents."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import re

from pricing_core.money import pen_to_cents

# 1. Precio fijo multi-unidad: "Lleva 3 por S/ 12.00", "Tag-p2x23.90|...", "2X28.9"
_RE_FIXED_CURRENCY = re.compile(
    r"(?:lleva\s*)?(\d+)\s*(?:por|x)\s*s\/?\.?\s*(\d+(?:\.\d+)?)\b",
    re.IGNORECASE,
)
_RE_FIXED_DECIMAL = re.compile(
    r"(?:tag-p)?(\d+)\s*[xX]\s*(\d+\.\d+)\b",
    re.IGNORECASE,
)
# 2. Segundo al/a/con X%: "2do al 70% de descuento", "2do a 50%", "Tag-p2con40|..."
_RE_SECOND_PCT = re.compile(
    r"(?:(?:2do|segundo)\s*(?:a|al|con)\s*(\d+)%|tag-p2con(\d+))",
    re.IGNORECASE,
)
# 3. Lleva N paga M: "2x1", "3x2", "Tag-p3x2|..." (entero M < N, sin punto decimal)
_RE_NXM = re.compile(
    r"(?:tag-p)?(\d+)\s*[xX]\s*(\d+)(?!\.\d)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ParsedPromoCents:
    promo_type: str
    min_qty: int
    combo_total_cents: int
    effective_unit_cents: int


def _build_promo_cents(
    unidades: int,
    combo_total_cents: int | None,
    selling_price_cents: int,
    promo_type: str,
) -> ParsedPromoCents | None:
    if unidades < 2 or combo_total_cents is None or combo_total_cents <= 0:
        return None
    if selling_price_cents <= 0:
        return None
    # Strict check: combo must actually be cheaper per unit than selling_price_cents
    if combo_total_cents >= unidades * selling_price_cents:
        return None
    eff_unit = round(combo_total_cents / unidades)
    if eff_unit <= 0 or eff_unit >= selling_price_cents:
        return None
    return ParsedPromoCents(
        promo_type=promo_type,
        min_qty=unidades,
        combo_total_cents=combo_total_cents,
        effective_unit_cents=eff_unit,
    )


def parse_promocion_texto_cents(
    texto: str | None,
    selling_price_cents: int,
) -> ParsedPromoCents | None:
    """Extracts a deterministic multi-unit promotion in integer cents, or None."""
    if not texto or not isinstance(texto, str):
        return None
    if not isinstance(selling_price_cents, int) or isinstance(selling_price_cents, bool) or selling_price_cents <= 0:
        return None

    clean = texto.strip()
    if not clean:
        return None

    # 1a. "Lleva N por S/ Y"
    m_curr = _RE_FIXED_CURRENCY.search(clean)
    if m_curr:
        n = int(m_curr.group(1))
        total_cents = pen_to_cents(float(m_curr.group(2)))
        return _build_promo_cents(n, total_cents, selling_price_cents, "nx_precio_fijo")

    # 1b. "Tag-p2x23.90" / "2X28.9"
    m_dec = _RE_FIXED_DECIMAL.search(clean)
    if m_dec:
        n = int(m_dec.group(1))
        total_cents = pen_to_cents(float(m_dec.group(2)))
        return _build_promo_cents(n, total_cents, selling_price_cents, "nx_precio_fijo")

    # 2. "2do al X%" / "Tag-p2con40"
    m_sec = _RE_SECOND_PCT.search(clean)
    if m_sec:
        pct_s = m_sec.group(1) or m_sec.group(2)
        pct = int(pct_s)
        if 0 < pct <= 100:
            total_cents = round(selling_price_cents * (1.0 + (100.0 - pct) / 100.0))
            return _build_promo_cents(2, total_cents, selling_price_cents, f"2do_al_{pct}pct")
        return None

    # 3. "2x1", "3x2", "Tag-p3x2"
    m_nxm = _RE_NXM.search(clean)
    if m_nxm:
        n = int(m_nxm.group(1))
        m = int(m_nxm.group(2))
        if 1 <= m < n <= 12:
            total_cents = selling_price_cents * m
            return _build_promo_cents(n, total_cents, selling_price_cents, f"{n}x{m}")

    return None


def parse_best_promo_cents(
    labels: Sequence[str] | None,
    selling_price_cents: int,
) -> ParsedPromoCents | None:
    """Evaluates raw promo labels and returns the lowest effective-unit-price promo."""
    if not labels or selling_price_cents <= 0:
        return None
    best: ParsedPromoCents | None = None
    for txt in labels:
        parsed = parse_promocion_texto_cents(txt, selling_price_cents)
        if parsed is None:
            continue
        if best is None or parsed.effective_unit_cents < best.effective_unit_cents:
            best = parsed
    return best
