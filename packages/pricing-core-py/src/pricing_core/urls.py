"""URL normalization helpers for retailer product links."""

from __future__ import annotations

import re

_RE_TOTTUS_FALABELLA = re.compile(
    r"^https?://(?:www\.)?tottus\.falabella\.com\.pe/tottus-pe/product/(\d+)/([^/?#]+)(?:/(\d+))?(?:[?#].*)?$",
    re.IGNORECASE,
)
_RE_TOTTUS_ARTICULO = re.compile(
    r"^https?://(?:www\.)?tottus\.com\.pe/tottus-pe/articulo/(\d+)/([^/?#]+)(?:/(\d+))?(?:[?#].*)?$",
    re.IGNORECASE,
)


def normalize_tottus_product_url(
    product_url: str | None,
    sku_id: str | None,
) -> str | None:
    """Normalizes Tottus Falabella product URLs to working www.tottus.com.pe/tottus-pe/articulo/.../<sku_id>."""
    if not product_url or not isinstance(product_url, str):
        return None
    clean = product_url.strip()
    if not clean:
        return None

    sku = sku_id.strip() if isinstance(sku_id, str) and sku_id.strip() else None

    m_fal = _RE_TOTTUS_FALABELLA.match(clean)
    if m_fal:
        pid, slug, trailing_sku = m_fal.group(1), m_fal.group(2), m_fal.group(3)
        final_sku = sku or trailing_sku
        if final_sku:
            return f"https://www.tottus.com.pe/tottus-pe/articulo/{pid}/{slug}/{final_sku}"
        return f"https://www.tottus.com.pe/tottus-pe/articulo/{pid}/{slug}"

    m_art = _RE_TOTTUS_ARTICULO.match(clean)
    if m_art:
        pid, slug, trailing_sku = m_art.group(1), m_art.group(2), m_art.group(3)
        final_sku = trailing_sku or sku
        if final_sku:
            return f"https://www.tottus.com.pe/tottus-pe/articulo/{pid}/{slug}/{final_sku}"
        return f"https://www.tottus.com.pe/tottus-pe/articulo/{pid}/{slug}"

    return clean
