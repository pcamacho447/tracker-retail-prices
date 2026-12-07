"""Exact line-cost evaluation for non-stackable normal, card, and multi-unit promos."""

from __future__ import annotations

from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Literal

AppliedMechanism = Literal["normal", "card", "promo"]
HintKind = Literal["promo_tier", "card_savings"]


@dataclass(frozen=True)
class OfferPricingInput:
    selling_price_cents: int
    card_price_cents: int | None = None
    card_program: str | None = None
    promo_type: str | None = None
    promo_min_qty: int | None = None
    promo_combo_total_cents: int | None = None


@dataclass(frozen=True)
class NextTierHint:
    kind: HintKind
    add_qty: int
    target_qty: int
    next_total_cents: int
    promo_type: str | None
    card_program: str | None
    potential_savings_cents: int


@dataclass(frozen=True)
class EvaluatedLineCost:
    qty: int
    line_total_cents: int
    unit_effective_cents: int
    applied_mechanism: AppliedMechanism
    cost_normal_cents: int
    cost_card_cents: int | None
    cost_promo_cents: int | None
    savings_vs_normal_cents: int
    next_tier_hint: NextTierHint | None


def evaluate_offer_cost(
    offer: OfferPricingInput,
    qty: int,
    cards_held: AbstractSet[str] = frozenset(),
) -> EvaluatedLineCost:
    """Computes min(cost_normal, cost_card, cost_promo) without stacking."""
    if qty < 1:
        raise ValueError(f"qty must be >= 1, got {qty}")
    if offer.selling_price_cents <= 0:
        raise ValueError(f"selling_price_cents must be > 0, got {offer.selling_price_cents}")

    sp = offer.selling_price_cents
    cost_normal = qty * sp

    has_valid_card = (
        offer.card_price_cents is not None
        and 0 < offer.card_price_cents < sp
        and bool(offer.card_program)
    )
    cost_card: int | None = (
        qty * offer.card_price_cents
        if has_valid_card and offer.card_program in cards_held and offer.card_price_cents is not None
        else None
    )

    k = offer.promo_min_qty
    combo_total = offer.promo_combo_total_cents
    has_valid_promo = (
        k is not None
        and k >= 2
        and combo_total is not None
        and 0 < combo_total < k * sp
    )
    cost_promo: int | None = None
    if has_valid_promo and k is not None and combo_total is not None and qty >= k:
        combos = qty // k
        rem = qty % k
        cost_promo = combos * combo_total + rem * sp

    # Deterministic tie-breaking: normal < promo < card
    best_cost = cost_normal
    mechanism: AppliedMechanism = "normal"

    if cost_promo is not None and cost_promo < best_cost:
        best_cost = cost_promo
        mechanism = "promo"
    if cost_card is not None and cost_card < best_cost:
        best_cost = cost_card
        mechanism = "card"

    unit_effective = round(best_cost / qty)
    savings_vs_normal = cost_normal - best_cost

    hint: NextTierHint | None = None
    if has_valid_promo and k is not None and combo_total is not None:
        rem = qty % k
        if rem > 0:
            add_qty = k - rem
            next_qty = qty + add_qty
            next_promo_cost = (next_qty // k) * combo_total
            # Only suggest adding units if it strictly lowers effective unit price
            if next_promo_cost * qty < best_cost * next_qty:
                hint = NextTierHint(
                    kind="promo_tier",
                    add_qty=add_qty,
                    target_qty=next_qty,
                    next_total_cents=next_promo_cost,
                    promo_type=offer.promo_type,
                    card_program=None,
                    potential_savings_cents=(next_qty * sp) - next_promo_cost,
                )

    if (
        hint is None
        and has_valid_card
        and offer.card_price_cents is not None
        and offer.card_program not in cards_held
    ):
        card_total = qty * offer.card_price_cents
        if card_total < best_cost:
            hint = NextTierHint(
                kind="card_savings",
                add_qty=0,
                target_qty=qty,
                next_total_cents=card_total,
                promo_type=None,
                card_program=offer.card_program,
                potential_savings_cents=best_cost - card_total,
            )

    return EvaluatedLineCost(
        qty=qty,
        line_total_cents=best_cost,
        unit_effective_cents=unit_effective,
        applied_mechanism=mechanism,
        cost_normal_cents=cost_normal,
        cost_card_cents=cost_card,
        cost_promo_cents=cost_promo,
        savings_vs_normal_cents=savings_vs_normal,
        next_tier_hint=hint,
    )
