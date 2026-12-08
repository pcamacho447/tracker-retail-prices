"""Prometheus domain and HTTP metrics for catalog-deals-service."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest

if TYPE_CHECKING:
    from catalog_deals_service.snapshot import CatalogSnapshotState

SERVICE_NAME = "catalog-deals-service"


class CatalogMetrics:
    """Isolated Prometheus metrics registry for a catalog-deals-service instance."""

    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        self.req_count = Counter(
            "catalog_http_requests_total",
            "Total HTTP requests handled by catalog-deals-service",
            ["method", "route", "status"],
            registry=self.registry,
        )
        self.req_latency = Histogram(
            "catalog_http_request_duration_seconds",
            "HTTP request latency in seconds",
            ["method", "route"],
            registry=self.registry,
        )
        self.snapshot_info = Gauge(
            "serving_snapshot_info",
            "Currently loaded serving snapshot metadata",
            ["service", "snapshot_id", "data_dt"],
            registry=self.registry,
        )
        self.snapshot_age_seconds = Gauge(
            "serving_snapshot_age_seconds",
            "Age in seconds of the currently loaded serving snapshot",
            ["service"],
            registry=self.registry,
        )
        self.snapshot_reloads_total = Counter(
            "serving_snapshot_reloads_total",
            "Total serving snapshot reload attempts",
            ["service", "status"],
            registry=self.registry,
        )
        self.snapshot_reloads_total.labels(service=SERVICE_NAME, status="ok")
        self.snapshot_reloads_total.labels(service=SERVICE_NAME, status="error")
        self.typesense_healthy = Gauge(
            "catalog_typesense_healthy",
            "Whether Typesense is currently healthy (1=healthy, 0=unhealthy)",
            registry=self.registry,
        )
        self.search_fallback_total = Counter(
            "catalog_search_fallback_total",
            "Total search requests that fell back to SQLite",
            registry=self.registry,
        )
        self.trade_items_total = Gauge(
            "catalog_trade_items_total",
            "Total trade items in the current catalog snapshot",
            registry=self.registry,
        )
        self.audited_deals_total = Gauge(
            "catalog_audited_deals_total",
            "Total audited deals in the current catalog snapshot",
            registry=self.registry,
        )
        self.isolated_n2_total = Gauge(
            "catalog_isolated_n2_total",
            "Total isolated suspect n=2 offers in the current catalog snapshot",
            registry=self.registry,
        )

    def record_snapshot_ok(self, state: CatalogSnapshotState) -> None:
        self.snapshot_info.clear()
        self.snapshot_info.labels(
            service=SERVICE_NAME, snapshot_id=state.snapshot_id, data_dt=state.data_dt
        ).set(1.0)
        self.snapshot_reloads_total.labels(service=SERVICE_NAME, status="ok").inc()
        self.trade_items_total.set(float(state.manifest_trade_items))
        self.audited_deals_total.set(float(state.manifest_audited_deals))
        self.isolated_n2_total.set(float(state.manifest_isolated_n2))
        self.update_snapshot_age(state)

    def record_snapshot_error(self) -> None:
        self.snapshot_reloads_total.labels(service=SERVICE_NAME, status="error").inc()

    def update_snapshot_age(self, state: CatalogSnapshotState) -> None:
        if state.generated_at_epoch is not None:
            self.snapshot_age_seconds.labels(service=SERVICE_NAME).set(
                max(0.0, time.time() - state.generated_at_epoch)
            )

    def render(self) -> bytes:
        return generate_latest(self.registry)
