from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timedelta, UTC
import json
from pathlib import Path
import sqlite3
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from serving_exporter.config import ExporterConfig, QualityGateConfig
from serving_exporter.exporter import export_snapshot
from serving_exporter.gates import QualityGateError
from serving_exporter.typesense_sync import sync_typesense


def _write_synthetic_lakehouse(
    data_dir: Path,
    *,
    bad_card_ratio: float = 0.0,
) -> str:
    retailers = ("plazavea", "metro", "wong", "tottus")
    dts = [date(2026, 12, 1) + timedelta(days=i) for i in range(10)]
    target_dt = dts[-1].isoformat()

    # Build productos, fichas, dim_trade_item, bridge, comparison_group
    prod_rows = []
    fichas_rows = []
    ti_rows = []
    bridge_rows = []
    gtin_rows = []
    cg_rows = [
        {
            "comparison_group_id": "cg_1",
            "group_code": "arroz:blanco",
            "category_id": "arroz",
            "comparison_unit": "kg",
            "group_description": "Arroz blanco x kg",
            "rule_version": "v1",
        }
    ]
    bcg_rows = []

    n_items = 25
    for idx in range(n_items):
        tid = f"ti_{idx:03d}"
        # Force a canonical_name collision on idx 0 and 1 to test unique slug
        desc = "Arroz Costeño Extra 5kg" if idx in (0, 1) else f"Producto Prueba {idx:03d}"
        ti_rows.append(
            {
                "trade_item_id": tid,
                "brand": "COSTEÑO",
                "marca_madre": "COSTEÑO",
                "commercial_description": desc,
                "pack_units": 1,
                "presentation": "BOLSA",
                "product_type": "ARROZ",
                "variant": "EXTRA",
                "estado": "confirmado",
                "rule_version": "v1",
                "exact_key": tid,
                "combo": False,
                "al_peso": False,
                "contenido_total": 5000.0,
                "contenido_unidad_base": "g",
                "core_key": tid,
                "is_marketplace_only": False,
                "es_marca_propia": False,
            }
        )
        gtin_rows.append(
            {
                "gtin": f"7750000000{idx:03d}",
                "gtin_interno": False,
                "retailer_scope": "global",
                "trade_item_id": tid,
            }
        )
        if idx < 3:
            bcg_rows.append({"trade_item_id": tid, "comparison_group_id": "cg_1", "rule_version": "v1"})

        for r in retailers:
            sku = f"{r}_{idx:03d}"
            prod_rows.append(
                {
                    "retailer": r,
                    "sku_id": sku,
                    "product_id": sku,
                    "ean": f"7750000000{idx:03d}",
                    "raw_name": desc,
                    "brand": "COSTEÑO",
                    "category_path": "Abarrotes/Arroz",
                    "measurement_unit": "un",
                    "unit_multiplier": 1.0,
                    "product_url": f"https://{r}.example/{sku}",
                    "first_seen": dts[0],
                    "last_seen": dts[-1],
                    "gtin": f"7750000000{idx:03d}",
                    "gtin_interno": False,
                    "last_seller_id": "1",
                    "es_marketplace": False,
                    "departamento": "Abarrotes" if r != "tottus" else "Alimentos y bebidas",
                }
            )
            fichas_rows.append(
                {
                    "retailer": r,
                    "sku_id": sku,
                    "marca_norm": "COSTEÑO",
                    "combo": False,
                    "al_peso": False,
                    "unidades": 1,
                    "contenido_total": 5000.0,
                    "contenido_unidad_base": "g",
                    "medida_base": "kg",
                    "factor_base": 5.0,
                    "estado_ficha": "completo",
                    "clase_taxonomia": "fmcg_valido",
                    "es_fmcg_core": True,
                }
            )
            bridge_rows.append(
                {
                    "bridge_id": len(bridge_rows) + 1,
                    "retailer": r,
                    "market_id": r,
                    "sku_id": sku,
                    "trade_item_id": tid,
                    "match_method": "gtin",
                    "confidence_score": 1.0,
                    "match_status": "matched",
                    "rule_version": "v1",
                    "decision_id": "d1",
                    "sku_fingerprint": sku,
                    "is_store_duplicate": False,
                    "channel": "own",
                    "provisional_reason": None,
                    "valid_from": dts[0].isoformat(),
                }
            )

    (data_dir / "tablas" / "productos").mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(prod_rows), data_dir / "tablas" / "productos" / "2026-12.parquet")
    (data_dir / "tablas" / "fichas").mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(fichas_rows), data_dir / "tablas" / "fichas" / "fichas.parquet")
    id_dir = data_dir / "tablas" / "identidad"
    id_dir.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(ti_rows), id_dir / "dim_trade_item.parquet")
    pq.write_table(pa.Table.from_pylist(bridge_rows), id_dir / "bridge_sku_trade_item_vigente.parquet")
    pq.write_table(pa.Table.from_pylist(gtin_rows), id_dir / "trade_item_gtin.parquet")
    pq.write_table(pa.Table.from_pylist(cg_rows), id_dir / "dim_comparison_group.parquet")
    pq.write_table(pa.Table.from_pylist(bcg_rows), id_dir / "bridge_trade_item_comparison_group.parquet")

    # Precios for 10 days (RLE: price changes only on last day for idx 0)
    precios_dir = data_dir / "tablas" / "precios"
    precios_dir.mkdir(parents=True, exist_ok=True)
    total_offers = n_items * len(retailers)
    bad_card_limit = int(total_offers * bad_card_ratio)

    for d_i, d in enumerate(dts):
        p_rows = []
        offer_counter = 0
        for idx in range(n_items):
            for r in retailers:
                sp = 20.0 + idx * 0.5
                if d_i == len(dts) - 1 and idx == 0 and r == "plazavea":
                    sp = 15.0  # Real drop <= -5% vs 30d median
                card_p = None
                card_prog = None
                if d_i == len(dts) - 1 and offer_counter < bad_card_limit:
                    card_p = sp + 2.0  # Anomalous card_price >= selling_price
                    card_prog = "Cencosud"
                elif r == "metro" and idx == 2:
                    card_p = sp - 2.0
                    card_prog = "Cencosud"

                p_rows.append(
                    {
                        "dt": d,
                        "retailer": r,
                        "sku_id": f"{r}_{idx:03d}",
                        "seller_name": r,
                        "category_path": "Abarrotes/Arroz",
                        "list_price": sp + 3.0,
                        "selling_price": sp,
                        "card_price": card_p,
                        "card_program": card_prog,
                        "promociones": ["3x2"] if (r == "wong" and idx == 3) else [],
                        "seller_id": "1",
                        "es_marketplace": False,
                        "departamento": "Abarrotes" if r != "tottus" else "Alimentos y bebidas",
                    }
                )
                offer_counter += 1
        pq.write_table(pa.Table.from_pylist(p_rows), precios_dir / f"dt={d.isoformat()}.parquet")

    # Bronze for target_dt
    for r in retailers:
        b_dir = data_dir / "bronze" / f"dt={target_dt}" / f"retailer={r}"
        b_dir.mkdir(parents=True, exist_ok=True)
        b_rows = []
        for idx in range(n_items):
            sku = f"{r}_{idx:03d}"
            if r == "tottus":
                img = (
                    "https://e39a9f00db6c5bc097f9.ssl.cf1.rackcdn.com/bad.jpg"
                    if idx == 0
                    else f"https://media.falabella.com.pe/tottusPE/{41000000 + idx}_1/public"
                )
                avail = "listed_unknown"
            else:
                img = f"https://{r}.vteximg.com.br/arquivos/ids/{1000 + idx}/prod.jpg"
                avail = "in_stock"
            b_rows.append(
                {
                    "retailer": r,
                    "sku_id": sku,
                    "image_url": img,
                    "availability_status": avail,
                    "scraped_at": datetime.now(UTC),
                }
            )
        pq.write_table(pa.Table.from_pylist(b_rows), b_dir / "part-000.parquet")

    return target_dt


