"""FastAPI application for Basket Optimizer Service."""

from __future__ import annotations

import re
import time
from typing import Any
import uuid

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST
import structlog

from basket_optimizer_service.config import BasketSettings
from basket_optimizer_service.logging_cfg import configure_logging
from basket_optimizer_service.metrics import BasketMetrics
from basket_optimizer_service.optimizer import compare_basket_query, optimize_basket_query
from basket_optimizer_service.schemas import (
    BasketCompareRequest,
    BasketCompareResponse,
    BasketHealthResponse,
    BasketOptimizeRequest,
    BasketOptimizeResponse,
    ErrorResponse,
)
from basket_optimizer_service.snapshot import BasketSnapshotManager, SnapshotUnavailableError

logger = structlog.get_logger(__name__)

_RE_REQ_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def create_app(
    settings: BasketSettings | None = None,
    *,
    snapshot_manager: BasketSnapshotManager | None = None,
) -> FastAPI:
    cfg = settings or BasketSettings.from_env()
    configure_logging(cfg.log_level)

    snap_mgr = snapshot_manager or BasketSnapshotManager(
        serving_dir=cfg.serving_dir,
        poll_seconds=cfg.snapshot_poll_seconds,
    )

    basket_metrics = BasketMetrics()
    snap_mgr.set_callbacks(
        on_reload_ok=basket_metrics.record_snapshot_ok,
        on_reload_error=basket_metrics.record_snapshot_error,
    )

    app = FastAPI(
        title="Basket Optimizer Service API",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
    )
    app.state.snapshot_manager = snap_mgr
    app.state.metrics = basket_metrics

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
            basket_metrics.req_latency.labels(request.method, route_path).observe(elapsed)
        basket_metrics.req_count.labels(request.method, route_path, str(response.status_code)).inc()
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
        return _error_response(request, exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_exception", error=str(exc))
        return _error_response(request, 500, "internal_error", "Internal server error")

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        try:
            state = snap_mgr.get_state()
            basket_metrics.update_snapshot_age(state)
        except SnapshotUnavailableError:
            pass
        return Response(content=basket_metrics.render(), media_type=CONTENT_TYPE_LATEST)

    @app.get("/api/v1/basket/health", response_model=BasketHealthResponse)
    def get_basket_health(response: Response) -> BasketHealthResponse:
        state = snap_mgr.get_state()
        response.headers["X-Snapshot-Version"] = state.snapshot_id
        response.headers["Cache-Control"] = "no-store"
        return BasketHealthResponse(
            status="ok",
            snapshot_id=state.snapshot_id,
            data_dt=state.data_dt,
            items_count=state.items_count,
        )

    @app.post("/api/v1/basket/optimize", response_model=BasketOptimizeResponse)
    def optimize_basket(req: BasketOptimizeRequest, response: Response) -> BasketOptimizeResponse:
        state, con = snap_mgr.get_connection()
        response.headers["X-Snapshot-Version"] = state.snapshot_id
        response.headers["Cache-Control"] = "no-store"
        basket_metrics.optimize_items_count.observe(len(req.items))
        res = optimize_basket_query(
            con,
            req,
            snapshot_id=state.snapshot_id,
            data_dt=state.data_dt,
        )
        unknown_warnings = sum(
            1
            for line in res.per_item_breakdown
            for w in line.warnings
            if str(w) == "STOCK_UNCONFIRMED_ONLINE"
        )
        if unknown_warnings:
            basket_metrics.listed_unknown_warnings_total.inc(unknown_warnings)
        return res

    @app.post(
        "/api/v1/basket/compare",
        response_model=BasketCompareResponse,
        operation_id="compareBasket",
        responses={422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
    )
    def compare_basket(req: BasketCompareRequest, response: Response) -> BasketCompareResponse:
        state, con = snap_mgr.get_connection()
        response.headers["X-Snapshot-Version"] = state.snapshot_id
        response.headers["Cache-Control"] = "no-store"
        return compare_basket_query(con, req, snapshot_id=state.snapshot_id, data_dt=state.data_dt)

    return app


app = create_app()
