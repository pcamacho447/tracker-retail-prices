"""Read verified deals and inflated discounts from the catalog snapshot."""

from __future__ import annotations

import sqlite3

from catalog_deals_service.schemas import FakeDiscountHighlight, Retailer

AUDITED_DEAL_SELECT = """
    SELECT d.*, ti.slug
    FROM audited_deals d
    JOIN trade_items ti ON ti.trade_item_id = d.trade_item_id
"""

_TRAP_FROM = "FROM offers o JOIN trade_items ti ON ti.trade_item_id = o.trade_item_id"
_TRAP_SORT = "advertised_discount_pct DESC, inflated_gap_cents DESC, o.trade_item_id, o.retailer"


def audited_deal_scope(
    department: str | None,
    retailer: Retailer | None,
    only_fmcg: bool,
) -> tuple[list[str], list[str]]:
    where = ["1=1"]
    params = []
    if department:
        where.append("d.department_slug = ?")
        params.append(department)
    if retailer:
        where.append("d.retailer = ?")
        params.append(retailer)
    if only_fmcg:
        where.append("d.es_fmcg_core = 1")
    return where, params


def trap_scope(
    department: str | None,
    retailer: Retailer | None,
    only_fmcg: bool,
) -> tuple[str, list[str]]:
    where = [
        "o.is_fake_discount = 1",
        "o.list_price_cents > o.selling_price_cents",
        "o.availability_status <> 'out_of_stock'",
    ]
    params = []
    if department:
        where.append("ti.department_slug = ?")
        params.append(department)
    if retailer:
        where.append("o.retailer = ?")
        params.append(retailer)
    if only_fmcg:
        where.append("ti.es_fmcg_core = 1")
    return " AND ".join(where), params


def count_traps(con: sqlite3.Connection, where_sql: str, params: list[str]) -> int:
    return int(con.execute(f"SELECT COUNT(*) {_TRAP_FROM} WHERE {where_sql}", params).fetchone()[0])


def read_traps(
    con: sqlite3.Connection,
    where_sql: str,
    params: list[str],
    data_dt: str,
    *,
    limit: int,
    offset: int = 0,
) -> list[FakeDiscountHighlight]:
    rows = con.execute(
        f"""
        SELECT o.trade_item_id, ti.slug, o.retailer, ti.canonical_name,
               ti.brand, ti.department_slug, COALESCE(o.image_thumb_url, ti.image_thumb_url) AS image_thumb_url,
               o.selling_price_cents, o.list_price_cents, o.median_30d_cents,
               ROUND((o.list_price_cents - o.selling_price_cents) * 100.0 / o.list_price_cents, 2)
                   AS advertised_discount_pct,
               o.delta_vs_median_30d_pct, o.list_price_cents - o.selling_price_cents AS inflated_gap_cents,
               o.availability_status, ? AS data_dt
        {_TRAP_FROM}
        WHERE {where_sql}
        ORDER BY {_TRAP_SORT}
        LIMIT ? OFFSET ?
        """,
        [data_dt, *params, limit, offset],
    )
    return [FakeDiscountHighlight.model_validate(dict(row)) for row in rows]
