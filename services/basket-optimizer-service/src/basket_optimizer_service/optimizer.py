"""Exact global basket optimizer across 1 to 4 supermarkets using pricing-core."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
import sqlite3

from pricing_core.pricing import EvaluatedLineCost, OfferPricingInput, evaluate_offer_cost

from basket_optimizer_service.schemas import (
    BasketOptimizeRequest,
    BasketOptimizeResponse,
    BestSplitSummary,
    LineBreakdown,
    MissingItem,
    NextTierHintModel,
    Retailer,
    SingleStoreSummary,
    SubstituteSuggestion,
    WarningCode,
)

ALL_RETAILERS: tuple[Retailer, ...] = ("plazavea", "metro", "wong", "tottus")


@dataclass(frozen=True)
class _EvaluatedOffer:
    retailer: Retailer
    availability_status: str
    evaluated: EvaluatedLineCost


def optimize_basket_query(
    con: sqlite3.Connection,
    req: BasketOptimizeRequest,
    *,
    snapshot_id: str,
    data_dt: str,
) -> BasketOptimizeResponse:
    # 1. Merge duplicate trade_item_id entries preserving first-seen order
    merged_qty: dict[str, int] = {}
    for item in req.items:
        merged_qty[item.trade_item_id] = merged_qty.get(item.trade_item_id, 0) + item.qty
    ordered_ids = list(merged_qty.keys())
    n_items = len(ordered_ids)

    placeholders = ",".join("?" for _ in ordered_ids)
    item_rows = con.execute(
        f"""
        SELECT trade_item_id, slug, canonical_name, comparison_group_id
        FROM basket_items
        WHERE trade_item_id IN ({placeholders})
        """,
        ordered_ids,
    ).fetchall()
    items_meta = {str(r["trade_item_id"]): r for r in item_rows}

    offer_rows = con.execute(
        f"""
        SELECT trade_item_id, retailer, availability_status, selling_price_cents,
               card_price_cents, card_program, promo_type, promo_min_qty,
               promo_combo_total_cents
        FROM basket_offers
        WHERE trade_item_id IN ({placeholders})
        """,
        ordered_ids,
    ).fetchall()

    cards_held = frozenset(req.cards_held)
    evals_by_item: dict[str, dict[Retailer, _EvaluatedOffer]] = {tid: {} for tid in ordered_ids}
    for r in offer_rows:
        avail = str(r["availability_status"])
        if avail == "out_of_stock":
            continue
        if not req.include_listed_unknown and avail == "listed_unknown":
            continue
        tid = str(r["trade_item_id"])
        retailer: Retailer = r["retailer"]
        qty = merged_qty[tid]
        ev = evaluate_offer_cost(
            OfferPricingInput(
                selling_price_cents=int(r["selling_price_cents"]),
                card_price_cents=int(r["card_price_cents"]) if r["card_price_cents"] is not None else None,
                card_program=r["card_program"],
                promo_type=r["promo_type"],
                promo_min_qty=int(r["promo_min_qty"]) if r["promo_min_qty"] is not None else None,
                promo_combo_total_cents=(
                    int(r["promo_combo_total_cents"]) if r["promo_combo_total_cents"] is not None else None
                ),
            ),
            qty=qty,
            cards_held=cards_held,
        )
        evals_by_item[tid][retailer] = _EvaluatedOffer(
            retailer=retailer,
            availability_status=avail,
            evaluated=ev,
        )

    # 2. Single-store ranking
    single_summaries: list[SingleStoreSummary] = []
    for r in ALL_RETAILERS:
        covered = 0
        total_cents = 0
        for tid in ordered_ids:
            ev_off = evals_by_item[tid].get(r)
            if ev_off is not None:
                covered += 1
                total_cents += ev_off.evaluated.line_total_cents
        missing_cnt = n_items - covered
        single_summaries.append(
            SingleStoreSummary(
                retailer=r,
                covered_items=covered,
                missing_items_count=missing_cnt,
                total_cents=total_cents,
                complete=(missing_cnt == 0),
            )
        )
    single_summaries.sort(key=lambda s: (-s.covered_items, s.total_cents, s.retailer))

    # 3. Exact global split over subsets S with 1 <= |S| <= max_stores
    best_score: tuple[int, int, int, tuple[str, ...]] | None = None
    best_assignment: dict[str, _EvaluatedOffer] = {}
    best_stores: tuple[Retailer, ...] = ()

    for k in range(1, min(req.max_stores, len(ALL_RETAILERS)) + 1):
        for subset in combinations(ALL_RETAILERS, k):
            assignment: dict[str, _EvaluatedOffer] = {}
            total_cents = 0
            for tid in ordered_ids:
                candidates = [evals_by_item[tid][r] for r in subset if r in evals_by_item[tid]]
                if not candidates:
                    continue
                chosen = min(
                    candidates,
                    key=lambda c: (
                        c.evaluated.line_total_cents,
                        0 if c.availability_status == "in_stock" else 1,
                        c.retailer,
                    ),
                )
                assignment[tid] = chosen
                total_cents += chosen.evaluated.line_total_cents

            used_stores = tuple(sorted({c.retailer for c in assignment.values()}))
            covered_cnt = len(assignment)
            score = (-covered_cnt, total_cents, len(used_stores), used_stores)
            if best_score is None or score < best_score:
                best_score = score
                best_assignment = assignment
                best_stores = used_stores

    best_total_cents = sum(c.evaluated.line_total_cents for c in best_assignment.values())

    # 4. Savings vs best single store
    complete_singles = [s for s in single_summaries if s.covered_items == len(best_assignment) and len(best_assignment) > 0]
    if complete_singles:
        best_single_total = min(s.total_cents for s in complete_singles)
        savings_vs_best_single = max(0, best_single_total - best_total_cents)
    elif best_assignment and single_summaries[0].covered_items > 0:
        top_single = single_summaries[0].retailer
        shared_single = sum(
            evals_by_item[tid][top_single].evaluated.line_total_cents
            for tid in best_assignment
            if top_single in evals_by_item[tid]
        )
        shared_split = sum(
            best_assignment[tid].evaluated.line_total_cents
            for tid in best_assignment
            if top_single in evals_by_item[tid]
        )
        savings_vs_best_single = max(0, shared_single - shared_split)
    else:
        savings_vs_best_single = 0

    # 5. Per-item breakdown & missing items with optional substitutes
    breakdown: list[LineBreakdown] = []
    missing_items: list[MissingItem] = []

    for tid in ordered_ids:
        qty = merged_qty[tid]
        if tid in best_assignment:
            chosen = best_assignment[tid]
            meta = items_meta[tid]
            warnings: list[WarningCode] = (
                ["STOCK_UNCONFIRMED_ONLINE"] if chosen.availability_status == "listed_unknown" else []
            )
            hint_obj = chosen.evaluated.next_tier_hint
            hint_model = (
                NextTierHintModel(
                    kind=hint_obj.kind,
                    add_qty=hint_obj.add_qty,
                    target_qty=hint_obj.target_qty,
                    next_total_cents=hint_obj.next_total_cents,
                    promo_type=hint_obj.promo_type,
                    card_program=hint_obj.card_program,
                    potential_savings_cents=hint_obj.potential_savings_cents,
                )
                if hint_obj is not None
                else None
            )
            breakdown.append(
                LineBreakdown(
                    trade_item_id=tid,
                    slug=str(meta["slug"]),
                    canonical_name=str(meta["canonical_name"]),
                    retailer=chosen.retailer,
                    qty=qty,
                    applied_mechanism=chosen.evaluated.applied_mechanism,
                    unit_effective_cents=chosen.evaluated.unit_effective_cents,
                    line_total_cents=chosen.evaluated.line_total_cents,
                    savings_vs_normal_cents=chosen.evaluated.savings_vs_normal_cents,
                    warnings=warnings,
                    next_tier_hint=hint_model,
                )
            )
        else:
            subs: list[SubstituteSuggestion] = []
            meta = items_meta.get(tid)
            cg_id = meta["comparison_group_id"] if meta is not None else None
            if req.suggest_substitutes and cg_id:
                avail_clause = (
                    "o.availability_status <> 'out_of_stock'"
                    if req.include_listed_unknown
                    else "o.availability_status = 'in_stock'"
                )
                sub_rows = con.execute(
                    f"""
                    SELECT i.trade_item_id, i.slug, i.canonical_name, o.retailer,
                           o.selling_price_cents, o.availability_status
                    FROM basket_items i
                    JOIN basket_offers o ON o.trade_item_id = i.trade_item_id
                    WHERE i.comparison_group_id = ?
                      AND i.trade_item_id <> ?
                      AND {avail_clause}
                    ORDER BY o.selling_price_cents ASC, i.trade_item_id ASC, o.retailer ASC
                    LIMIT 25
                    """,
                    (cg_id, tid),
                ).fetchall()
                preferred_set = set(best_stores)
                sorted_subs = sorted(
                    sub_rows,
                    key=lambda r: (
                        0 if r["retailer"] in preferred_set else 1,
                        int(r["selling_price_cents"]),
                        0 if r["availability_status"] == "in_stock" else 1,
                        str(r["trade_item_id"]),
                    ),
                )
                for sr in sorted_subs[:5]:
                    subs.append(
                        SubstituteSuggestion(
                            trade_item_id=str(sr["trade_item_id"]),
                            slug=str(sr["slug"]),
                            canonical_name=str(sr["canonical_name"]),
                            retailer=sr["retailer"],
                            selling_price_cents=int(sr["selling_price_cents"]),
                        )
                    )
            missing_items.append(MissingItem(trade_item_id=tid, qty=qty, substitutes=subs))

    return BasketOptimizeResponse(
        snapshot_id=snapshot_id,
        data_dt=data_dt,
        single_store_ranking=single_summaries,
        best_split=BestSplitSummary(stores=list(best_stores), total_cents=best_total_cents),
        savings_vs_best_single_cents=savings_vs_best_single,
        per_item_breakdown=breakdown,
        missing_items=missing_items,
    )
