from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from catalog_deals_service.app import create_app  # noqa: E402
from catalog_deals_service.config import CatalogSettings  # noqa: E402
from catalog_deals_service.typesense import TypesenseUnavailableError  # noqa: E402
from serving_exporter.config import ExporterConfig  # noqa: E402
from serving_exporter.exporter import export_snapshot  # noqa: E402
from tests.test_serving_exporter import _test_gates, _write_synthetic_lakehouse  # noqa: E402

pytestmark = pytest.mark.serving

OPENAPI_PATH = Path("contracts/openapi/catalog-deals.v1.json")


def _export_test_snapshot(tmp_path: Path) -> tuple[Path, str]:
    data_dir = tmp_path / "data"
    out_dir = tmp_path / "serving"
    if not data_dir.exists():
        _write_synthetic_lakehouse(data_dir)
    res = export_snapshot(
        ExporterConfig(
            data_dir=data_dir,
            out_dir=out_dir,
            config_dir=Path("config"),
            retention_n=3,
            skip_typesense=True,
            gates=_test_gates(),
        )
    )
    return out_dir, res.snapshot_id


def _make_ts_mock(*, healthy: bool = True, found_ids: list[str] | None = None) -> MagicMock:
    mock = MagicMock()
    mock.is_healthy.return_value = healthy
    if healthy:
        ids = found_ids if found_ids is not None else ["ti_000", "ti_001"]
        mock.search.return_value = (len(ids), ids)
    else:
        mock.search.side_effect = TypesenseUnavailableError("mocked down")
    return mock


def test_catalog_health_missing_snapshot_returns_503(tmp_path: Path) -> None:
    app = create_app(
        CatalogSettings(serving_dir=tmp_path / "empty", snapshot_poll_seconds=0.0),
        typesense_client=_make_ts_mock(healthy=True),
    )
    client = TestClient(app)
    resp = client.get("/api/v1/health", headers={"X-Request-ID": "req-503-test"})
    assert resp.status_code == 503
    assert resp.headers["X-Request-ID"] == "req-503-test"
    body = resp.json()
    assert body["error"] == "snapshot_unavailable"
    assert body["request_id"] == "req-503-test"


def test_catalog_health_ok_and_degraded(tmp_path: Path) -> None:
    out_dir, snap_id = _export_test_snapshot(tmp_path)

    app_ok = create_app(
        CatalogSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0),
        typesense_client=_make_ts_mock(healthy=True),
    )
    r_ok = TestClient(app_ok).get("/api/v1/health")
    assert r_ok.status_code == 200
    assert r_ok.headers["X-Snapshot-Version"] == snap_id
    assert r_ok.json()["status"] == "ok"
    assert r_ok.json()["typesense_ok"] is True

    app_deg = create_app(
        CatalogSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0),
        typesense_client=_make_ts_mock(healthy=False),
    )
    r_deg = TestClient(app_deg).get("/api/v1/health")
    assert r_deg.status_code == 200
    assert r_deg.json()["status"] == "degraded"
    assert r_deg.json()["typesense_ok"] is False


def test_catalog_meta_etag_and_304(tmp_path: Path) -> None:
    out_dir, snap_id = _export_test_snapshot(tmp_path)
    spec = json.loads(OPENAPI_PATH.read_text(encoding="utf-8"))
    required_meta = set(spec["components"]["schemas"]["MetaResponse"]["required"])

    app = create_app(
        CatalogSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0),
        typesense_client=_make_ts_mock(healthy=True),
    )
    client = TestClient(app)

    r1 = client.get("/api/v1/meta")
    assert r1.status_code == 200
    assert r1.headers["X-Snapshot-Version"] == snap_id
    etag = r1.headers["ETag"]
    body = r1.json()
    assert required_meta.issubset(body.keys())
    assert body["trade_items"] == 25
    assert "Cencosud" in body["card_programs"]

    # Strong ETag match -> 304
    r2 = client.get("/api/v1/meta", headers={"If-None-Match": etag})
    assert r2.status_code == 304

    # Weak ETag match (e.g. nginx gzip) -> 304
    r3 = client.get("/api/v1/meta", headers={"If-None-Match": f"W/{etag}"})
    assert r3.status_code == 304


