"""FastAPI application for Catalog & Deals Service."""

from __future__ import annotations

from datetime import date, timedelta
import json
import re
import sqlite3
import time
from typing import Annotated, Any, Literal, get_args
import uuid

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST
import structlog

from catalog_deals_service.comparisons import read_catalog_duel, read_chain_ranking
from catalog_deals_service.config import CatalogSettings
from catalog_deals_service.deals import AUDITED_DEAL_SELECT, audited_deal_scope, count_traps, read_traps, trap_scope
from catalog_deals_service.etag import compute_etag, etag_matches
from catalog_deals_service.logging_cfg import configure_logging
from catalog_deals_service.metrics import CatalogMetrics
from catalog_deals_service.schemas import (
    AuditedDealItem,
    CardProgram,
    CatalogDuelResponse,
    ChainRankingResponse,
    DealHighlightsResponse,
    DealsResponse,
    DealTier,
    EquivalentItem,
    ErrorResponse,
    HealthResponse,
    MetaResponse,
    OfferDetail,
    PriceChangeEvent,
    ProductDetailResponse,
    ProductEquivalentsResponse,
    ProductHistoryResponse,
    Retailer,
    SearchResponse,
    TradeItemSummary,
    TrapsResponse,
)
from catalog_deals_service.snapshot import CatalogSnapshotManager, SnapshotUnavailableError, norm_es
from catalog_deals_service.typesense import TypesenseClient, TypesenseUnavailableError

logger = structlog.get_logger(__name__)

RETAILER_MASK: dict[str, int] = {
    "plazavea": 1,
    "metro": 2,
    "wong": 4,
    "tottus": 8,
}

_AVAIL_ORDER = "CASE availability_status WHEN 'in_stock' THEN 0 WHEN 'listed_unknown' THEN 1 ELSE 2 END"
_AVAILABILITY_RANK = {"in_stock": 0, "listed_unknown": 1, "out_of_stock": 2}
_CARDS_HELD_QUERY = Query(default=[])
_SUPPORTED_CARDS = frozenset(get_args(CardProgram))
_RE_REQ_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _row_to_summary(row: sqlite3.Row) -> TradeItemSummary:
    return TradeItemSummary(
        trade_item_id=str(row["trade_item_id"]),
        slug=str(row["slug"]),
        canonical_name=str(row["canonical_name"]),
        brand=row["brand"],
        department_slug=str(row["department_slug"]),
        department_label=str(row["department_label"]),
        image_thumb_url=row["image_thumb_url"],
        fallback_image_urls=json.loads(row["fallback_image_urls_json"] or "[]"),
        n_retailers=int(row["n_retailers"]),
        min_selling_cents=int(row["min_selling_cents"]),
        max_selling_cents=int(row["max_selling_cents"]),
        min_effective_cents=int(row["min_effective_cents"]),
        spread_pct=float(row["spread_pct"]),
        has_card_offer=bool(row["has_card_offer"]),
        has_promo_offer=bool(row["has_promo_offer"]),
        has_real_drop=bool(row["has_real_drop"]),
        best_drop_pct=float(row["best_drop_pct"]) if row["best_drop_pct"] is not None else None,
    )


