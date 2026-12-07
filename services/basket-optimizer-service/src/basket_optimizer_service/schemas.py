"""Pydantic v2 schemas matching contracts/openapi/basket-optimizer.v1.json."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

Retailer = Literal["plazavea", "metro", "wong", "tottus"]
CardProgram = Literal["Oh!", "Cencosud", "CMR"]
AppliedMechanism = Literal["normal", "card", "promo"]
WarningCode = Literal["STOCK_UNCONFIRMED_ONLINE"]


class ErrorResponse(BaseModel):
    error: str
    detail: str
    request_id: str | None = None


class BasketHealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    snapshot_id: str
    data_dt: str
    items_count: int


class BasketItemInput(BaseModel):
    trade_item_id: str
    qty: Annotated[int, Field(ge=1, le=99)]


class BasketOptimizeRequest(BaseModel):
    items: Annotated[list[BasketItemInput], Field(min_length=1, max_length=60)]
    cards_held: list[CardProgram] = Field(default_factory=list)
    include_listed_unknown: bool = True
    max_stores: Annotated[int, Field(ge=1, le=4)] = 2
    suggest_substitutes: bool = True


class NextTierHintModel(BaseModel):
    kind: Literal["promo_tier", "card_savings"]
    add_qty: int
    target_qty: int
    next_total_cents: int
    promo_type: str | None = None
    card_program: str | None = None
    potential_savings_cents: int


class LineBreakdown(BaseModel):
    trade_item_id: str
    slug: str
    canonical_name: str
    retailer: Retailer
    qty: int
    applied_mechanism: AppliedMechanism
    unit_effective_cents: int
    line_total_cents: int
    savings_vs_normal_cents: int
    warnings: list[WarningCode]
    next_tier_hint: NextTierHintModel | None = None


class SingleStoreSummary(BaseModel):
    retailer: Retailer
    covered_items: int
    missing_items_count: int
    total_cents: int
    complete: bool


class BestSplitSummary(BaseModel):
    stores: list[Retailer]
    total_cents: int


class SubstituteSuggestion(BaseModel):
    trade_item_id: str
    slug: str
    canonical_name: str
    retailer: Retailer
    selling_price_cents: int


class MissingItem(BaseModel):
    trade_item_id: str
    qty: int
    substitutes: list[SubstituteSuggestion]


class BasketOptimizeResponse(BaseModel):
    snapshot_id: str
    data_dt: str
    single_store_ranking: list[SingleStoreSummary]
    best_split: BestSplitSummary
    savings_vs_best_single_cents: int
    per_item_breakdown: list[LineBreakdown]
    missing_items: list[MissingItem]
