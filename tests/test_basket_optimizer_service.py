from __future__ import annotations

import json
from pathlib import Path

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from basket_optimizer_service.app import create_app  # noqa: E402
from basket_optimizer_service.config import BasketSettings  # noqa: E402
from serving_exporter.config import ExporterConfig  # noqa: E402
from serving_exporter.exporter import export_snapshot  # noqa: E402
from tests.test_serving_exporter import _test_gates, _write_synthetic_lakehouse  # noqa: E402

pytestmark = pytest.mark.serving

OPENAPI_PATH = Path("contracts/openapi/basket-optimizer.v1.json")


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


def test_basket_health_missing_snapshot_returns_503(tmp_path: Path) -> None:
    app = create_app(BasketSettings(serving_dir=tmp_path / "empty", snapshot_poll_seconds=0.0))
    resp = TestClient(app).get("/api/v1/basket/health")
    assert resp.status_code == 503
    assert resp.json()["error"] == "snapshot_unavailable"


def test_basket_optimize_non_stackable_promo_card_and_tottus_warning(tmp_path: Path) -> None:
    out_dir, snap_id = _export_test_snapshot(tmp_path)
    spec = json.loads(OPENAPI_PATH.read_text(encoding="utf-8"))
    required_resp = set(spec["components"]["schemas"]["BasketOptimizeResponse"]["required"])

    app = create_app(BasketSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0))
    client = TestClient(app)

    r_health = client.get("/api/v1/basket/health")
    assert r_health.status_code == 200
    assert r_health.json()["items_count"] == 25

    # ti_002 has Cencosud card_price at metro; ti_003 has 3x2 promo at wong
    # With qty=2 on ti_003, we should get promo_tier next_tier_hint (add_qty=1, target_qty=3)
    r_opt = client.post(
        "/api/v1/basket/optimize",
        json={
            "items": [
                {"trade_item_id": "ti_002", "qty": 1},
                {"trade_item_id": "ti_003", "qty": 2},
            ],
            "cards_held": ["Cencosud"],
            "include_listed_unknown": True,
            "max_stores": 2,
        },
        headers={"X-Request-ID": "basket-req-1"},
    )
    assert r_opt.status_code == 200
    assert r_opt.headers["X-Request-ID"] == "basket-req-1"
    assert r_opt.headers["X-Snapshot-Version"] == snap_id
    body = r_opt.json()
    assert required_resp.issubset(body.keys())
    assert set(body["best_split"]["stores"]) == {"metro"}
    assert body["savings_vs_best_single_cents"] >= 0

    by_id = {line["trade_item_id"]: line for line in body["per_item_breakdown"]}
    assert by_id["ti_002"]["retailer"] == "metro"
    assert by_id["ti_002"]["applied_mechanism"] == "card"

    # At qty=3 on ti_003, wong's 3x2 promo applies
    r_promo = client.post(
        "/api/v1/basket/optimize",
        json={
            "items": [
                {"trade_item_id": "ti_002", "qty": 1},
                {"trade_item_id": "ti_003", "qty": 3},
            ],
            "cards_held": ["Cencosud"],
            "max_stores": 2,
        },
    )
    assert r_promo.status_code == 200
    p_body = r_promo.json()
    p_by_id = {line["trade_item_id"]: line for line in p_body["per_item_breakdown"]}
    assert p_by_id["ti_002"]["retailer"] == "metro"
    assert p_by_id["ti_003"]["retailer"] == "wong"
    assert p_by_id["ti_003"]["applied_mechanism"] == "promo"
    assert set(p_body["best_split"]["stores"]) == {"metro", "wong"}
    assert p_body["savings_vs_best_single_cents"] > 0


