"""Catalog-wide comparisons using one eligible offer per trade item and retailer."""

from __future__ import annotations

import sqlite3

from catalog_deals_service.schemas import (
    CardProgram,
    CatalogDuelResponse,
    CatalogDuelRow,
    ChainRankingItem,
    ChainRankingResponse,
    Retailer,
)
from catalog_deals_service.snapshot import CatalogSnapshotState


def _eligible_offers(
    department: str | None,
    cards_held: list[CardProgram],
    only_fmcg: bool,
    include_listed_unknown: bool,
    *,
    comparable_only: bool = False,
    retailers: tuple[Retailer, Retailer] | None = None,
) -> tuple[str, list[str]]:
    item_filters = ["1=1"]
    params: list[str] = []
    if department:
        item_filters.append("department_slug = ?")
        params.append(department)
    if only_fmcg:
        item_filters.append("es_fmcg_core = 1")
    if comparable_only:
        item_filters.append("n_retailers >= 2")

    price_sql = "o.selling_price_cents"
    cards = sorted(set(cards_held))
    if cards:
        card_placeholders = ",".join("?" for _ in cards)
        price_sql = f"""
            CASE WHEN o.card_price_cents IS NOT NULL AND o.card_program IN ({card_placeholders})
                 THEN MIN(o.selling_price_cents, o.card_price_cents)
                 ELSE o.selling_price_cents END
        """
        params.extend(cards)

    offer_filters = ["o.availability_status = 'in_stock'"]
    if include_listed_unknown:
        offer_filters[0] = "o.availability_status IN ('in_stock', 'listed_unknown')"
    if retailers:
        offer_filters.append("o.retailer IN (?, ?)")
        params.extend(retailers)

    sql = f"""
        scoped_items AS (
            SELECT trade_item_id
            FROM trade_items
            WHERE {" AND ".join(item_filters)}
        ),
        eligible_offers AS (
            SELECT o.trade_item_id, o.retailer, {price_sql} AS effective_cents
            FROM scoped_items ti JOIN offers o USING (trade_item_id)
            WHERE {" AND ".join(offer_filters)}
        )
    """
    return sql, params


def read_chain_ranking(
    con: sqlite3.Connection,
    state: CatalogSnapshotState,
    department: str | None,
    cards_held: list[CardProgram],
    only_fmcg: bool,
    include_listed_unknown: bool,
) -> ChainRankingResponse:
    eligible_sql, params = _eligible_offers(
        department, cards_held, only_fmcg, include_listed_unknown, comparable_only=True
    )
    rows = con.execute(
        f"""
        WITH {eligible_sql},
        coverage AS (
            SELECT retailer, COUNT(*) AS covered_items FROM eligible_offers GROUP BY retailer
        ),
        shared_items AS (
            SELECT trade_item_id
            FROM eligible_offers
            GROUP BY trade_item_id
            HAVING COUNT(*) >= 2 AND COUNT(*) = (SELECT COUNT(*) FROM coverage)
        ),
        totals AS (
            SELECT retailer, SUM(effective_cents) AS total_cents
            FROM eligible_offers JOIN shared_items USING (trade_item_id)
            GROUP BY retailer
        ),
        basket AS (
            SELECT (SELECT COUNT(*) FROM scoped_items) AS comparable_count,
                   (SELECT COUNT(*) FROM shared_items) AS shared_count
        )
        SELECT coverage.retailer, coverage.covered_items, totals.total_cents,
               basket.comparable_count, basket.shared_count
        FROM basket
        LEFT JOIN coverage ON TRUE
        LEFT JOIN totals USING (retailer)
        ORDER BY total_cents IS NULL, total_cents ASC, covered_items DESC, retailer ASC
        """,
        params,
    ).fetchall()
    comparable_count = rows[0]["comparable_count"]
    base_cents = next((row["total_cents"] for row in rows if row["total_cents"] is not None), None)
    return ChainRankingResponse(
        snapshot_id=state.snapshot_id,
        data_dt=state.data_dt,
        comparable_items=comparable_count,
        shared_items=rows[0]["shared_count"],
        items=[
            ChainRankingItem(
                retailer=row["retailer"],
                covered_items=row["covered_items"],
                coverage_pct=round(row["covered_items"] * 100.0 / comparable_count, 2) if comparable_count else 0.0,
                total_cents=row["total_cents"],
                index_base_100=(
                    round(row["total_cents"] * 100.0 / base_cents, 2)
                    if base_cents and row["total_cents"] is not None
                    else None
                ),
            )
            for row in rows
            if row["retailer"] is not None
        ],
    )


