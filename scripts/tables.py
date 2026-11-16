from __future__ import annotations

import json
import re
from datetime import date, timedelta
from typing import Any

RAW_RETENTION_DAYS: int = 7
VTEX_RETAILERS: frozenset[str] = frozenset({"plazavea", "metro", "wong"})

_PERIOD_RE = re.compile(r"^(\d{4})-(\d{2})_(\d{4})-(\d{2})$")
_VALID_START_MONTHS = (1, 3, 5, 7, 9, 11)


def period_of(d: date) -> str:
    """Returns the bimonthly period tag YYYY-MM_YYYY-MM for a given date."""
    start_m = ((d.month - 1) // 2) * 2 + 1
    end_m = start_m + 1
    return f"{d.year}-{start_m:02d}_{d.year}-{end_m:02d}"


def period_bounds(period: str) -> tuple[date, date]:
    """Returns (start_date, end_date) for a bimonthly period, or raises ValueError."""
    m = _PERIOD_RE.match(period)
    if not m:
        raise ValueError(f"Invalid bimonthly period format: {period}")

    y1, m1, y2, m2 = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
    if y1 != y2 or m1 not in _VALID_START_MONTHS or m2 != m1 + 1:
        raise ValueError(f"Invalid bimonthly period months: {period}")

    start_date = date(y1, m1, 1)
    if m2 == 12:
        end_date = date(y1, 12, 31)
    else:
        end_date = date(y1, m2 + 1, 1) - timedelta(days=1)

    return start_date, end_date


def extract_promotions(
    retailer: str,
    raw_payload: str | None,
    sku_id: str,
    seller_id: str | None,
) -> list[str]:
    """Extracts sorted distinct promotion labels from raw JSON payload."""
    if not raw_payload:
        return []

    try:
        data = json.loads(raw_payload)
    except Exception:
        return []

    if not isinstance(data, dict):
        return []

    promos: set[str] = set()

    if retailer in VTEX_RETAILERS:
        items = data.get("items")
        if isinstance(items, list):
            target_item: dict[str, Any] | None = None
            for it in items:
                if isinstance(it, dict) and str(it.get("itemId")) == str(sku_id):
                    target_item = it
                    break

            if target_item:
                sellers = target_item.get("sellers")
                if isinstance(sellers, list) and sellers:
                    target_seller: dict[str, Any] | None = None
                    if seller_id is not None:
                        for s in sellers:
                            if isinstance(s, dict) and str(s.get("sellerId")) == str(seller_id):
                                target_seller = s
                                break
                    else:
                        for s in sellers:
                            if isinstance(s, dict) and s.get("sellerDefault") is True:
                                target_seller = s
                                break
                        if not target_seller and isinstance(sellers[0], dict):
                            target_seller = sellers[0]

                    if target_seller:
                        offer = target_seller.get("commertialOffer")
                        if isinstance(offer, dict):
                            teasers = offer.get("PromotionTeasers")
                            if isinstance(teasers, list) and teasers:
                                for t in teasers:
                                    if isinstance(t, dict):
                                        name = t.get("Name")
                                        if name and isinstance(name, str):
                                            promos.add(name.strip())
                            else:
                                raw_teasers = offer.get("Teasers")
                                if isinstance(raw_teasers, list):
                                    for t in raw_teasers:
                                        if isinstance(t, dict):
                                            name = t.get("<Name>k__BackingField")
                                            if name and isinstance(name, str):
                                                promos.add(name.strip())

    elif retailer == "tottus":
        badges = data.get("multipurposeBadges")
        if isinstance(badges, list):
            for b in badges:
                if isinstance(b, dict):
                    lbl = b.get("label")
                    if lbl and isinstance(lbl, str):
                        promos.add(lbl.strip())

    return sorted(promos)
