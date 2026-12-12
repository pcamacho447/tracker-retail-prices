from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from unittest.mock import MagicMock, patch

import httpx
import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from catalog_deals_service.app import create_app  # noqa: E402
from catalog_deals_service.comparisons import read_chain_ranking  # noqa: E402
from catalog_deals_service.config import CatalogSettings  # noqa: E402
from catalog_deals_service.snapshot import CatalogSnapshotState  # noqa: E402
from catalog_deals_service.typesense import TypesenseClient, TypesenseUnavailableError  # noqa: E402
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


@pytest.fixture
def catalog_snapshot(tmp_path: Path) -> Path:
    out_dir, _ = _export_test_snapshot(tmp_path)
    return out_dir


def _catalog_client(out_dir: Path, typesense: TypesenseClient | None = None) -> TestClient:
    return TestClient(
        create_app(
            CatalogSettings(serving_dir=out_dir, snapshot_poll_seconds=0.0),
            typesense_client=typesense or _make_ts_mock(healthy=False),
        )
    )


@pytest.fixture
def deals_snapshot(catalog_snapshot: Path) -> Path:
    with closing(sqlite3.connect(catalog_snapshot / "current" / "catalog.sqlite")) as con, con:
        con.executescript(
            """
            UPDATE offers SET is_fake_discount = 1, list_price_cents = 4000
            WHERE (trade_item_id, retailer) IN (('ti_001', 'metro'), ('ti_002', 'wong'));
            UPDATE offers SET median_30d_cents = NULL, delta_vs_median_30d_pct = NULL
            WHERE trade_item_id = 'ti_001' AND retailer = 'metro';
            UPDATE offers SET is_fake_discount = 1, list_price_cents = 9000,
                              availability_status = 'out_of_stock'
            WHERE trade_item_id = 'ti_003' AND retailer = 'metro';
            UPDATE offers SET is_fake_discount = 1, list_price_cents = selling_price_cents
            WHERE trade_item_id = 'ti_004' AND retailer = 'metro';
            UPDATE offers SET is_fake_discount = 1, list_price_cents = 9000
            WHERE trade_item_id = 'ti_005' AND retailer = 'metro';
            UPDATE trade_items SET es_fmcg_core = 0 WHERE trade_item_id = 'ti_005';
            UPDATE offers SET card_program = 'Cencosud', card_price_cents = 1700
            WHERE trade_item_id = 'ti_005' AND retailer = 'wong';
            UPDATE offers SET card_program = 'Cencosud', card_price_cents = 1700
            WHERE trade_item_id = 'ti_006' AND retailer = 'wong';
            INSERT INTO audited_deals
            SELECT 'ti_007', 'metro', 'metro_007', 'Secondary deal', brand,
                   department_slug, image_thumb_url, availability_status, 0, n_retailers,
                   selling_price_cents, list_price_cents, 1000, 'Cencosud',
                   median_30d_cents, prev_min_30d_cents, market_median_30d_cents,
                   ref_price_cents, n_obs_30d, -40, 800, 0, 0, 'return_to_promo'
            FROM audited_deals WHERE trade_item_id = 'ti_000';
            """
        )
    return catalog_snapshot


def test_highlights_choose_new_low_and_largest_eligible_advertised_gap(deals_snapshot: Path) -> None:
    client = _catalog_client(deals_snapshot)
    path = "/api/v1/deals/highlights?only_fmcg=false"
    resp = client.get(path)
    assert resp.status_code == 200
    data = resp.json()
    assert data["hallazgo"]["trade_item_id"] == "ti_000"
    assert data["hallazgo"]["deal_tier"] == "new_low"
    assert data["trampa"]["trade_item_id"] == "ti_005"
    assert data["trampa"]["inflated_gap_cents"] == 6750
    assert data["trampa"]["advertised_discount_pct"] == 75.0
    assert data["trampa"]["data_dt"] == "2026-12-10"
    assert client.get(path, headers={"If-None-Match": resp.headers["ETag"]}).status_code == 304

    filtered = client.get("/api/v1/deals/highlights?retailer=metro").json()
    assert filtered["hallazgo"] is None
    assert filtered["trampa"]["trade_item_id"] == "ti_001"
    assert filtered["trampa"]["median_30d_cents"] is None
    assert filtered["trampa"]["delta_vs_median_30d_pct"] is None
    empty = client.get("/api/v1/deals/highlights?department=absent").json()
    assert empty["hallazgo"] is empty["trampa"] is None


