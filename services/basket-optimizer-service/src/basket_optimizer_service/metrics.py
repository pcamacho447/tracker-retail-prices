"""Prometheus domain and HTTP metrics for basket-optimizer-service."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest

if TYPE_CHECKING:
    from basket_optimizer_service.snapshot import BasketSnapshotState


class BasketMetrics:
    """Isolated Prometheus metrics registry for a basket-optimizer-service instance."""

    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        self.req_count = Counter(
            "basket_http_requests_total",
            "Total HTTP requests handled by basket-optimizer-service",
            ["method", "route", "status"],
            registry=self.registry,
        )
        self.req_latency = Histogram(
            "basket_http_request_duration_seconds",
            "HTTP request latency in seconds",
            ["method", "route"],
            registry=self.registry,
        )
        self.snapshot_info = Gauge(
            "basket_snapshot_info",
            "Currently loaded basket snapshot metadata",
            ["snapshot_id", "data_dt"],
            registry=self.registry,
        )
        self.snapshot_age_seconds = Gauge(
            "basket_snapshot_age_seconds",
            "Age in seconds of the currently loaded basket snapshot",
            registry=self.registry,
        )
        self.snapshot_reloads_total = Counter(
            "basket_snapshot_reloads_total",
            "Total basket snapshot reload attempts",
            ["result"],
            registry=self.registry,
        )
        self.optimize_items_count = Histogram(
            "basket_optimize_items_count",
            "Number of items requested in POST /api/v1/basket/optimize",
            buckets=(1, 2, 3, 5, 8, 12, 20, 35, 50),
            registry=self.registry,
        )
        self.listed_unknown_warnings_total = Counter(
            "basket_listed_unknown_warnings_total",
            "Total LISTED_UNKNOWN stock warnings emitted by basket optimizer",
            registry=self.registry,
        )

    def record_snapshot_ok(self, state: BasketSnapshotState) -> None:
        self.snapshot_info.clear()
        self.snapshot_info.labels(snapshot_id=state.snapshot_id, data_dt=state.data_dt).set(1.0)
        self.snapshot_reloads_total.labels(result="ok").inc()
        self.update_snapshot_age(state)

    def record_snapshot_error(self) -> None:
        self.snapshot_reloads_total.labels(result="error").inc()

    def update_snapshot_age(self, state: BasketSnapshotState) -> None:
        if state.generated_at_epoch is not None:
            self.snapshot_age_seconds.set(max(0.0, time.time() - state.generated_at_epoch))

    def render(self) -> bytes:
        return generate_latest(self.registry)