def read_catalog_duel(
    con: sqlite3.Connection,
    state: CatalogSnapshotState,
    left: Retailer,
    right: Retailer,
    department: str | None,
    cards_held: list[CardProgram],
    only_fmcg: bool,
    include_listed_unknown: bool,
    top_n: int,
) -> CatalogDuelResponse:
    eligible_sql, params = _eligible_offers(
        department, cards_held, only_fmcg, include_listed_unknown, retailers=(left, right)
    )
    rows = con.execute(
        f"""
        WITH {eligible_sql},
        outcomes AS (
            SELECT l.trade_item_id, l.effective_cents AS left_cents, r.effective_cents AS right_cents,
                   CASE WHEN l.effective_cents < r.effective_cents THEN 'left'
                        WHEN l.effective_cents > r.effective_cents THEN 'right'
                        ELSE 'tie' END AS winner,
                   ABS(l.effective_cents - r.effective_cents) AS diff_cents
            FROM eligible_offers l JOIN eligible_offers r USING (trade_item_id)
            WHERE l.retailer = ? AND r.retailer = ?
        ),
        summary AS (
            SELECT COUNT(*) AS common_count,
                   COUNT(*) FILTER (WHERE winner = 'left') AS left_wins_count,
                   COUNT(*) FILTER (WHERE winner = 'right') AS right_wins_count,
                   COUNT(*) FILTER (WHERE winner = 'tie') AS ties_count,
                   COALESCE(SUM(left_cents), 0) AS left_total_cents,
                   COALESCE(SUM(right_cents), 0) AS right_total_cents
            FROM outcomes
        ),
        ranked AS (
            SELECT *,
                   ROW_NUMBER() OVER (PARTITION BY winner ORDER BY diff_cents DESC, trade_item_id) AS win_rank,
                   ROW_NUMBER() OVER (ORDER BY diff_cents DESC, trade_item_id ASC) AS sample_rank
            FROM outcomes
        )
        SELECT summary.*, ranked.*, ti.slug, ti.canonical_name, ti.brand, ti.image_thumb_url
        FROM summary
        LEFT JOIN ranked ON (winner <> 'tie' AND win_rank <= ?) OR sample_rank <= ?
        LEFT JOIN trade_items ti USING (trade_item_id)
        ORDER BY sample_rank
        """,
        [*params, left, right, top_n, top_n],
    ).fetchall()
    left_total, right_total = rows[0]["left_total_cents"], rows[0]["right_total_cents"]
    cheaper_total = min(left_total, right_total)
    higher_total = max(left_total, right_total)
    savings_cents = higher_total - cheaper_total
    left_wins: list[CatalogDuelRow] = []
    right_wins: list[CatalogDuelRow] = []
    sample: list[CatalogDuelRow] = []
    for row in rows:
        if row["trade_item_id"] is None:
            continue
        item = CatalogDuelRow.model_validate(dict(row))
        if row["sample_rank"] <= top_n:
            sample.append(item)
        if row["win_rank"] <= top_n:
            if item.winner == "left":
                left_wins.append(item)
            elif item.winner == "right":
                right_wins.append(item)

    return CatalogDuelResponse(
        snapshot_id=state.snapshot_id,
        data_dt=state.data_dt,
        left=left,
        right=right,
        common_count=rows[0]["common_count"],
        left_wins_count=rows[0]["left_wins_count"],
        right_wins_count=rows[0]["right_wins_count"],
        ties_count=rows[0]["ties_count"],
        left_total_cents=left_total,
        right_total_cents=right_total,
        winner="left" if left_total < right_total else "right" if right_total < left_total else "tie",
        diff_pct=round(savings_cents * 100.0 / cheaper_total, 2) if cheaper_total else 0.0,
        savings_pct=round(savings_cents * 100.0 / higher_total, 2) if higher_total > 0 else 0.0,
        top_left_wins=sorted(left_wins, key=lambda item: (-item.diff_cents, item.trade_item_id)),
        top_right_wins=sorted(right_wins, key=lambda item: (-item.diff_cents, item.trade_item_id)),
        sample_rows=sample,
    )