def test_traps_pagination_and_deal_filters(deals_snapshot: Path) -> None:
    client = _catalog_client(deals_snapshot)
    response = client.get("/api/v1/deals/traps?page=2&page_size=1")
    assert response.status_code == 200
    page = response.json()
    assert (page["total"], page["page"], page["page_size"]) == (2, 2, 1)
    assert page["items"][0]["trade_item_id"] == "ti_002"
    assert page["items"][0]["median_30d_cents"] == 2100
    assert page["items"][0]["advertised_discount_pct"] == 47.5
    assert client.get("/api/v1/deals/traps?page_size=0").status_code == 422
    assert client.get("/api/v1/deals/traps?page=10000000000000000000").json()["items"] == []
    assert client.get("/api/v1/deals/traps?retailer=metro").json()["total"] == 1

    assert client.get("/api/v1/deals").json()["total"] == 1
    for card_or_tier in ("deal_tier=return_to_promo", "card_program=Cencosud"):
        deals = client.get(f"/api/v1/deals?only_fmcg=false&{card_or_tier}").json()
        assert [d["trade_item_id"] for d in deals["items"]] == ["ti_007"]
    deals = client.get("/api/v1/deals?only_fmcg=false&card_program=Cencosud&deal_tier=new_low").json()
    assert deals["total"] == 0
    assert client.get("/api/v1/deals?card_program=other").status_code == 422


@pytest.fixture
def search_http() -> Iterator[tuple[TypesenseClient, MagicMock]]:
    typesense = TypesenseClient(base_url="http://typesense", api_key="test")
    handler = MagicMock()
    with httpx.Client(base_url="http://typesense", transport=httpx.MockTransport(handler)) as client:
        with patch.object(typesense, "_client", client):
            yield typesense, handler
    typesense.close()