def test_catalog_search_typesense_and_sqlite_fallback(tmp_path: Path) -> None:
    out_dir, _ = _export_test_snapshot(tmp_path)

    # 1. Typesense primary path preserves order
    ts_mock = _make_ts_mock(healthy=True, found_ids=["ti_002", "ti_000"])
    app_ts = create_app(
        CatalogSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0),
        typesense_client=ts_mock,
    )
    r_ts = TestClient(app_ts).get("/api/v1/search?q=arroz&sort=drop_desc")
    assert r_ts.status_code == 200
    assert [it["trade_item_id"] for it in r_ts.json()["items"]] == ["ti_002", "ti_000"]

    # 2. SQLite fallback when Typesense is down (accent-insensitive ES-PE + filters)
    app_fb = create_app(
        CatalogSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0),
        typesense_client=_make_ts_mock(healthy=False),
    )
    client_fb = TestClient(app_fb)

    r_acc = client_fb.get("/api/v1/search?q=arroz%20costeno&only_comparable=true")
    assert r_acc.status_code == 200
    assert r_acc.json()["total"] == 2
    assert {it["trade_item_id"] for it in r_acc.json()["items"]} == {"ti_000", "ti_001"}

    r_card = client_fb.get("/api/v1/search?has_card=true&retailer=metro")
    assert r_card.status_code == 200
    assert r_card.json()["total"] == 1
    assert r_card.json()["items"][0]["trade_item_id"] == "ti_002"

    r_promo = client_fb.get("/api/v1/search?has_promo=true")
    assert r_promo.status_code == 200
    assert r_promo.json()["total"] == 1
    assert r_promo.json()["items"][0]["trade_item_id"] == "ti_003"

    r_drop = client_fb.get("/api/v1/search?has_real_drop=true&sort=drop_desc")
    assert r_drop.status_code == 200
    assert r_drop.json()["total"] == 1
    assert r_drop.json()["items"][0]["trade_item_id"] == "ti_000"

    r_bad = client_fb.get("/api/v1/search?page_size=999")
    assert r_bad.status_code == 422
    assert r_bad.json()["error"] == "validation_error"


def test_catalog_product_detail_history_equivalents_and_deals(tmp_path: Path) -> None:
    out_dir, _ = _export_test_snapshot(tmp_path)
    app = create_app(
        CatalogSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0),
        typesense_client=_make_ts_mock(healthy=True),
    )
    client = TestClient(app)

    # Product detail
    r_det = client.get("/api/v1/products/ti_000")
    assert r_det.status_code == 200
    det = r_det.json()
    assert det["trade_item_id"] == "ti_000"
    assert len(det["offers"]) == 4
    assert det["offers"][0]["retailer"] == "plazavea"

    # Lookup by slug also works
    r_slug = client.get(f"/api/v1/products/{det['slug']}")
    assert r_slug.status_code == 200
    assert r_slug.json()["trade_item_id"] == "ti_000"

    # Missing product -> 404
    r_404 = client.get("/api/v1/products/ti_nonexistent")
    assert r_404.status_code == 404
    assert r_404.json()["error"] == "not_found"

    # History (RLE events)
    r_hist = client.get("/api/v1/products/ti_000/history?days=30")
    assert r_hist.status_code == 200
    events = r_hist.json()["events"]
    assert len(events) >= 4
    pv_events = [e for e in events if e["retailer"] == "plazavea"]
    assert len(pv_events) == 2

    # Equivalents
    r_eq = client.get("/api/v1/products/ti_000/equivalents")
    assert r_eq.status_code == 200
    eq_body = r_eq.json()
    assert eq_body["comparison_group_id"] == "cg_1"
    assert len(eq_body["items"]) > 0

    # Deals (must include slug from joined trade_items)
    r_deals = client.get("/api/v1/deals?min_drop_pct=5&only_fmcg=true")
    assert r_deals.status_code == 200
    deals = r_deals.json()["items"]
    assert len(deals) == 1
    assert deals[0]["trade_item_id"] == "ti_000"
    assert deals[0]["slug"] == det["slug"]
    assert deals[0]["drop_vs_median_pct"] <= -5.0
    assert deals[0]["deal_tier"] in ("new_low", "return_to_promo")
    assert deals[0]["is_new_30d_low"] is True


