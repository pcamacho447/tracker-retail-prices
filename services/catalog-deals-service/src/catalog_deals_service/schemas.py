"""Pydantic v2 schemas matching contracts/openapi/catalog-deals.v1.json."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

Retailer = Literal["plazavea", "metro", "wong", "tottus"]
AvailabilityStatus = Literal["in_stock", "listed_unknown", "out_of_stock"]
CardProgram = Literal["Oh!", "Cencosud", "CMR"]
DealTier = Literal["new_low", "return_to_promo"]
DuelWinner = Literal["left", "right", "tie"]


class ErrorResponse(BaseModel):
    error: str
    detail: str
    request_id: str | None = None


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    snapshot_id: str
    data_dt: str
    typesense_ok: bool


class DepartmentFacet(BaseModel):
    slug: str
    label: str
    count: int


class MetaResponse(BaseModel):
    snapshot_id: str
    data_dt: str
    trade_items: int
    comparable_2plus: int
    departments: list[DepartmentFacet]
    card_programs: list[str]


class TradeItemSummary(BaseModel):
    trade_item_id: str
    slug: str
    canonical_name: str
    brand: str | None = None
    department_slug: str
    department_label: str
    image_thumb_url: str | None = None
    fallback_image_urls: list[str]
    n_retailers: int
    min_selling_cents: int
    max_selling_cents: int
    min_effective_cents: int
    spread_pct: float
    has_card_offer: bool
    has_promo_offer: bool
    has_real_drop: bool
    best_drop_pct: float | None = None


class SearchResponse(BaseModel):
    snapshot_id: str
    total: int
    page: int
    page_size: int
    items: list[TradeItemSummary]


class OfferDetail(BaseModel):
    retailer: Retailer
    sku_id: str
    raw_name: str
    product_url: str | None = None
    image_url: str | None = None
    image_thumb_url: str | None = None
    availability_status: AvailabilityStatus
    selling_price_cents: int
    list_price_cents: int | None = None
    card_price_cents: int | None = None
    card_program: str | None = None
    promo_type: str | None = None
    promo_min_qty: int | None = None
    promo_combo_total_cents: int | None = None
    promo_effective_unit_cents: int | None = None
    promo_raw_labels: list[str]
    unit_price_pen: float | None = None
    unit_measure: str | None = None
    median_30d_cents: int | None = None
    prev_min_30d_cents: int | None = None
    n_obs_30d: int | None = None
    delta_vs_median_30d_pct: float | None = None
    is_fake_discount: bool


class ProductDetailResponse(BaseModel):
    snapshot_id: str
    data_dt: str
    trade_item_id: str
    slug: str
    canonical_name: str
    brand: str | None = None
    department_slug: str
    department_label: str
    primary_gtin: str | None = None
    image_url: str | None = None
    image_thumb_url: str | None = None
    fallback_image_urls: list[str]
    comparison_group_id: str | None = None
    offers: list[OfferDetail]


class PriceChangeEvent(BaseModel):
    retailer: Retailer
    valid_from: str
    valid_to: str
    selling_price_cents: int
    list_price_cents: int | None = None
    card_price_cents: int | None = None


class ProductHistoryResponse(BaseModel):
    snapshot_id: str
    trade_item_id: str
    events: list[PriceChangeEvent]


class EquivalentItem(BaseModel):
    rank_in_group: int
    trade_item_id: str
    slug: str | None = None
    retailer: Retailer
    brand: str | None = None
    canonical_name: str
    image_thumb_url: str | None = None
    selling_price_cents: int
    unit_price_pen: float
    gap_vs_cheapest_pct: float
    availability_status: AvailabilityStatus
    card_price_cents: int | None = None
    card_program: CardProgram | None = None
    effective_price_cents: int | None = None


class ProductEquivalentsResponse(BaseModel):
    snapshot_id: str
    trade_item_id: str
    comparison_group_id: str | None = None
    comparison_unit: str | None = None
    group_description: str | None = None
    items: list[EquivalentItem]


class AuditedDealItem(BaseModel):
    trade_item_id: str
    slug: str
    retailer: Retailer
    canonical_name: str
    brand: str | None = None
    department_slug: str
    image_thumb_url: str | None = None
    availability_status: AvailabilityStatus
    es_fmcg_core: bool
    n_retailers: int
    selling_price_cents: int
    list_price_cents: int | None = None
    card_price_cents: int | None = None
    card_program: str | None = None
    median_30d_cents: int
    prev_min_30d_cents: int | None = None
    market_median_30d_cents: int | None = None
    ref_price_cents: int | None = None
    n_obs_30d: int
    drop_vs_median_pct: float
    savings_vs_median_cents: int
    is_cross_retailer_best: bool
    is_new_30d_low: bool
    deal_tier: DealTier


class DealsResponse(BaseModel):
    snapshot_id: str
    total: int
    page: int
    page_size: int
    items: list[AuditedDealItem]


class FakeDiscountHighlight(BaseModel):
    trade_item_id: str
    slug: str
    retailer: Retailer
    canonical_name: str
    brand: str | None
    department_slug: str
    image_thumb_url: str | None
    selling_price_cents: int
    list_price_cents: int
    median_30d_cents: int | None
    advertised_discount_pct: float
    delta_vs_median_30d_pct: float | None
    inflated_gap_cents: int
    availability_status: AvailabilityStatus
    data_dt: str


class DealHighlightsResponse(BaseModel):
    snapshot_id: str
    data_dt: str
    hallazgo: AuditedDealItem | None
    trampa: FakeDiscountHighlight | None


class TrapsResponse(BaseModel):
    snapshot_id: str
    data_dt: str
    total: int
    page: int
    page_size: int
    items: list[FakeDiscountHighlight]


class ChainRankingItem(BaseModel):
    retailer: Retailer
    covered_items: int
    coverage_pct: float
    total_cents: int | None
    index_base_100: float | None


class ChainRankingResponse(BaseModel):
    snapshot_id: str
    data_dt: str
    comparable_items: int
    shared_items: int
    items: list[ChainRankingItem]


class CatalogDuelRow(BaseModel):
    trade_item_id: str
    slug: str
    canonical_name: str
    brand: str | None
    image_thumb_url: str | None
    left_cents: int
    right_cents: int
    winner: DuelWinner
    diff_cents: int


class CatalogDuelResponse(BaseModel):
    snapshot_id: str
    data_dt: str
    left: Retailer
    right: Retailer
    common_count: int
    left_wins_count: int
    right_wins_count: int
    ties_count: int
    left_total_cents: int
    right_total_cents: int
    winner: DuelWinner
    diff_pct: float
    top_left_wins: list[CatalogDuelRow]
    top_right_wins: list[CatalogDuelRow]
    sample_rows: list[CatalogDuelRow]
    savings_pct: float = 0.0