def _set_snapshot_collection(out_dir: Path, collection_name: str) -> None:
    manifest_path = out_dir / "current" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["typesense"] = {
        "collection_name": collection_name,
        "alias_name": "trade_items_current",
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")


def test_search_facet_filters_on_typesense(
    deals_snapshot: Path, search_http: tuple[TypesenseClient, MagicMock]
) -> None:
    typesense, handler = search_http
    _set_snapshot_collection(deals_snapshot, "trade_items_filtered")
    handler.return_value = httpx.Response(200, json={"found": 1, "hits": [{"document": {"trade_item_id": "ti_006"}}]})
    resp = _catalog_client(deals_snapshot, typesense).get(
        "/api/v1/search", params={"card_program": "Cencosud", "is_fake_discount": False}
    )
    assert resp.status_code == 200
    request = handler.call_args.args[0]
    assert request.url.path == "/collections/trade_items_filtered/documents/search"
    assert request.url.params["filter_by"] == "card_programs:=`Cencosud` && has_fake_discount:=false"
    assert [item["trade_item_id"] for item in resp.json()["items"]] == ["ti_006"]


@pytest.mark.parametrize("typesense_status", [400, 404])
def test_search_legacy_typesense_and_sqlite_facets_use_exact_pagination(
    deals_snapshot: Path, search_http: tuple[TypesenseClient, MagicMock], typesense_status: int
) -> None:
    with closing(sqlite3.connect(deals_snapshot / "current" / "catalog.sqlite")) as con, con:
        columns = {row[1] for row in con.execute("PRAGMA table_info(trade_items)")}
        if "card_programs" in columns:
            con.execute("ALTER TABLE trade_items DROP COLUMN card_programs")
            con.execute("ALTER TABLE trade_items DROP COLUMN has_fake_discount")

    typesense, handler = search_http
    _set_snapshot_collection(deals_snapshot, "trade_items_legacy")
    handler.return_value = httpx.Response(
        typesense_status, json={"message": "Could not find a filter field named has_fake_discount"}
    )
    client = _catalog_client(deals_snapshot, typesense)
    page2 = client.get(
        "/api/v1/search?card_program=Cencosud&is_fake_discount=true&sort=price_asc&page=2&page_size=1"
    )
    assert page2.status_code == 200
    assert handler.call_args.args[0].url.path == "/collections/trade_items_legacy/documents/search"
    assert page2.json()["total"] == 2
    assert [item["trade_item_id"] for item in page2.json()["items"]] == ["ti_005"]
    real = client.get("/api/v1/search?card_program=Cencosud&is_fake_discount=false&retailer=metro").json()
    assert real["total"] == 1
    assert real["items"][0]["trade_item_id"] == "ti_006"
    fake_only = client.get("/api/v1/search?is_fake_discount=true").json()
    assert fake_only["total"] == 5
    assert client.get("/api/v1/search?card_program=other").status_code == 422


@pytest.mark.parametrize("collection", [None, "../other/collection", "trade_items_current"])
def test_search_filtered_snapshot_without_valid_physical_collection_uses_sqlite(
    deals_snapshot: Path, search_http: tuple[TypesenseClient, MagicMock], collection: str | None
) -> None:
    typesense, handler = search_http
    if collection is not None:
        _set_snapshot_collection(deals_snapshot, collection)
    handler.return_value = httpx.Response(200, json={"found": 0, "hits": []})
    resp = _catalog_client(deals_snapshot, typesense).get("/api/v1/search?is_fake_discount=false&card_program=Cencosud")
    assert resp.status_code == 200
    assert resp.json()["total"] == 1
    assert [item["trade_item_id"] for item in resp.json()["items"]] == ["ti_006"]
    handler.assert_not_called()


def test_search_uses_current_snapshots_collection_even_after_typesense_alias_moves(
    deals_snapshot: Path, search_http: tuple[TypesenseClient, MagicMock]
) -> None:
    typesense, handler = search_http
    version_a = (deals_snapshot / "current").resolve().name
    _set_snapshot_collection(deals_snapshot, "trade_items_a")

    def search_response(request: httpx.Request) -> httpx.Response:
        name = request.url.path.split("/")[2]
        # The alias already points to B while current still points to A.
        found = {"trade_items_a": (2, "ti_002"), "trade_items_b": (1, "ti_006"), "trade_items_current": (8, "ti_006")}
        total, item_id = found[name]
        return httpx.Response(200, json={"found": total, "hits": [{"document": {"trade_item_id": item_id}}]})

    handler.side_effect = search_response
    client = _catalog_client(deals_snapshot, typesense)
    path = "/api/v1/search?is_fake_discount=true&card_program=Cencosud&page_size=1"
    first = client.get(path)
    assert first.status_code == 200
    assert (first.json()["total"], first.headers["X-Snapshot-Version"]) == (2, version_a)
    assert [item["trade_item_id"] for item in first.json()["items"]] == ["ti_002"]
    assert handler.call_args.args[0].url.path == "/collections/trade_items_a/documents/search"

    _, version_b = _export_test_snapshot(deals_snapshot.parent)
    _set_snapshot_collection(deals_snapshot, "trade_items_b")
    with closing(sqlite3.connect(deals_snapshot / "current" / "catalog.sqlite")) as con, con:
        con.execute(
            """
            UPDATE offers SET card_program = 'Cencosud', card_price_cents = 1700, is_fake_discount = 1
            WHERE trade_item_id = 'ti_006' AND retailer = 'wong'
            """
        )
    second = client.get(path)
    assert second.status_code == 200
    assert (second.json()["total"], second.headers["X-Snapshot-Version"]) == (1, version_b)
    assert [item["trade_item_id"] for item in second.json()["items"]] == ["ti_006"]
    assert handler.call_args.args[0].url.path == "/collections/trade_items_b/documents/search"

    old_request = client.get("/api/v1/search?page_size=1")
    assert old_request.json()["total"] == 8
    assert handler.call_args.args[0].url.path == "/collections/trade_items_current/documents/search"


def test_equivalents_repair_old_ranks_and_filter_self(catalog_snapshot: Path) -> None:
    with closing(sqlite3.connect(catalog_snapshot / "current" / "catalog.sqlite")) as con, con:
        con.executescript(
            """
            UPDATE comparison_group_items
            SET availability_status = 'out_of_stock', unit_price_pen = 0.5
            WHERE trade_item_id = 'ti_000' AND retailer = 'plazavea';
            INSERT INTO comparison_group_items
            SELECT comparison_group_id, 99, trade_item_id, retailer, brand, canonical_name,
                   image_thumb_url, 100, 0.2, 0, 'listed_unknown'
            FROM comparison_group_items WHERE trade_item_id = 'ti_000' AND retailer = 'metro';
            """
        )
    client = _catalog_client(catalog_snapshot)
    rows = client.get("/api/v1/products/ti_000/equivalents").json()["items"]
    assert len(rows) == len({(r["trade_item_id"], r["retailer"]) for r in rows}) == 12
    assert rows[0]["unit_price_pen"] == 4.0
    assert rows[0]["gap_vs_cheapest_pct"] == 0
    assert rows[-1]["availability_status"] == "out_of_stock"
    assert rows[-1]["rank_in_group"] == 12
    assert rows[0]["slug"] == client.get("/api/v1/products/ti_000").json()["slug"]
    other_rows = client.get(f"/api/v1/products/{rows[0]['slug']}/equivalents?exclude_self=true").json()["items"]
    assert len(other_rows) == 8
    assert all(r["trade_item_id"] != "ti_000" for r in other_rows)
    with closing(sqlite3.connect(catalog_snapshot / "current" / "catalog.sqlite")) as con, con:
        con.execute("UPDATE comparison_group_items SET availability_status = 'out_of_stock'")
    assert _catalog_client(catalog_snapshot).get("/api/v1/products/ti_000/equivalents").json()["items"] == []


def test_equivalents_rank_by_eligible_card_unit_price(catalog_snapshot: Path) -> None:
    with closing(sqlite3.connect(catalog_snapshot / "current" / "catalog.sqlite")) as con, con:
        con.execute(
            """
            UPDATE offers SET card_price_cents = 100, card_program = 'Cencosud'
            WHERE trade_item_id = 'ti_001' AND retailer = 'metro'
            """
        )
    client = _catalog_client(catalog_snapshot)
    path = "/api/v1/products/ti_000/equivalents"
    regular = client.get(path)
    assert regular.status_code == 200
    regular_rows = regular.json()["items"]
    metro_regular = next(r for r in regular_rows if (r["trade_item_id"], r["retailer"]) == ("ti_001", "metro"))
    assert metro_regular["card_price_cents"] == 100
    assert metro_regular["card_program"] == "Cencosud"
    assert metro_regular["effective_price_cents"] == metro_regular["selling_price_cents"]

    response = client.get(
        path,
        params=[("cards_held", "Oh!"), ("cards_held", "Cencosud")],
        headers={"If-None-Match": regular.headers["ETag"]},
    )
    assert response.status_code == 200
    rows = response.json()["items"]
    cheapest = rows[0]
    assert (cheapest["trade_item_id"], cheapest["retailer"], cheapest["effective_price_cents"]) == ("ti_001", "metro", 100)
    assert cheapest["selling_price_cents"] == metro_regular["selling_price_cents"]
    assert cheapest["unit_price_pen"] == metro_regular["unit_price_pen"]
    effective_unit_price = cheapest["unit_price_pen"] * 100 / cheapest["selling_price_cents"]
    assert cheapest["gap_vs_cheapest_pct"] == 0.0
    previous_cheapest = next(
        r for r in rows
        if (r["trade_item_id"], r["retailer"]) == (regular_rows[0]["trade_item_id"], regular_rows[0]["retailer"])
    )
    assert previous_cheapest["gap_vs_cheapest_pct"] == round(
        (previous_cheapest["unit_price_pen"] - effective_unit_price) / effective_unit_price * 100, 2
    )
    assert client.get(path, params={"cards_held": "other"}).status_code == 422


@pytest.mark.parametrize(("card_program", "price_difference"), [("Tarjeta anterior", 0), ("Cencosud", 500)])
def test_equivalents_ignore_incompatible_card_offers(
    catalog_snapshot: Path, card_program: str, price_difference: int,
) -> None:
    with closing(sqlite3.connect(catalog_snapshot / "current" / "catalog.sqlite")) as con, con:
        con.execute(
            """
            UPDATE offers SET card_price_cents = 100, card_program = ?, selling_price_cents = selling_price_cents + ?
            WHERE trade_item_id = 'ti_001' AND retailer = 'metro'
            """,
            (card_program, price_difference),
        )
    response = _catalog_client(catalog_snapshot).get("/api/v1/products/ti_000/equivalents?cards_held=Cencosud")
    assert response.status_code == 200
    metro = next(r for r in response.json()["items"] if (r["trade_item_id"], r["retailer"]) == ("ti_001", "metro"))
    assert metro["card_program"] is None
    assert metro["effective_price_cents"] == metro["selling_price_cents"]


@pytest.fixture
def market_snapshot(catalog_snapshot: Path) -> Path:
    with closing(sqlite3.connect(catalog_snapshot / "current" / "catalog.sqlite")) as con, con:
        con.executescript(
            """
            UPDATE trade_items SET department_slug = 'ranking'
            WHERE trade_item_id IN ('ti_000', 'ti_001', 'ti_002', 'ti_004');
            UPDATE trade_items SET es_fmcg_core = 0 WHERE trade_item_id = 'ti_004';
            DELETE FROM offers
            WHERE retailer = 'tottus' AND trade_item_id IN ('ti_000', 'ti_001', 'ti_002', 'ti_004');
            UPDATE offers SET availability_status = 'out_of_stock'
            WHERE retailer = 'wong' AND trade_item_id = 'ti_001';
            UPDATE offers SET availability_status = 'listed_unknown'
            WHERE retailer = 'wong' AND trade_item_id = 'ti_002';
            UPDATE offers SET selling_price_cents = 1800 WHERE retailer = 'metro' AND trade_item_id = 'ti_001';
            UPDATE offers SET card_price_cents = 1100, card_program = 'Cencosud'
            WHERE retailer = 'metro' AND trade_item_id = 'ti_000';
            """
        )
    return catalog_snapshot


def test_ranking_compares_shared_basket_and_reports_coverage(market_snapshot: Path) -> None:
    client = _catalog_client(market_snapshot)
    resp = client.get("/api/v1/ranking/chains?department=ranking")
    assert resp.status_code == 200
    body = resp.json()
    assert (body["comparable_items"], body["shared_items"]) == (3, 2)
    assert [(r["retailer"], r["total_cents"], r["index_base_100"]) for r in body["items"]] == [
        ("plazavea", 3600, 100.0),
        ("metro", 4100, 113.89),
        ("wong", 4100, 113.89),
    ]
    assert [(r["covered_items"], r["coverage_pct"]) for r in body["items"]] == [(3, 100.0), (3, 100.0), (2, 66.67)]
    cards = client.get("/api/v1/ranking/chains?department=ranking&cards_held=Oh!&cards_held=Cencosud").json()
    assert (cards["items"][0]["retailer"], cards["items"][0]["total_cents"]) == ("metro", 3000)
    strict = client.get("/api/v1/ranking/chains?department=ranking&include_listed_unknown=false").json()
    assert strict["shared_items"] == 1
    assert strict["items"][0]["total_cents"] == 1500
    everything = client.get("/api/v1/ranking/chains?department=ranking&only_fmcg=false").json()
    assert (everything["comparable_items"], everything["shared_items"]) == (4, 3)
    assert client.get("/api/v1/ranking/chains?cards_held=other").status_code == 422


def test_ranking_handles_disjoint_coverage(market_snapshot: Path) -> None:
    with closing(sqlite3.connect(market_snapshot / "current" / "catalog.sqlite")) as con, con:
        con.execute(
            "UPDATE offers SET availability_status = 'out_of_stock' WHERE trade_item_id = 'ti_000' AND retailer = 'wong'"
        )
        con.execute(
            "UPDATE offers SET availability_status = 'out_of_stock' WHERE trade_item_id = 'ti_002' AND retailer = 'metro'"
        )
    empty = _catalog_client(market_snapshot).get("/api/v1/ranking/chains?department=ranking").json()
    assert empty["shared_items"] == 0
    assert {r["retailer"] for r in empty["items"]} == {"plazavea", "metro", "wong"}
    assert all(r["total_cents"] is None and r["index_base_100"] is None for r in empty["items"])


def test_ranking_places_null_totals_after_priced_chains(tmp_path: Path) -> None:
    state = CatalogSnapshotState("snapshot", "2026-12-12", tmp_path, "", "", 1, 1, (), ())
    with closing(sqlite3.connect(":memory:")) as con:
        con.row_factory = sqlite3.Row
        con.executescript(
            """
            CREATE TABLE trade_items (trade_item_id TEXT, es_fmcg_core INTEGER, n_retailers INTEGER);
            CREATE TABLE offers (trade_item_id TEXT, retailer TEXT, selling_price_cents INTEGER, availability_status TEXT);
            INSERT INTO trade_items VALUES ('ti_000', 1, 3);
            INSERT INTO offers VALUES
              ('ti_000', 'metro', NULL, 'in_stock'),
              ('ti_000', 'plazavea', 1200, 'in_stock'),
              ('ti_000', 'wong', 1500, 'in_stock');
            """
        )
        result = read_chain_ranking(con, state, None, [], True, True)
    assert [(row.retailer, row.total_cents, row.index_base_100) for row in result.items] == [
        ("plazavea", 1200, 100.0),
        ("wong", 1500, 125.0),
        ("metro", None, None),
    ]


def test_ranking_requires_two_eligible_chains_for_base_100(market_snapshot: Path) -> None:
    with closing(sqlite3.connect(market_snapshot / "current" / "catalog.sqlite")) as con, con:
        con.execute(
            """
            UPDATE offers SET availability_status = 'listed_unknown'
            WHERE retailer <> 'plazavea' AND trade_item_id IN ('ti_000', 'ti_001', 'ti_002')
            """
        )
    client = _catalog_client(market_snapshot)
    body = client.get("/api/v1/ranking/chains?department=ranking&include_listed_unknown=false").json()
    assert (body["comparable_items"], body["shared_items"]) == (3, 0)
    assert body["items"] == [{
        "retailer": "plazavea",
        "covered_items": 3,
        "coverage_pct": 100.0,
        "total_cents": None,
        "index_base_100": None,
    }]


def test_catalog_duel_counts_wins_and_uses_common_eligible_offers(market_snapshot: Path) -> None:
    client = _catalog_client(market_snapshot)
    path = "/api/v1/compare/plazavea/metro?department=ranking&top_n=1"
    resp = client.get(path)
    assert resp.status_code == 200
    body = resp.json()
    assert [body[key] for key in ("common_count", "left_wins_count", "right_wins_count", "ties_count")] == [3, 1, 1, 1]
    assert (body["left_total_cents"], body["right_total_cents"], body["winner"], body["diff_pct"]) == (
        5650, 5900, "left", 4.42
    )
    assert body["savings_pct"] == 4.24
    assert [r["trade_item_id"] for r in body["top_left_wins"]] == ["ti_000"]
    assert [r["trade_item_id"] for r in body["top_right_wins"]] == ["ti_001"]
    assert len(body["sample_rows"]) == 1
    assert body["sample_rows"][0]["slug"]
    assert client.get(f"{path}&cards_held=Cencosud").json()["winner"] == "right"
    expanded = client.get(f"{path}&only_fmcg=false").json()
    assert (expanded["common_count"], expanded["ties_count"]) == (4, 2)
    strict = client.get("/api/v1/compare/plazavea/wong?department=ranking&include_listed_unknown=false").json()
    assert strict["common_count"] == 1
    assert client.get("/api/v1/compare/metro/metro").status_code == 422
    assert client.get(f"{path}&top_n=51").status_code == 422
    empty = client.get("/api/v1/compare/metro/wong?department=absent").json()
    assert empty["common_count"] == empty["left_total_cents"] == empty["right_total_cents"] == 0
    assert empty["winner"] == "tie" and empty["diff_pct"] == 0.0
    assert empty["savings_pct"] == 0.0


def test_catalog_duel_sample_prioritizes_largest_difference(market_snapshot: Path) -> None:
    with closing(sqlite3.connect(market_snapshot / "current" / "catalog.sqlite")) as con, con:
        con.execute(
            "UPDATE offers SET selling_price_cents = 1000 WHERE retailer = 'metro' AND trade_item_id = 'ti_001'"
        )
    client = _catalog_client(market_snapshot)
    path = "/api/v1/compare/plazavea/metro?department=ranking"
    rows = client.get(f"{path}&top_n=3").json()["sample_rows"]
    assert [r["trade_item_id"] for r in rows] == ["ti_001", "ti_000", "ti_002"]
    assert [r["diff_cents"] for r in rows] == sorted((r["diff_cents"] for r in rows), reverse=True)
    assert client.get(f"{path}&top_n=1").json()["sample_rows"] == rows[:1]