def test_catalog_hot_reload_on_new_snapshot(tmp_path: Path) -> None:
    out_dir, snap1 = _export_test_snapshot(tmp_path)
    app = create_app(
        CatalogSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0),
        typesense_client=_make_ts_mock(healthy=True),
    )
    client = TestClient(app)

    r1 = client.get("/api/v1/meta")
    assert r1.status_code == 200
    assert r1.headers["X-Snapshot-Version"] == snap1
    etag1 = r1.headers["ETag"]

    # Export snapshot v2
    _, snap2 = _export_test_snapshot(tmp_path)
    assert snap2 != snap1

    r2 = client.get("/api/v1/meta", headers={"If-None-Match": etag1})
    assert r2.status_code == 200
    assert r2.headers["X-Snapshot-Version"] == snap2
    assert r2.headers["ETag"] != etag1


def test_catalog_metrics_domain_gauges_and_fallback(tmp_path: Path) -> None:
    out_dir, snap_id = _export_test_snapshot(tmp_path)
    app = create_app(
        CatalogSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0),
        typesense_client=_make_ts_mock(healthy=False),
    )
    client = TestClient(app)

    r_search = client.get("/api/v1/search?q=arroz")
    assert r_search.status_code == 200

    r_metrics = client.get("/metrics")
    assert r_metrics.status_code == 200
    body = r_metrics.text
    assert "serving_snapshot_info{" in body
    assert 'service="catalog-deals-service"' in body
    assert f'snapshot_id="{snap_id}"' in body
    assert 'serving_snapshot_age_seconds{service="catalog-deals-service"} ' in body
    assert 'serving_snapshot_reloads_total{service="catalog-deals-service",status="ok"} 1.0' in body
    assert "catalog_typesense_healthy 0.0" in body
    assert "catalog_search_fallback_total 1.0" in body
    assert "catalog_trade_items_total 25.0" in body
    assert "catalog_audited_deals_total " in body
    assert "catalog_isolated_n2_total " in body


def test_catalog_metrics_hot_reload_replaces_snapshot_info(tmp_path: Path) -> None:
    out_dir, snap1 = _export_test_snapshot(tmp_path)
    app = create_app(
        CatalogSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0),
        typesense_client=_make_ts_mock(healthy=True),
    )
    client = TestClient(app)

    assert client.get("/api/v1/meta").status_code == 200
    m1 = client.get("/metrics").text
    assert f'snapshot_id="{snap1}"' in m1
    assert 'serving_snapshot_reloads_total{service="catalog-deals-service",status="ok"} 1.0' in m1

    _, snap2 = _export_test_snapshot(tmp_path)
    assert snap2 != snap1

    assert client.get("/api/v1/meta").status_code == 200
    m2 = client.get("/metrics").text
    assert f'snapshot_id="{snap2}"' in m2
    assert f'snapshot_id="{snap1}"' not in m2
    assert 'serving_snapshot_reloads_total{service="catalog-deals-service",status="ok"} 2.0' in m2


def test_catalog_metrics_missing_snapshot_returns_200_and_counts_error(tmp_path: Path) -> None:
    app = create_app(
        CatalogSettings(serving_dir=tmp_path / "empty", snapshot_poll_seconds=0.0),
        typesense_client=_make_ts_mock(healthy=True),
    )
    client = TestClient(app)

    r_metrics = client.get("/metrics")
    assert r_metrics.status_code == 200
    assert 'serving_snapshot_reloads_total{service="catalog-deals-service",status="error"} 1.0' in r_metrics.text
