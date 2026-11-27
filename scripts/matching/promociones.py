"""Parser determinístico de promociones multi-unidad (`2x1`, `3x2`, `2do al X%`, `NxS/Y`)."""

from __future__ import annotations

from dataclasses import dataclass
import math
import re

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
class EffectivePromo:
    unidades: int
    precio_total: float
    precio_unitario_efectivo: float
    tipo_promo: str

    @property
    def unidades_requeridas(self) -> int:
        return self.unidades

    @property
    def precio_total_combo(self) -> float:
        return self.precio_total


def _build_promo(unidades: int, total: float, selling_price: float, tipo: str) -> EffectivePromo | None:
    if unidades < 2 or not math.isfinite(total) or total <= 0.0:
        return None
    eff_unit = total / float(unidades)
    if not math.isfinite(eff_unit) or eff_unit <= 0.0 or eff_unit >= selling_price:
        return None
    return EffectivePromo(
        unidades=unidades,
        precio_total=round(total, 4),
        precio_unitario_efectivo=round(eff_unit, 4),
        tipo_promo=tipo,
    )


def parse_promocion_texto(texto: str | None, selling_price: float) -> EffectivePromo | None:
    """Extrae una promoción multi-unidad determinística o devuelve `None` si no aplica."""
    if not texto or not isinstance(texto, str):
        return None
    if not isinstance(selling_price, (int, float)) or not math.isfinite(selling_price) or selling_price <= 0.0:
        return None

    clean = texto.strip()
    if not clean:
        return None

    # 1a. "Lleva N por S/ Y"
    m_curr = _RE_FIXED_CURRENCY.search(clean)
    if m_curr:
        n = int(m_curr.group(1))
        total = float(m_curr.group(2))
        return _build_promo(n, total, selling_price, "nx_precio_fijo")

    # 1b. "Tag-p2x23.90" / "2X28.9"
    m_dec = _RE_FIXED_DECIMAL.search(clean)
    if m_dec:
        n = int(m_dec.group(1))
        total = float(m_dec.group(2))
        return _build_promo(n, total, selling_price, "nx_precio_fijo")

    # 2. "2do al X%" / "Tag-p2con40"
    m_sec = _RE_SECOND_PCT.search(clean)
    if m_sec:
        pct_s = m_sec.group(1) or m_sec.group(2)
        pct = int(pct_s)
        if 0 < pct <= 100:
            total = selling_price * (1.0 + (100.0 - pct) / 100.0)
            return _build_promo(2, total, selling_price, f"2do_al_{pct}pct")
        return None

    # 3. "2x1", "3x2", "Tag-p3x2"
    m_nxm = _RE_NXM.search(clean)
    if m_nxm:
        n = int(m_nxm.group(1))
        m = int(m_nxm.group(2))
        if 1 <= m < n <= 12:
            total = selling_price * float(m)
            return _build_promo(n, total, selling_price, f"{n}x{m}")

    return None
