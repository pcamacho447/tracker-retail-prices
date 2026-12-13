from __future__ import annotations

import json
from pathlib import Path
import sqlite3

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


@pytest.mark.parametrize(
    ("delivery_cost", "max_stores", "stores", "merchandise", "delivery", "net_savings"),
    [
        (None, 4, ["metro", "plazavea", "wong"], 7700, 0, 700),
        (100, 4, ["metro", "plazavea", "wong"], 7700, 200, 500),
        (100, 2, ["plazavea", "wong"], 7900, 100, 400),
        (499, 4, ["plazavea", "wong"], 7900, 499, 1),
        (500, 4, ["wong"], 8400, 0, 0),
        (100000, 4, ["wong"], 8400, 0, 0),
    ],
)
def test_basket_optimize_ranks_net_cost_and_charges_only_used_stores(
    tmp_path: Path,
    delivery_cost: int | None,
    max_stores: int,
    stores: list[str],
    merchandise: int,
    delivery: int,
    net_savings: int,
) -> None:
    out_dir, _ = _export_test_snapshot(tmp_path)
    app = create_app(BasketSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0))
    client = TestClient(app)
    payload = {
        "items": [
            {"trade_item_id": "ti_000", "qty": 1},
            {"trade_item_id": "ti_002", "qty": 1},
            {"trade_item_id": "ti_003", "qty": 3},
        ],
        "cards_held": ["Cencosud"],
        "max_stores": max_stores,
    }
    if delivery_cost is not None:
        payload["delivery_cost_per_extra_store_cents"] = delivery_cost
    response = client.post("/api/v1/basket/optimize", json=payload)

    assert response.status_code == 200
    body = response.json()
    assert body["best_split"]["stores"] == stores
    assert body["best_split"]["total_cents"] == merchandise
    assert body["best_split"]["delivery_cost_cents"] == delivery
    assert body["best_split"]["net_total_cents"] == merchandise + delivery
    assert body["single_store_ranking"][0]["total_cents"] == 8400
    assert body["savings_vs_best_single_cents"] == 8400 - merchandise
    assert body["net_savings_vs_best_single_cents"] == net_savings
    assert body["split_recommended"] is (len(stores) > 1)
    if delivery_cost is None:
        payload["delivery_cost_per_extra_store_cents"] = 0
        assert client.post("/api/v1/basket/optimize", json=payload).json() == body