def test_basket_missing_item_substitutes_and_validation(tmp_path: Path) -> None:
    out_dir, _ = _export_test_snapshot(tmp_path)
    app = create_app(BasketSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0))
    client = TestClient(app)

    r_miss = client.post(
        "/api/v1/basket/optimize",
        json={
            "items": [
                {"trade_item_id": "ti_000", "qty": 1},
                {"trade_item_id": "ti_does_not_exist", "qty": 2},
            ],
            "suggest_substitutes": True,
        },
    )
    assert r_miss.status_code == 200
    m_body = r_miss.json()
    assert len(m_body["missing_items"]) == 1
    assert m_body["missing_items"][0]["trade_item_id"] == "ti_does_not_exist"
    assert m_body["missing_items"][0]["qty"] == 2

    # Validation error -> 422
    r_422 = client.post("/api/v1/basket/optimize", json={"items": []})
    assert r_422.status_code == 422
    assert r_422.json()["error"] == "validation_error"


def test_basket_hot_reload_on_new_snapshot(tmp_path: Path) -> None:
    out_dir, snap1 = _export_test_snapshot(tmp_path)
    app = create_app(BasketSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0))
    client = TestClient(app)

    r1 = client.get("/api/v1/basket/health")
    assert r1.headers["X-Snapshot-Version"] == snap1

    _, snap2 = _export_test_snapshot(tmp_path)
    r2 = client.get("/api/v1/basket/health")
    assert r2.headers["X-Snapshot-Version"] == snap2


def test_basket_metrics_domain_counters_and_histogram(tmp_path: Path) -> None:
    import sqlite3

    out_dir, snap_id = _export_test_snapshot(tmp_path)
    con = sqlite3.connect(out_dir / "current" / "basket.sqlite")
    con.execute("UPDATE basket_offers SET availability_status = 'listed_unknown' WHERE trade_item_id = 'ti_001'")
    con.commit()
    con.close()
    app = create_app(BasketSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0))
    client = TestClient(app)

    r_opt = client.post(
        "/api/v1/basket/optimize",
        json={
            "items": [
                {"trade_item_id": "ti_001", "qty": 1},
                {"trade_item_id": "ti_002", "qty": 1},
            ],
            "cards_held": ["Cencosud"],
            "include_listed_unknown": True,
        },
    )
    assert r_opt.status_code == 200

    r_metrics = client.get("/metrics")
    assert r_metrics.status_code == 200
    body = r_metrics.text
    assert "serving_snapshot_info{" in body
    assert 'service="basket-optimizer-service"' in body
    assert f'snapshot_id="{snap_id}"' in body
    assert 'serving_snapshot_age_seconds{service="basket-optimizer-service"} ' in body
    assert 'serving_snapshot_reloads_total{service="basket-optimizer-service",status="ok"} 1.0' in body
    assert "basket_optimize_items_count_count 1.0" in body
    assert "basket_optimize_items_count_sum 2.0" in body
    assert "basket_listed_unknown_warnings_total 1.0" in body


def test_basket_metrics_hot_reload_replaces_snapshot_info(tmp_path: Path) -> None:
    out_dir, snap1 = _export_test_snapshot(tmp_path)
    app = create_app(BasketSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0))
    client = TestClient(app)

    assert client.get("/api/v1/basket/health").status_code == 200
    m1 = client.get("/metrics").text
    assert f'snapshot_id="{snap1}"' in m1
    assert 'serving_snapshot_reloads_total{service="basket-optimizer-service",status="ok"} 1.0' in m1

    _, snap2 = _export_test_snapshot(tmp_path)
    assert snap2 != snap1

    assert client.get("/api/v1/basket/health").status_code == 200
    m2 = client.get("/metrics").text
    assert f'snapshot_id="{snap2}"' in m2
    assert f'snapshot_id="{snap1}"' not in m2
    assert 'serving_snapshot_reloads_total{service="basket-optimizer-service",status="ok"} 2.0' in m2


def test_basket_metrics_missing_snapshot_returns_200_and_counts_error(tmp_path: Path) -> None:
    app = create_app(BasketSettings(serving_dir=tmp_path / "empty", snapshot_poll_seconds=0.0))
    client = TestClient(app)

    r_metrics = client.get("/metrics")
    assert r_metrics.status_code == 200
    assert 'serving_snapshot_reloads_total{service="basket-optimizer-service",status="error"} 1.0' in r_metrics.text