def _sqlite_search(
    con: sqlite3.Connection,
    *,
    q: str,
    department: str | None,
    retailer: str | None,
    brand: str | None,
    only_comparable: bool,
    has_card: bool,
    has_promo: bool,
    has_real_drop: bool,
    sort: str,
    page: int,
    page_size: int,
    card_program: CardProgram | None = None,
    is_fake_discount: bool | None = None,
) -> tuple[int, list[TradeItemSummary]]:
    where: list[str] = ["1=1"]
    params: list[Any] = []

    tokens = [t for t in norm_es(q).split(" ") if t]
    for tok in tokens:
        where.append(
            "(norm_es(canonical_name) LIKE ? OR norm_es(coalesce(brand, '')) LIKE ? OR coalesce(primary_gtin, '') = ?)"
        )
        like_tok = f"%{tok}%"
        params.extend([like_tok, like_tok, tok])

    if department:
        where.append("department_slug = ?")
        params.append(department)
    if retailer:
        mask = RETAILER_MASK[retailer]
        where.append("(retailers_mask & ?) <> 0")
        params.append(mask)
    if brand:
        where.append("norm_es(coalesce(brand, '')) = ?")
        params.append(norm_es(brand))
    if only_comparable:
        where.append("n_retailers >= 2")
    if has_card:
        where.append("has_card_offer = 1")
    if has_promo:
        where.append("has_promo_offer = 1")
    if has_real_drop:
        where.append("has_real_drop = 1")
    if card_program is not None:
        where.append(
            "EXISTS (SELECT 1 FROM offers o WHERE o.trade_item_id = trade_items.trade_item_id"
            " AND o.card_program = ? AND o.card_price_cents IS NOT NULL)"
        )
        params.append(card_program)
    if is_fake_discount is not None:
        predicate = (
            "EXISTS (SELECT 1 FROM offers o WHERE o.trade_item_id = trade_items.trade_item_id"
            " AND o.is_fake_discount = 1)"
        )
        where.append(predicate if is_fake_discount else f"NOT {predicate}")

    where_sql = " AND ".join(where)
    total = int(con.execute(f"SELECT COUNT(*) FROM trade_items WHERE {where_sql}", params).fetchone()[0])
    offset = (page - 1) * page_size
    if offset >= total:
        return total, []

    if sort == "price_asc":
        order_sql = "min_effective_cents ASC, n_retailers DESC, trade_item_id ASC"
    elif sort == "spread_desc":
        order_sql = "spread_pct DESC, n_retailers DESC, trade_item_id ASC"
    elif sort == "drop_desc":
        order_sql = "has_real_drop DESC, best_drop_pct ASC, n_retailers DESC, trade_item_id ASC"
    else:
        order_sql = "n_retailers DESC, spread_pct DESC, trade_item_id ASC"

    rows = con.execute(
        f"""
        SELECT trade_item_id, slug, canonical_name, brand, department_slug, department_label,
               image_thumb_url, fallback_image_urls_json, n_retailers, min_selling_cents,
               max_selling_cents, min_effective_cents, spread_pct, has_card_offer,
               has_promo_offer, has_real_drop, best_drop_pct
        FROM trade_items
        WHERE {where_sql}
        ORDER BY {order_sql}
        LIMIT ? OFFSET ?
        """,
        [*params, page_size, offset],
    ).fetchall()
    return total, [_row_to_summary(r) for r in rows]


def _etag_json_response(
    request: Request,
    payload_model: Any,
    snapshot_id: str,
) -> Response:
    body = payload_model.model_dump_json().encode("utf-8")
    etag = compute_etag(snapshot_id, body)
    headers = {
        "X-Snapshot-Version": snapshot_id,
        "ETag": etag,
        "Cache-Control": "public, max-age=60, must-revalidate",
    }
    if etag_matches(request.headers.get("if-none-match"), etag):
        return Response(status_code=304, headers=headers)
    return Response(content=body, media_type="application/json", headers=headers)


