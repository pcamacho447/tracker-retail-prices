"""Basket optimization and supermarket comparison using pricing-core."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
import sqlite3

from pricing_core.pricing import EvaluatedLineCost, OfferPricingInput, evaluate_offer_cost

from basket_optimizer_service.schemas import (
    BasketCompareItem,
    BasketCompareRequest,
    BasketCompareResponse,
    BasketItemInput,
    BasketOptimizeRequest,
    BasketOptimizeResponse,
    BestSplitSummary,
    CardProgram,
    ComparisonWinner,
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


def _merge_item_quantities(items: list[BasketItemInput]) -> dict[str, int]:
    # Preserve first-seen order and evaluate promotion thresholds on the combined quantity.
    merged_qty: dict[str, int] = {}
    for item in items:
        merged_qty[item.trade_item_id] = merged_qty.get(item.trade_item_id, 0) + item.qty
    return merged_qty


def _load_item_metadata(con: sqlite3.Connection, item_ids: list[str]) -> dict[str, sqlite3.Row]:
    placeholders = ",".join("?" for _ in item_ids)
    item_rows = con.execute(
        f"""
        SELECT trade_item_id, slug, canonical_name, comparison_group_id
        FROM basket_items
        WHERE trade_item_id IN ({placeholders})
        """,
        item_ids,
    ).fetchall()
    return {str(row["trade_item_id"]): row for row in item_rows}


def _load_evaluated_offers(
    con: sqlite3.Connection,
    merged_qty: dict[str, int],
    *,
    cards_held: list[CardProgram],
    include_listed_unknown: bool,
    retailers: tuple[Retailer, ...],
) -> dict[str, dict[Retailer, _EvaluatedOffer]]:
    item_placeholders = ",".join("?" for _ in merged_qty)
    retailer_placeholders = ",".join("?" for _ in retailers)
    offer_rows = con.execute(
        f"""
        SELECT trade_item_id, retailer, availability_status, selling_price_cents,
               card_price_cents, card_program, promo_type, promo_min_qty,
               promo_combo_total_cents
        FROM basket_offers
        WHERE trade_item_id IN ({item_placeholders}) AND retailer IN ({retailer_placeholders})
        """,
        (*merged_qty, *retailers),
    ).fetchall()

    held_programs = frozenset(cards_held)
    evals_by_item: dict[str, dict[Retailer, _EvaluatedOffer]] = {tid: {} for tid in merged_qty}
    for r in offer_rows:
        avail = str(r["availability_status"])
        if avail == "out_of_stock":
            continue
        if not include_listed_unknown and avail == "listed_unknown":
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
            cards_held=held_programs,
        )
        evals_by_item[tid][retailer] = _EvaluatedOffer(
            retailer=retailer,
            availability_status=avail,
            evaluated=ev,
        )
    return evals_by_item


def optimize_basket_query(
    con: sqlite3.Connection,
    req: BasketOptimizeRequest,
    *,
    snapshot_id: str,
    data_dt: str,
) -> BasketOptimizeResponse:
    merged_qty = _merge_item_quantities(req.items)
    ordered_ids = list(merged_qty)
    n_items = len(ordered_ids)
    items_meta = _load_item_metadata(con, ordered_ids)
    evals_by_item = _load_evaluated_offers(
        con,
        merged_qty,
        cards_held=req.cards_held,
        include_listed_unknown=req.include_listed_unknown,
        retailers=ALL_RETAILERS,
    )

    # Single-store ranking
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

    # Exact global split over subsets of up to max_stores.
    best_score: tuple[int, int, int, tuple[str, ...]] | None = None
    best_assignment: dict[str, _EvaluatedOffer] = {}
    best_stores: tuple[Retailer, ...] = ()
    best_total_cents = 0
    best_delivery_cost_cents = 0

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
            extra_stores = max(0, len(used_stores) - 1)
            delivery_cost_cents = extra_stores * req.delivery_cost_per_extra_store_cents
            net_total_cents = total_cents + delivery_cost_cents
            score = (-covered_cnt, net_total_cents, len(used_stores), used_stores)
            if best_score is None or score < best_score:
                best_score = score
                best_assignment = assignment
                best_stores = used_stores
                best_total_cents = total_cents
                best_delivery_cost_cents = delivery_cost_cents

    # Savings vs best single store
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
    net_savings_vs_best_single = savings_vs_best_single - best_delivery_cost_cents

    # Per-item breakdown and missing items with optional substitutes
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
            missing_meta = items_meta.get(tid)
            cg_id = missing_meta["comparison_group_id"] if missing_meta is not None else None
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
        best_split=BestSplitSummary(
            stores=list(best_stores),
            total_cents=best_total_cents,
            delivery_cost_cents=best_delivery_cost_cents,
            net_total_cents=best_total_cents + best_delivery_cost_cents,
        ),
        savings_vs_best_single_cents=savings_vs_best_single,
        net_savings_vs_best_single_cents=net_savings_vs_best_single,
        split_recommended=len(best_stores) > 1 and net_savings_vs_best_single > 0,
        per_item_breakdown=breakdown,
        missing_items=missing_items,
    )


def _comparison_winner(left_cents: int, right_cents: int) -> ComparisonWinner:
    if left_cents < right_cents:
        return "left"
    if right_cents < left_cents:
        return "right"
    return "tie"


def compare_basket_query(
    con: sqlite3.Connection,
    req: BasketCompareRequest,
    *,
    snapshot_id: str,
    data_dt: str,
) -> BasketCompareResponse:
    merged_qty = _merge_item_quantities(req.items)
    items_meta = _load_item_metadata(con, list(merged_qty))
    evals_by_item = _load_evaluated_offers(
        con,
        merged_qty,
        cards_held=req.cards_held,
        include_listed_unknown=req.include_listed_unknown,
        retailers=(req.left, req.right),
    )

    common_items: list[BasketCompareItem] = []
    left_only_items: list[BasketCompareItem] = []
    right_only_items: list[BasketCompareItem] = []
    neither_items: list[BasketCompareItem] = []
    left_total = 0
    right_total = 0

    for tid, qty in merged_qty.items():
        left_offer = evals_by_item[tid].get(req.left)
        right_offer = evals_by_item[tid].get(req.right)
        left = left_offer.evaluated if left_offer is not None else None
        right = right_offer.evaluated if right_offer is not None else None
        left_cents = left.line_total_cents if left is not None else None
        right_cents = right.line_total_cents if right is not None else None
        winner: ComparisonWinner | None = None
        diff_cents: int | None = None
        if left_cents is not None and right_cents is not None:
            left_total += left_cents
            right_total += right_cents
            winner = _comparison_winner(left_cents, right_cents)
            diff_cents = abs(left_cents - right_cents)
            partition = common_items
        elif left_cents is not None:
            partition = left_only_items
        elif right_cents is not None:
            partition = right_only_items
        else:
            partition = neither_items

        meta = items_meta.get(tid)
        partition.append(
            BasketCompareItem(
                trade_item_id=tid,
                qty=qty,
                slug=str(meta["slug"]) if meta is not None else None,
                canonical_name=str(meta["canonical_name"]) if meta is not None else None,
                left_cents=left_cents,
                right_cents=right_cents,
                left_mechanism=left.applied_mechanism if left is not None else None,
                right_mechanism=right.applied_mechanism if right is not None else None,
                winner=winner,
                diff_cents=diff_cents,
            )
        )

    savings_cents = abs(left_total - right_total)
    higher_total = max(left_total, right_total)
    return BasketCompareResponse(
        snapshot_id=snapshot_id,
        data_dt=data_dt,
        left=req.left,
        right=req.right,
        common_items=common_items,
        left_only_items=left_only_items,
        right_only_items=right_only_items,
        neither_items=neither_items,
        left_common_total_cents=left_total,
        right_common_total_cents=right_total,
        winner=_comparison_winner(left_total, right_total),
        savings_cents=savings_cents,
        savings_pct=100 * savings_cents / higher_total if higher_total else 0.0,
    )