def test_basket_optimize_prioritizes_coverage_for_partial_baskets(tmp_path: Path) -> None:
    out_dir, _ = _export_test_snapshot(tmp_path)
    with sqlite3.connect(out_dir / "current" / "basket.sqlite") as con:
        con.execute(
            """
            DELETE FROM basket_offers
            WHERE (trade_item_id = 'ti_000' AND retailer NOT IN ('plazavea', 'metro'))
                OR (trade_item_id = 'ti_002' AND retailer <> 'metro')
                OR (trade_item_id = 'ti_003' AND retailer <> 'plazavea')
            """
        )
    client = TestClient(create_app(BasketSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0)))
    response = client.post(
        "/api/v1/basket/optimize",
        json={
            "items": [
                {"trade_item_id": "ti_000", "qty": 1},
                {"trade_item_id": "ti_002", "qty": 1},
                {"trade_item_id": "ti_003", "qty": 3},
                {"trade_item_id": "missing", "qty": 1},
            ],
            "cards_held": ["Cencosud"],
            "delivery_cost_per_extra_store_cents": 100000,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["best_split"] == {
        "stores": ["metro", "plazavea"],
        "total_cents": 9850,
        "delivery_cost_cents": 100000,
        "net_total_cents": 109850,
    }
    assert body["single_store_ranking"][0]["retailer"] == "metro"
    assert body["single_store_ranking"][0]["complete"] is False
    assert body["savings_vs_best_single_cents"] == 500
    assert body["net_savings_vs_best_single_cents"] == -99500
    assert body["split_recommended"] is False
    assert [item["trade_item_id"] for item in body["missing_items"]] == ["missing"]


@pytest.mark.parametrize("delivery_cost", [-1, 100001])
def test_basket_optimize_rejects_delivery_cost_out_of_range(tmp_path: Path, delivery_cost: int) -> None:
    client = TestClient(create_app(BasketSettings(serving_dir=tmp_path / "empty", snapshot_poll_seconds=0.0)))
    response = client.post(
        "/api/v1/basket/optimize",
        json={
            "items": [{"trade_item_id": "ti_000", "qty": 1}],
            "delivery_cost_per_extra_store_cents": delivery_cost,
        },
    )
    assert response.status_code == 422
    assert response.json()["error"] == "validation_error"


def test_basket_compare_partitions_items_and_evaluates_cards_and_promos(tmp_path: Path) -> None:
    out_dir, snap_id = _export_test_snapshot(tmp_path)
    with sqlite3.connect(out_dir / "current" / "basket.sqlite") as con:
        con.execute(
            """
            UPDATE basket_offers SET availability_status = 'out_of_stock'
            WHERE retailer = 'wong' AND trade_item_id = 'ti_000'
            """
        )
        con.execute(
            """
            UPDATE basket_offers SET availability_status = 'listed_unknown'
            WHERE retailer = 'metro' AND trade_item_id = 'ti_001'
            """
        )
        con.execute(
            """
            UPDATE basket_offers SET card_program = 'Cencosud', card_price_cents = 1700
            WHERE retailer = 'wong' AND trade_item_id = 'ti_003'
            """
        )
    client = TestClient(create_app(BasketSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0)))
    payload = {
        "left": "metro",
        "right": "wong",
        "items": [
            {"trade_item_id": "ti_002", "qty": 1},
            {"trade_item_id": "ti_003", "qty": 1},
            {"trade_item_id": "ti_000", "qty": 2},
            {"trade_item_id": "ti_001", "qty": 3},
            {"trade_item_id": "missing", "qty": 2},
            {"trade_item_id": "ti_003", "qty": 2},
            {"trade_item_id": "ti_005", "qty": 1},
        ],
        "cards_held": ["Cencosud"],
        "include_listed_unknown": False,
    }
    response = client.post("/api/v1/basket/compare", json=payload, headers={"X-Request-ID": "compare-test"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "compare-test"
    assert response.headers["X-Snapshot-Version"] == snap_id
    assert response.headers["Cache-Control"] == "no-store"
    body = response.json()
    assert body["snapshot_id"] == snap_id
    assert body["data_dt"] == "2026-12-10"
    assert (body["left"], body["right"]) == ("metro", "wong")
    assert body["left_common_total_cents"] == 10600
    assert body["right_common_total_cents"] == 8650
    assert body["winner"] == "right"
    assert body["savings_cents"] == 1950
    assert body["savings_pct"] == pytest.approx(100 * 1950 / 10600)

    common = body["common_items"]
    assert [(row["trade_item_id"], row["qty"]) for row in common] == [("ti_002", 1), ("ti_003", 3), ("ti_005", 1)]
    assert [
        (row["left_cents"], row["right_cents"], row["left_mechanism"], row["right_mechanism"], row["winner"], row["diff_cents"])
        for row in common
    ] == [
        (1900, 2100, "card", "normal", "left", 200),
        (6450, 4300, "normal", "promo", "right", 2150),
        (2250, 2250, "normal", "normal", "tie", 0),
    ]
    assert common[1]["slug"]
    assert common[1]["canonical_name"] == "Producto Prueba 003"

    left_only, = body["left_only_items"]
    right_only, = body["right_only_items"]
    neither, = body["neither_items"]
    assert (left_only["trade_item_id"], left_only["qty"], left_only["left_cents"]) == ("ti_000", 2, 4000)
    assert (right_only["trade_item_id"], right_only["qty"], right_only["right_cents"]) == ("ti_001", 3, 6150)
    assert left_only["left_mechanism"] == right_only["right_mechanism"] == "normal"
    assert left_only["right_cents"] is left_only["right_mechanism"] is None
    assert right_only["left_cents"] is right_only["left_mechanism"] is None
    assert (neither["trade_item_id"], neither["qty"]) == ("missing", 2)
    assert neither["left_cents"] is neither["right_cents"] is None
    assert neither["slug"] is neither["canonical_name"] is None
    assert all(row["winner"] is None and row["diff_cents"] is None for row in (left_only, right_only, neither))

    payload.pop("include_listed_unknown")
    payload.pop("cards_held")
    defaults = client.post("/api/v1/basket/compare", json=payload)
    assert defaults.status_code == 200
    default_body = defaults.json()
    assert default_body["right_only_items"] == []
    assert [row["trade_item_id"] for row in default_body["common_items"]] == ["ti_002", "ti_003", "ti_001", "ti_005"]
    assert default_body["common_items"][0]["left_mechanism"] == "normal"
    assert default_body["common_items"][0]["winner"] == "tie"


def test_basket_compare_no_common_items_is_zero_savings_tie(tmp_path: Path) -> None:
    out_dir, _ = _export_test_snapshot(tmp_path)
    client = TestClient(create_app(BasketSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0)))
    response = client.post(
        "/api/v1/basket/compare",
        json={
            "left": "tottus",
            "right": "wong",
            "items": [{"trade_item_id": "ti_000", "qty": 1}],
            "include_listed_unknown": False,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["common_items"] == []
    assert body["right_only_items"][0]["right_cents"] == 2000
    assert body["winner"] == "tie"
    assert body["left_common_total_cents"] == body["right_common_total_cents"] == 0
    assert body["savings_cents"] == body["savings_pct"] == 0


def test_basket_compare_validation_and_missing_snapshot(tmp_path: Path) -> None:
    client = TestClient(create_app(BasketSettings(serving_dir=tmp_path / "empty", snapshot_poll_seconds=0.0)))
    items = [{"trade_item_id": "ti_000", "qty": 1}]
    headers = {"X-Request-ID": "compare-validation"}
    identical = client.post(
        "/api/v1/basket/compare", json={"left": "metro", "right": "metro", "items": items}, headers=headers
    )
    assert identical.status_code == 422
    assert identical.headers["X-Request-ID"] == "compare-validation"
    assert identical.json()["error"] == "validation_error"
    for invalid_items in ([], items * 61, [{"trade_item_id": "ti_000", "qty": 100}]):
        invalid = client.post("/api/v1/basket/compare", json={"left": "metro", "right": "wong", "items": invalid_items})
        assert invalid.status_code == 422
    missing = client.post("/api/v1/basket/compare", json={"left": "metro", "right": "wong", "items": items})
    assert missing.status_code == 503
    assert missing.json()["error"] == "snapshot_unavailable"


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