def create_app(
    settings: CatalogSettings | None = None,
    *,
    snapshot_manager: CatalogSnapshotManager | None = None,
    typesense_client: TypesenseClient | None = None,
) -> FastAPI:
    cfg = settings or CatalogSettings.from_env()
    configure_logging(cfg.log_level)

    snap_mgr = snapshot_manager or CatalogSnapshotManager(
        serving_dir=cfg.serving_dir,
        poll_seconds=cfg.snapshot_poll_seconds,
    )
    ts_client = typesense_client or TypesenseClient(
        base_url=cfg.typesense_url,
        api_key=cfg.typesense_api_key,
        alias_name=cfg.typesense_alias,
        timeout_sec=cfg.typesense_timeout_sec,
    )

    catalog_metrics = CatalogMetrics()
    snap_mgr.set_callbacks(
        on_reload_ok=catalog_metrics.record_snapshot_ok,
        on_reload_error=catalog_metrics.record_snapshot_error,
    )

    app = FastAPI(
        title="Catalog & Deals Service API",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
    )
    app.state.snapshot_manager = snap_mgr
    app.state.typesense_client = ts_client
    app.state.metrics = catalog_metrics

    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next: Any) -> Response:
        raw_req_id = request.headers.get("x-request-id", "")
        req_id = raw_req_id if _RE_REQ_ID.match(raw_req_id) else uuid.uuid4().hex
        request.state.request_id = req_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=req_id)
        start = time.perf_counter()
        try:
            response: Response = await call_next(request)
        finally:
            elapsed = time.perf_counter() - start
            route_obj = request.scope.get("route")
            route_path = getattr(route_obj, "path", request.url.path)
            catalog_metrics.req_latency.labels(request.method, route_path).observe(elapsed)
        catalog_metrics.req_count.labels(request.method, route_path, str(response.status_code)).inc()
        response.headers["X-Request-ID"] = req_id
        logger.info(
            "http_request",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=round(elapsed * 1000, 2),
        )
        return response

    def _error_response(
        request: Request,
        status_code: int,
        error: str,
        detail: str,
    ) -> JSONResponse:
        req_id = getattr(request.state, "request_id", None)
        body = ErrorResponse(error=error, detail=detail, request_id=req_id).model_dump()
        headers: dict[str, str] = {}
        if req_id:
            headers["X-Request-ID"] = req_id
        return JSONResponse(status_code=status_code, content=body, headers=headers)

    @app.exception_handler(SnapshotUnavailableError)
    async def handle_snapshot_unavailable(request: Request, exc: SnapshotUnavailableError) -> JSONResponse:
        return _error_response(request, 503, "snapshot_unavailable", str(exc))

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return _error_response(request, 422, "validation_error", str(exc.errors()))

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        err_code = "not_found" if exc.status_code == 404 else "http_error"
        return _error_response(request, exc.status_code, err_code, str(exc.detail))

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_exception", error=str(exc))
        return _error_response(request, 500, "internal_error", "Internal server error")

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        try:
            state = snap_mgr.get_state()
            catalog_metrics.update_snapshot_age(state)
        except SnapshotUnavailableError:
            pass
        catalog_metrics.typesense_healthy.set(1.0 if ts_client.is_healthy() else 0.0)
        return Response(content=catalog_metrics.render(), media_type=CONTENT_TYPE_LATEST)

    @app.get("/api/v1/health", response_model=HealthResponse)
    def get_health(response: Response) -> HealthResponse:
        state = snap_mgr.get_state()
        ts_ok = ts_client.is_healthy()
        catalog_metrics.typesense_healthy.set(1.0 if ts_ok else 0.0)
        response.headers["X-Snapshot-Version"] = state.snapshot_id
        response.headers["Cache-Control"] = "no-store"
        return HealthResponse(
            status="ok" if ts_ok else "degraded",
            snapshot_id=state.snapshot_id,
            data_dt=state.data_dt,
            typesense_ok=ts_ok,
        )

    @app.get("/api/v1/meta", response_model=MetaResponse)
    def get_meta(request: Request) -> Response:
        state = snap_mgr.get_state()
        payload = MetaResponse(
            snapshot_id=state.snapshot_id,
            data_dt=state.data_dt,
            trade_items=state.meta_trade_items,
            comparable_2plus=state.meta_comparable_2plus,
            departments=list(state.meta_departments),
            card_programs=list(state.meta_card_programs),
        )
        return _etag_json_response(request, payload, state.snapshot_id)

    @app.get("/api/v1/search", response_model=SearchResponse)
    def search_catalog(
        request: Request,
        q: str = "",
        department: str | None = None,
        retailer: Retailer | None = None,
        brand: str | None = None,
        only_comparable: bool = False,
        has_card: bool = False,
        has_promo: bool = False,
        has_real_drop: bool = False,
        card_program: CardProgram | None = None,
        is_fake_discount: bool | None = None,
        sort: Literal["relevance", "price_asc", "spread_desc", "drop_desc"] = "relevance",
        page: Annotated[int, Query(ge=1)] = 1,
        page_size: Annotated[int, Query(ge=1, le=60)] = 24,
    ) -> Response:
        state, cat_con, _ = snap_mgr.get_connections()
        items: list[TradeItemSummary]
        total: int

        try:
            found, ordered_ids = ts_client.search(
                q=q,
                department=department,
                retailer=retailer,
                brand=brand,
                only_comparable=only_comparable,
                has_card=has_card,
                has_promo=has_promo,
                has_real_drop=has_real_drop,
                card_program=card_program,
                is_fake_discount=is_fake_discount,
                collection_name=state.typesense_collection_name,
                sort=sort,
                page=page,
                page_size=page_size,
            )
            total = found
            if ordered_ids:
                placeholders = ",".join("?" for _ in ordered_ids)
                rows = cat_con.execute(
                    f"""
                    SELECT trade_item_id, slug, canonical_name, brand, department_slug, department_label,
                           image_thumb_url, fallback_image_urls_json, n_retailers, min_selling_cents,
                           max_selling_cents, min_effective_cents, spread_pct, has_card_offer,
                           has_promo_offer, has_real_drop, best_drop_pct
                    FROM trade_items
                    WHERE trade_item_id IN ({placeholders})
                    """,
                    ordered_ids,
                ).fetchall()
                by_id = {str(r["trade_item_id"]): _row_to_summary(r) for r in rows}
                items = [by_id[tid] for tid in ordered_ids if tid in by_id]
            else:
                items = []
        except TypesenseUnavailableError as exc:
            catalog_metrics.search_fallback_total.inc()
            catalog_metrics.typesense_healthy.set(0.0)
            logger.warning("typesense_fallback_sqlite", reason=str(exc))
            total, items = _sqlite_search(
                cat_con,
                q=q,
                department=department,
                retailer=retailer,
                brand=brand,
                only_comparable=only_comparable,
                has_card=has_card,
                has_promo=has_promo,
                has_real_drop=has_real_drop,
                card_program=card_program,
                is_fake_discount=is_fake_discount,
                sort=sort,
                page=page,
                page_size=page_size,
            )

        payload = SearchResponse(
            snapshot_id=state.snapshot_id,
            total=total,
            page=page,
            page_size=page_size,
            items=items,
        )
        return _etag_json_response(request, payload, state.snapshot_id)

    def _resolve_trade_item(cat_con: sqlite3.Connection, key: str) -> sqlite3.Row:
        row = cat_con.execute(
            "SELECT * FROM trade_items WHERE trade_item_id = ? OR slug = ? LIMIT 1",
            (key, key),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail=f"Trade item '{key}' not found")
        return row

    @app.get("/api/v1/products/{trade_item_id}", response_model=ProductDetailResponse)
    def get_product_detail(request: Request, trade_item_id: str) -> Response:
        state, cat_con, _ = snap_mgr.get_connections()
        ti = _resolve_trade_item(cat_con, trade_item_id)
        resolved_id = str(ti["trade_item_id"])

        offer_rows = cat_con.execute(
            f"""
            SELECT retailer, sku_id, raw_name, product_url, image_url, image_thumb_url,
                   availability_status, selling_price_cents, list_price_cents, card_price_cents,
                   card_program, promo_type, promo_min_qty, promo_combo_total_cents,
                   promo_effective_unit_cents, promo_raw_labels_json, unit_price_pen,
                   unit_measure, median_30d_cents, prev_min_30d_cents, n_obs_30d,
                   delta_vs_median_30d_pct, is_fake_discount
            FROM offers
            WHERE trade_item_id = ?
            ORDER BY {_AVAIL_ORDER}, selling_price_cents ASC, retailer ASC
            """,
            (resolved_id,),
        ).fetchall()

        offers = [
            OfferDetail(
                retailer=r["retailer"],
                sku_id=str(r["sku_id"]),
                raw_name=str(r["raw_name"]),
                product_url=r["product_url"],
                image_url=r["image_url"],
                image_thumb_url=r["image_thumb_url"],
                availability_status=r["availability_status"],
                selling_price_cents=int(r["selling_price_cents"]),
                list_price_cents=int(r["list_price_cents"]) if r["list_price_cents"] is not None else None,
                card_price_cents=int(r["card_price_cents"]) if r["card_price_cents"] is not None else None,
                card_program=r["card_program"],
                promo_type=r["promo_type"],
                promo_min_qty=int(r["promo_min_qty"]) if r["promo_min_qty"] is not None else None,
                promo_combo_total_cents=(
                    int(r["promo_combo_total_cents"]) if r["promo_combo_total_cents"] is not None else None
                ),
                promo_effective_unit_cents=(
                    int(r["promo_effective_unit_cents"]) if r["promo_effective_unit_cents"] is not None else None
                ),
                promo_raw_labels=json.loads(r["promo_raw_labels_json"] or "[]"),
                unit_price_pen=float(r["unit_price_pen"]) if r["unit_price_pen"] is not None else None,
                unit_measure=r["unit_measure"],
                median_30d_cents=int(r["median_30d_cents"]) if r["median_30d_cents"] is not None else None,
                prev_min_30d_cents=(
                    int(r["prev_min_30d_cents"]) if r["prev_min_30d_cents"] is not None else None
                ),
                n_obs_30d=int(r["n_obs_30d"]) if r["n_obs_30d"] is not None else None,
                delta_vs_median_30d_pct=(
                    float(r["delta_vs_median_30d_pct"]) if r["delta_vs_median_30d_pct"] is not None else None
                ),
                is_fake_discount=bool(r["is_fake_discount"]),
            )
            for r in offer_rows
        ]

        payload = ProductDetailResponse(
            snapshot_id=state.snapshot_id,
            data_dt=state.data_dt,
            trade_item_id=resolved_id,
            slug=str(ti["slug"]),
            canonical_name=str(ti["canonical_name"]),
            brand=ti["brand"],
            department_slug=str(ti["department_slug"]),
            department_label=str(ti["department_label"]),
            primary_gtin=ti["primary_gtin"],
            image_url=ti["image_url"],
            image_thumb_url=ti["image_thumb_url"],
            fallback_image_urls=json.loads(ti["fallback_image_urls_json"] or "[]"),
            comparison_group_id=ti["comparison_group_id"],
            offers=offers,
        )
        return _etag_json_response(request, payload, state.snapshot_id)

    @app.get("/api/v1/products/{trade_item_id}/history", response_model=ProductHistoryResponse)
    def get_product_history(
        request: Request,
        trade_item_id: str,
        days: Literal["30", "90", "all"] = "90",
    ) -> Response:
        state, cat_con, hist_con = snap_mgr.get_connections()
        ti = _resolve_trade_item(cat_con, trade_item_id)
        resolved_id = str(ti["trade_item_id"])

        if days == "all":
            rows = hist_con.execute(
                """
                SELECT retailer, valid_from, valid_to, selling_price_cents, list_price_cents, card_price_cents
                FROM price_change_events
                WHERE trade_item_id = ?
                ORDER BY retailer ASC, valid_from ASC
                """,
                (resolved_id,),
            ).fetchall()
        else:
            cutoff = (date.fromisoformat(state.data_dt) - timedelta(days=int(days))).isoformat()
            rows = hist_con.execute(
                """
                SELECT retailer, valid_from, valid_to, selling_price_cents, list_price_cents, card_price_cents
                FROM price_change_events
                WHERE trade_item_id = ? AND valid_to >= ?
                ORDER BY retailer ASC, valid_from ASC
                """,
                (resolved_id, cutoff),
            ).fetchall()

        events = [
            PriceChangeEvent(
                retailer=r["retailer"],
                valid_from=str(r["valid_from"]),
                valid_to=str(r["valid_to"]),
                selling_price_cents=int(r["selling_price_cents"]),
                list_price_cents=int(r["list_price_cents"]) if r["list_price_cents"] is not None else None,
                card_price_cents=int(r["card_price_cents"]) if r["card_price_cents"] is not None else None,
            )
            for r in rows
        ]
        payload = ProductHistoryResponse(
            snapshot_id=state.snapshot_id,
            trade_item_id=resolved_id,
            events=events,
        )
        return _etag_json_response(request, payload, state.snapshot_id)

    @app.get("/api/v1/products/{trade_item_id}/equivalents", response_model=ProductEquivalentsResponse)
    def get_product_equivalents(
        request: Request,
        trade_item_id: str,
        exclude_self: bool = False,
        cards_held: list[CardProgram] = _CARDS_HELD_QUERY,
    ) -> Response:
        state, cat_con, _ = snap_mgr.get_connections()
        ti = _resolve_trade_item(cat_con, trade_item_id)
        resolved_id = str(ti["trade_item_id"])
        cg_id = ti["comparison_group_id"]

        if not cg_id:
            payload = ProductEquivalentsResponse(
                snapshot_id=state.snapshot_id,
                trade_item_id=resolved_id,
                items=[],
            )
            return _etag_json_response(request, payload, state.snapshot_id)

        cg_row = cat_con.execute(
            "SELECT comparison_unit, group_description FROM comparison_groups WHERE comparison_group_id = ?",
            (cg_id,),
        ).fetchone()
        item_rows = cat_con.execute(
            """
            SELECT cgi.trade_item_id, ti.slug, cgi.retailer, cgi.brand,
                   COALESCE(NULLIF(cgi.canonical_name, 'None'), ti.canonical_name) AS canonical_name,
                   cgi.image_thumb_url, cgi.selling_price_cents, cgi.unit_price_pen, cgi.availability_status,
                   o.card_price_cents, o.card_program
            FROM comparison_group_items cgi
            JOIN trade_items ti ON ti.trade_item_id = cgi.trade_item_id
            LEFT JOIN offers o ON o.trade_item_id = cgi.trade_item_id AND o.retailer = cgi.retailer
                              AND o.selling_price_cents = cgi.selling_price_cents
            WHERE cgi.comparison_group_id = ? AND cgi.unit_price_pen > 0
            ORDER BY cgi.rank_in_group
            """,
            (cg_id,),
        ).fetchall()

        # Older snapshots can contain several SKUs per retailer and rank unavailable offers first.
        def stock_rank(row: sqlite3.Row) -> int:
            return _AVAILABILITY_RANK[row["availability_status"]]

        unique: dict[tuple[str, str], sqlite3.Row] = {}
        for row in sorted(item_rows, key=lambda r: (stock_rank(r), r["selling_price_cents"])):
            unique.setdefault((row["trade_item_id"], row["retailer"]), row)

        held = set(cards_held)
        priced: list[tuple[sqlite3.Row, int, float]] = []
        for row in unique.values():
            selling_price = row["selling_price_cents"]
            card_price = row["card_price_cents"]
            effective_price = selling_price
            effective_unit_price = row["unit_price_pen"]
            if row["card_program"] in held and card_price is not None and 0 < card_price < selling_price:
                effective_price = card_price
                effective_unit_price = row["unit_price_pen"] * card_price / selling_price
            priced.append((row, effective_price, effective_unit_price))

        ranked = sorted(
            priced,
            key=lambda entry: (
                entry[0]["availability_status"] == "out_of_stock",
                entry[2],
                entry[0]["trade_item_id"],
                entry[0]["retailer"],
            ),
        )
        items: list[EquivalentItem] = []
        if ranked and ranked[0][0]["availability_status"] != "out_of_stock":
            min_unit_price = ranked[0][2]
            items = [
                EquivalentItem.model_validate(
                    {
                        **dict(row),
                        "card_program": row["card_program"] if row["card_program"] in _SUPPORTED_CARDS else None,
                        "effective_price_cents": effective_price,
                        "rank_in_group": rank,
                        "gap_vs_cheapest_pct": round((unit_price - min_unit_price) / min_unit_price * 100.0, 2),
                    }
                )
                for rank, (row, effective_price, unit_price) in enumerate(ranked, start=1)
                if not exclude_self or row["trade_item_id"] != resolved_id
            ]
        payload = ProductEquivalentsResponse(
            snapshot_id=state.snapshot_id,
            trade_item_id=resolved_id,
            comparison_group_id=str(cg_id),
            comparison_unit=str(cg_row["comparison_unit"]) if cg_row else None,
            group_description=str(cg_row["group_description"]) if cg_row else None,
            items=items,
        )
        return _etag_json_response(request, payload, state.snapshot_id)

    @app.get("/api/v1/deals/highlights", response_model=DealHighlightsResponse)
    def get_deal_highlights(
        request: Request,
        department: str | None = None,
        retailer: Retailer | None = None,
        only_fmcg: bool = True,
    ) -> Response:
        state, cat_con, _ = snap_mgr.get_connections()
        deal_where, deal_params = audited_deal_scope(department, retailer, only_fmcg)
        deal = cat_con.execute(
            f"""
            {AUDITED_DEAL_SELECT}
            WHERE {" AND ".join(deal_where)}
            ORDER BY (d.deal_tier = 'new_low') DESC, d.drop_vs_median_pct ASC,
                     d.savings_vs_median_cents DESC, d.trade_item_id, d.retailer
            LIMIT 1
            """,
            deal_params,
        ).fetchone()
        trap_where, trap_params = trap_scope(department, retailer, only_fmcg)
        traps = read_traps(cat_con, trap_where, trap_params, state.data_dt, limit=1)
        payload = DealHighlightsResponse(
            snapshot_id=state.snapshot_id,
            data_dt=state.data_dt,
            hallazgo=AuditedDealItem.model_validate(dict(deal)) if deal is not None else None,
            trampa=traps[0] if traps else None,
        )
        return _etag_json_response(request, payload, state.snapshot_id)

    @app.get("/api/v1/deals/traps", response_model=TrapsResponse)
    def list_traps(
        request: Request,
        department: str | None = None,
        retailer: Retailer | None = None,
        only_fmcg: bool = True,
        page: Annotated[int, Query(ge=1)] = 1,
        page_size: Annotated[int, Query(ge=1, le=60)] = 24,
    ) -> Response:
        state, cat_con, _ = snap_mgr.get_connections()
        where_sql, params = trap_scope(department, retailer, only_fmcg)
        total = count_traps(cat_con, where_sql, params)
        offset = (page - 1) * page_size
        items = read_traps(cat_con, where_sql, params, state.data_dt, limit=page_size, offset=offset) if offset < total else []
        payload = TrapsResponse(
            snapshot_id=state.snapshot_id,
            data_dt=state.data_dt,
            total=total,
            page=page,
            page_size=page_size,
            items=items,
        )
        return _etag_json_response(request, payload, state.snapshot_id)

    @app.get("/api/v1/deals", response_model=DealsResponse)
    def list_audited_deals(
        request: Request,
        department: str | None = None,
        retailer: Retailer | None = None,
        min_drop_pct: Annotated[float, Query(ge=5, le=90)] = 5.0,
        only_fmcg: bool = True,
        only_best_retailer: bool = False,
        deal_tier: DealTier | None = None,
        card_program: CardProgram | None = None,
        sort: Literal["drop_desc", "savings_desc"] = "drop_desc",
        page: Annotated[int, Query(ge=1)] = 1,
        page_size: Annotated[int, Query(ge=1, le=60)] = 24,
    ) -> Response:
        state, cat_con, _ = snap_mgr.get_connections()
        where, scope_params = audited_deal_scope(department, retailer, only_fmcg)
        where.append("d.drop_vs_median_pct <= ?")
        params: list[str | float] = [*scope_params, -min_drop_pct]

        if only_best_retailer:
            where.append("d.is_cross_retailer_best = 1")
        if deal_tier is not None:
            where.append("d.deal_tier = ?")
            params.append(deal_tier)
        if card_program is not None:
            where.append("d.card_program = ?")
            params.append(card_program)

        where_sql = " AND ".join(where)
        total = int(
            cat_con.execute(
                f"SELECT COUNT(*) FROM audited_deals d WHERE {where_sql}",
                params,
            ).fetchone()[0]
        )

        if sort == "savings_desc":
            order_sql = "d.is_new_30d_low DESC, d.savings_vs_median_cents DESC, d.drop_vs_median_pct ASC, d.trade_item_id ASC"
        else:
            order_sql = "d.is_new_30d_low DESC, d.drop_vs_median_pct ASC, d.savings_vs_median_cents DESC, d.trade_item_id ASC"

        offset = (page - 1) * page_size
        rows = (
            cat_con.execute(
                f"""
                {AUDITED_DEAL_SELECT}
                WHERE {where_sql}
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?
                """,
                [*params, page_size, offset],
            ).fetchall()
            if offset < total
            else []
        )

        payload = DealsResponse(
            snapshot_id=state.snapshot_id,
            total=total,
            page=page,
            page_size=page_size,
            items=[AuditedDealItem.model_validate(dict(row)) for row in rows],
        )
        return _etag_json_response(request, payload, state.snapshot_id)

    @app.get("/api/v1/ranking/chains", response_model=ChainRankingResponse)
    def get_chain_ranking(
        request: Request,
        department: str | None = None,
        cards_held: list[CardProgram] = _CARDS_HELD_QUERY,
        include_listed_unknown: bool = True,
        only_fmcg: bool = True,
    ) -> Response:
        state, cat_con, _ = snap_mgr.get_connections()
        payload = read_chain_ranking(cat_con, state, department, cards_held, only_fmcg, include_listed_unknown)
        return _etag_json_response(request, payload, state.snapshot_id)

    @app.get("/api/v1/compare/{left}/{right}", response_model=CatalogDuelResponse)
    def compare_catalog(
        request: Request,
        left: Retailer,
        right: Retailer,
        department: str | None = None,
        cards_held: list[CardProgram] = _CARDS_HELD_QUERY,
        only_fmcg: bool = True,
        include_listed_unknown: bool = True,
        top_n: Annotated[int, Query(ge=1, le=50)] = 10,
    ) -> Response:
        if left == right:
            raise HTTPException(status_code=422, detail="Choose two different retailers")
        state, cat_con, _ = snap_mgr.get_connections()
        payload = read_catalog_duel(
            cat_con, state, left, right, department, cards_held, only_fmcg, include_listed_unknown, top_n
        )
        return _etag_json_response(request, payload, state.snapshot_id)

    return app


app = create_app()