def _test_gates() -> QualityGateConfig:
    return QualityGateConfig(
        min_offers_per_retailer={"plazavea": 10, "metro": 10, "wong": 10, "tottus": 10},
        min_trade_items=20,
        min_comparable_2plus=15,
        min_history_rle_events=50,
        min_sanitized_sample=5,
        max_sanitized_rate=0.05,
    )


def test_export_snapshot_end_to_end_and_retention(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    out_dir = tmp_path / "serving"
    _write_synthetic_lakehouse(data_dir, bad_card_ratio=0.02)

    cfg = ExporterConfig(
        data_dir=data_dir,
        out_dir=out_dir,
        config_dir=Path("config"),
        retention_n=3,
        skip_typesense=True,
        gates=_test_gates(),
    )

    res = export_snapshot(cfg)
    assert res.manifest["quality_gates"]["passed"] is True
    assert res.manifest["sanitization"]["sanitized_card_prices"] == 2
    assert (out_dir / "current").is_symlink()
    assert not (out_dir / "current").readlink().is_absolute()

    # Verify immutable RO open & unique slugs
    cat_con = sqlite3.connect(f"file:{(out_dir / 'current' / 'catalog.sqlite').resolve()}?mode=ro&immutable=1", uri=True)
    try:
        slugs = [r[0] for r in cat_con.execute("SELECT slug FROM trade_items").fetchall()]
        assert len(slugs) == len(set(slugs)) == 25
        bad_cards = cat_con.execute(
            "SELECT COUNT(*) FROM offers WHERE card_price_cents IS NOT NULL AND card_price_cents >= selling_price_cents"
        ).fetchone()[0]
        assert bad_cards == 0
    finally:
        cat_con.close()

    # Publish 3 more snapshots -> retention_n=3 keeps 3
    for _ in range(3):
        export_snapshot(cfg)
    releases = [p for p in (out_dir / "releases").iterdir() if p.is_dir()]
    assert len(releases) == 3


def test_export_aborts_when_sanitized_rate_exceeds_5pct(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    out_dir = tmp_path / "serving"
    _write_synthetic_lakehouse(data_dir, bad_card_ratio=0.10)

    cfg = ExporterConfig(
        data_dir=data_dir,
        out_dir=out_dir,
        config_dir=Path("config"),
        skip_typesense=True,
        gates=_test_gates(),
    )
    with pytest.raises(QualityGateError, match="G6_PRICE_SANITY"):
        export_snapshot(cfg)
    assert not (out_dir / "current").exists()


def test_typesense_sync_mocked(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    out_dir = tmp_path / "serving"
    _write_synthetic_lakehouse(data_dir)
    cfg = ExporterConfig(
        data_dir=data_dir,
        out_dir=out_dir,
        config_dir=Path("config"),
        skip_typesense=True,
        gates=_test_gates(),
    )
    res = export_snapshot(cfg)

    calls: list[tuple[str, str]] = []
    facets: dict[str, dict] = {}
    docs: dict[str, dict] = {}

    def fake_req(base_url, api_key, method, path, body=None, content_type="application/json"):
        calls.append((method, path))
        if method == "POST" and path == "/collections":
            facets.update({field["name"]: field for field in json.loads(body)["fields"] if field.get("facet")})
        if method == "POST" and "/documents/import" in path:
            for line in body.splitlines():
                doc = json.loads(line)
                docs[doc["trade_item_id"]] = doc
        if method == "GET" and path == "/collections":
            return 200, json.dumps([{"name": "trade_items_old"}])
        return 200, "{}"

    with patch("serving_exporter.typesense_sync._ts_request", side_effect=fake_req):
        ts_res = sync_typesense(
            res.release_dir / "catalog.sqlite",
            Path("config/search/sinonimos_pe.json"),
            typesense_url="http://localhost:8108",
            api_key="test",
            snapshot_id=res.snapshot_id,
        )
    assert ts_res["docs_indexed"] == 25
    assert any(m == "PUT" and p == "/aliases/trade_items_current" for m, p in calls)
    assert facets["card_programs"]["type"] == "string[]"
    assert facets["has_fake_discount"]["type"] == "bool"
    assert docs["ti_002"]["card_programs"] == ["Cencosud"]
    assert docs["ti_002"]["has_fake_discount"] is False
    assert docs["ti_000"]["card_programs"] == []


def test_export_comparison_group_uses_available_unique_offers_and_raw_name(tmp_path: Path) -> None:
    data_dir, out_dir = tmp_path / "data", tmp_path / "serving"
    target_dt = _write_synthetic_lakehouse(data_dir)
    tablas = data_dir / "tablas"
    bronze = data_dir / "bronze" / f"dt={target_dt}"
    suspect_sku = "metro_002_duplicate"
    copies = (
        (tablas / "identidad" / "bridge_sku_trade_item_vigente.parquet", {"bridge_id": 101}),
        (tablas / "productos" / "2026-12.parquet", {}),
        (tablas / "fichas" / "fichas.parquet", {}),
        (tablas / "precios" / f"dt={target_dt}.parquet", {"selling_price": 10.0, "card_price": 8.0}),
        (bronze / "retailer=metro" / "part-000.parquet", {"availability_status": "listed_unknown"}),
    )
    for path, overrides in copies:
        table = pq.ParquetFile(path).read()
        rows = table.to_pylist()
        if path.parent.name == "precios":
            next(r for r in rows if r["sku_id"] == "wong_002")["list_price"] = 60.0
        original = next(r for r in rows if r["sku_id"] == "metro_002")
        rows.append({**original, **overrides, "sku_id": suspect_sku})
        pq.write_table(pa.Table.from_pylist(rows, schema=table.schema), path)

    for path, key, value, changes in (
        (bronze / "retailer=plazavea" / "part-000.parquet", "sku_id", "plazavea_000",
         {"availability_status": "out_of_stock"}),
        (tablas / "identidad" / "dim_trade_item.parquet", "trade_item_id", "ti_002",
         {"commercial_description": None}),
    ):
        table = pq.ParquetFile(path).read()
        rows = table.to_pylist()
        next(r for r in rows if r[key] == value).update(changes)
        pq.write_table(pa.Table.from_pylist(rows, schema=table.schema), path)

    res = export_snapshot(
        ExporterConfig(
            data_dir=data_dir, out_dir=out_dir, config_dir=Path("config"), skip_typesense=True, gates=_test_gates()
        )
    )
    with closing(sqlite3.connect(res.release_dir / "catalog.sqlite")) as con:
        selected = con.execute(
            """SELECT canonical_name, selling_price_cents, availability_status
               FROM comparison_group_items WHERE trade_item_id = 'ti_002' AND retailer = 'metro'"""
        ).fetchall()
        assert selected == [("Producto Prueba 002", 2100, "in_stock")]
        assert con.execute(
            "SELECT MIN(unit_price_pen), SUM(availability_status = 'out_of_stock') FROM comparison_group_items"
        ).fetchone() == (4.0, 0)
        assert con.execute("SELECT min_unit_price_pen FROM comparison_groups").fetchone() == (4.0,)
        cards, fake = con.execute(
            "SELECT card_programs, has_fake_discount FROM trade_items WHERE trade_item_id = 'ti_002'"
        ).fetchone()
        assert json.loads(cards) == ["Cencosud"]
        assert fake == 1
        assert con.execute(
            """SELECT sku_id, selling_price_cents, availability_status
               FROM offers WHERE trade_item_id = 'ti_002' AND retailer = 'metro'"""
        ).fetchone() == ("metro_002", 2100, "in_stock")
    with closing(sqlite3.connect(res.release_dir / "basket.sqlite")) as con:
        assert con.execute(
            """SELECT sku_id, selling_price_cents, availability_status
               FROM basket_offers WHERE trade_item_id = 'ti_002' AND retailer = 'metro'"""
        ).fetchone() == ("metro_002", 2100, "in_stock")


def test_export_missing_data_dir_raises_clear_error(tmp_path: Path) -> None:
    cfg = ExporterConfig(
        data_dir=tmp_path / "nonexistent_data",
        out_dir=tmp_path / "serving",
        config_dir=Path("config"),
        skip_typesense=True,
        gates=_test_gates(),
    )
    with pytest.raises(FileNotFoundError, match="Missing precios directory"):
        export_snapshot(cfg)


def test_export_normalizes_tottus_urls_and_isolates_suspect_n2(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    out_dir = tmp_path / "serving"
    _write_synthetic_lakehouse(data_dir)

    # Inject a Falabella-style Tottus URL and a suspect N2 offer with 3x price divergence on ti_004
    prod_path = data_dir / "tablas" / "productos" / "2026-12.parquet"
    prod_tbl = pq.read_table(prod_path).to_pylist()
    for row in prod_tbl:
        if row["retailer"] == "tottus":
            row["product_url"] = (
                f"https://tottus.falabella.com.pe/tottus-pe/product/990001/{row['sku_id']}-slug?exp=tottus"
            )
    pq.write_table(pa.Table.from_pylist(prod_tbl), prod_path)

    bridge_path = data_dir / "tablas" / "identidad" / "bridge_sku_trade_item_vigente.parquet"
    bridge_tbl = pq.read_table(bridge_path).to_pylist()
    for row in bridge_tbl:
        if row["trade_item_id"] == "ti_004":
            row["match_method"] = "N2" if row["retailer"] == "tottus" else "N1"
    pq.write_table(pa.Table.from_pylist(bridge_tbl), bridge_path)

    precios_files = sorted((data_dir / "tablas" / "precios").glob("dt=*.parquet"))
    last_p = pq.read_table(precios_files[-1]).to_pylist()
    for row in last_p:
        if row["sku_id"] == "tottus_004":
            row["selling_price"] = 99.0  # > 3x vs N1 ~22.0
    pq.write_table(pa.Table.from_pylist(last_p), precios_files[-1])

    res = export_snapshot(
        ExporterConfig(
            data_dir=data_dir,
            out_dir=out_dir,
            config_dir=Path("config"),
            skip_typesense=True,
            gates=_test_gates(),
        )
    )
    assert res.manifest["sanitization"]["isolated_suspect_n2_offers"] == 1

    cat_con = sqlite3.connect(
        f"file:{(out_dir / 'current' / 'catalog.sqlite').resolve()}?mode=ro&immutable=1",
        uri=True,
    )
    try:
        t_url = cat_con.execute(
            "SELECT product_url FROM offers WHERE retailer='tottus' AND sku_id='tottus_000'"
        ).fetchone()[0]
        assert t_url == "https://www.tottus.com.pe/tottus-pe/articulo/990001/tottus_000-slug/tottus_000"

        iso_row = cat_con.execute(
            "SELECT n_retailers FROM trade_items WHERE trade_item_id='ti_004'"
        ).fetchone()
        assert iso_row[0] == 3
        iso_child = cat_con.execute(
            "SELECT trade_item_id FROM trade_items WHERE trade_item_id='ti_004:unmatched:tottus:tottus_004'"
        ).fetchone()
        assert iso_child is not None
    finally:
        cat_con.close()
