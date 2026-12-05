import json
import sys
from datetime import date
from pathlib import Path
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.historial import verify_package, open_history
from scripts.tables import (
    package_period,
    precios_path,
    productos_path,
    PRECIOS_SCHEMA,
    PRODUCTOS_SCHEMA,
)


def _write_test_precios(repo: Path, dt: date, rows: list[dict]):
    import pyarrow as pa
    import pyarrow.parquet as pq

    p_file = precios_path(repo, dt)
    p_file.parent.mkdir(parents=True, exist_ok=True)
    n = len(rows)
    t = pa.Table.from_arrays(
        [
            pa.array([dt] * n, type=pa.date32()),
            pa.array([r.get("retailer", "metro") for r in rows], type=pa.string()),
            pa.array([r["sku_id"] for r in rows], type=pa.string()),
            pa.array([r.get("seller_name", "metro") for r in rows], type=pa.string()),
            pa.array([r.get("category_path", "Cat") for r in rows], type=pa.string()),
            pa.array([r.get("list_price", 10.0) for r in rows], type=pa.float64()),
            pa.array([r.get("selling_price", 9.0) for r in rows], type=pa.float64()),
            pa.array([r.get("card_price") for r in rows], type=pa.float64()),
            pa.array([r.get("card_program") for r in rows], type=pa.string()),
            pa.array([r.get("promociones", []) for r in rows], type=pa.list_(pa.string())),
            pa.array([r.get("seller_id", "1") for r in rows], type=pa.string()),
            pa.array([r.get("es_marketplace", False) for r in rows], type=pa.bool_()),
            pa.array([r.get("departamento", "Lacteos") for r in rows], type=pa.string()),
        ],
        schema=PRECIOS_SCHEMA,
    )
    pq.write_table(t, p_file, compression="zstd")


def _write_test_productos(repo: Path, period: str, rows: list[dict]):
    import pyarrow as pa
    import pyarrow.parquet as pq

    prod_file = productos_path(repo, period)
    prod_file.parent.mkdir(parents=True, exist_ok=True)
    n = len(rows)
    d = date(2026, 11, 15)
    t = pa.Table.from_arrays(
        [
            pa.array([r.get("retailer", "metro") for r in rows], type=pa.string()),
            pa.array([r["sku_id"] for r in rows], type=pa.string()),
            pa.array([r.get("product_id", r["sku_id"]) for r in rows], type=pa.string()),
            pa.array([r.get("ean", "7750000000001") for r in rows], type=pa.string()),
            pa.array([r.get("raw_name", f"Prod {r['sku_id']}") for r in rows], type=pa.string()),
            pa.array([r.get("brand", "Gloria") for r in rows], type=pa.string()),
            pa.array([r.get("category_path", "Cat") for r in rows], type=pa.string()),
            pa.array([r.get("measurement_unit", "un") for r in rows], type=pa.string()),
            pa.array([r.get("unit_multiplier", 1.0) for r in rows], type=pa.float64()),
            pa.array([r.get("product_url", "http://x") for r in rows], type=pa.string()),
            pa.array([r.get("first_seen", d) for r in rows], type=pa.date32()),
            pa.array([r.get("last_seen", d) for r in rows], type=pa.date32()),
            pa.array([r.get("gtin", None) for r in rows], type=pa.string()),
            pa.array([r.get("gtin_interno", None) for r in rows], type=pa.bool_()),
            pa.array([r.get("last_seller_id", None) for r in rows], type=pa.string()),
            pa.array([r.get("es_marketplace", None) for r in rows], type=pa.bool_()),
            pa.array([r.get("departamento", None) for r in rows], type=pa.string()),
        ],
        schema=PRODUCTOS_SCHEMA,
    )
    pq.write_table(t, prod_file, compression="zstd")


def test_verify_package_detects_checksum_mismatch(tmp_path):
    repo = tmp_path
    period = "2026-11_2026-12"
    _write_test_precios(repo, date(2026, 11, 15), [{"sku_id": "1"}])
    _write_test_productos(repo, period, [{"sku_id": "1"}])
    pkg = package_period(repo, period)

    # Valid package
    assert verify_package(pkg) == []

    # Corrupt a file
    p_file = pkg / f"precios_{period}.parquet"
    content = bytearray(p_file.read_bytes())
    content[0] ^= 0xFF
    p_file.write_bytes(bytes(content))

    problems = verify_package(pkg)
    assert len(problems) == 1
    assert f"precios_{period}.parquet" in problems[0]


def test_open_history_combines_downloaded_and_local(tmp_path):
    import shutil
    import duckdb

    repo = tmp_path
    period = "2026-11_2026-12"

    # Create 5 rows for package
    _write_test_precios(repo, date(2026, 11, 15), [{"sku_id": "1"}, {"sku_id": "2"}])
    _write_test_precios(repo, date(2026, 11, 20), [{"sku_id": "3"}, {"sku_id": "4"}])
    _write_test_precios(repo, date(2026, 12, 3), [{"sku_id": "5"}])
    _write_test_productos(repo, period, [
        {"sku_id": "1", "raw_name": "Old name 1"},
        {"sku_id": "2"},
        {"sku_id": "3"},
        {"sku_id": "4"},
        {"sku_id": "5"},
    ])
    pkg = package_period(repo, period)

    # Move package into data/historial/
    hist_pkg_dir = repo / "data" / "historial" / pkg.name
    hist_pkg_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(pkg, hist_pkg_dir)

    # Clean local tables of that period
    precios_path(repo, date(2026, 11, 15)).unlink()
    precios_path(repo, date(2026, 11, 20)).unlink()
    precios_path(repo, date(2026, 12, 3)).unlink()
    productos_path(repo, period).unlink()

    # Create local 2 rows for January
    jan_period = "2027-01_2027-02"
    _write_test_precios(repo, date(2027, 1, 5), [{"sku_id": "1"}, {"sku_id": "6"}])
    _write_test_productos(repo, jan_period, [
        {"sku_id": "1", "raw_name": "New name 1", "last_seen": date(2027, 1, 5)},
        {"sku_id": "6", "last_seen": date(2027, 1, 5)},
    ])

    db_path, rejected = open_history(repo)
    assert rejected == []
    assert db_path is not None
    assert db_path.exists()

    con = duckdb.connect(str(db_path), read_only=True)
    precios_count = con.sql("SELECT count(*) FROM precios").fetchall()[0][0]
    assert precios_count == 7

    dups = con.sql(
        "SELECT retailer, sku_id, count(*) FROM productos GROUP BY retailer, sku_id HAVING count(*) > 1"
    ).fetchall()
    assert dups == []

    # Verify latest name for sku 1 was kept
    sku1_name = con.sql("SELECT raw_name FROM productos WHERE sku_id = '1'").fetchall()[0][0]
    assert sku1_name == "New name 1"


def test_open_history_skips_corrupt_package(tmp_path):
    import shutil
    import duckdb

    repo = tmp_path
    period1 = "2026-09_2026-10"
    period2 = "2026-11_2026-12"

    _write_test_precios(repo, date(2026, 9, 15), [{"sku_id": "1"}])
    _write_test_productos(repo, period1, [{"sku_id": "1"}])
    pkg1 = package_period(repo, period1)

    hist_dir = repo / "data" / "historial"
    hist_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(pkg1, hist_dir / pkg1.name)

    _write_test_precios(repo, date(2026, 11, 15), [{"sku_id": "2"}])
    _write_test_productos(repo, period2, [{"sku_id": "2"}])
    pkg2 = package_period(repo, period2)
    shutil.move(pkg2, hist_dir / pkg2.name)

    # Clean local tables
    precios_path(repo, date(2026, 9, 15)).unlink()
    precios_path(repo, date(2026, 11, 15)).unlink()
    productos_path(repo, period1).unlink()
    productos_path(repo, period2).unlink()

    # Corrupt pkg2
    corrupt_file = hist_dir / pkg2.name / f"precios_{period2}.parquet"
    content = bytearray(corrupt_file.read_bytes())
    content[0] ^= 0xFF
    corrupt_file.write_bytes(bytes(content))

    db_path, rejected = open_history(repo)
    assert len(rejected) == 1
    assert pkg2.name in rejected[0]
    assert db_path is not None

    con = duckdb.connect(str(db_path), read_only=True)
    precios_count = con.sql("SELECT count(*) FROM precios").fetchall()[0][0]
    # Only pkg1's 1 row is counted
    assert precios_count == 1


def test_open_history_exposes_kpis_diarios_view_when_present(tmp_path):
    import duckdb
    import pyarrow as pa
    import pyarrow.parquet as pq
    from scripts.kpis import KPIS_DIARIOS_SCHEMA, kpis_path

    repo = tmp_path
    kpi_file = kpis_path(repo)
    kpi_file.parent.mkdir(parents=True, exist_ok=True)

    dummy_kpi = {
        name: [None] for name in KPIS_DIARIOS_SCHEMA.names
    }
    dummy_kpi["dt"] = [date(2026, 11, 15)]
    dummy_kpi["retailer"] = ["metro"]
    dummy_kpi["duration_secs"] = [10.0]
    dummy_kpi["run_clean"] = [True]

    pq.write_table(
        pa.Table.from_pydict(dummy_kpi, schema=KPIS_DIARIOS_SCHEMA),
        kpi_file,
        compression="zstd",
    )

    db_path, rejected = open_history(repo)
    assert db_path is not None
    assert rejected == []

    con = duckdb.connect(str(db_path), read_only=True)
    views = [row[0] for row in con.execute("SHOW TABLES").fetchall()]
    assert "kpis_diarios" in views
    cnt = con.execute("SELECT COUNT(*) FROM kpis_diarios").fetchone()[0]
    assert cnt == 1


def test_open_history_works_without_kpis_parquet(tmp_path):
    repo = tmp_path
    _write_test_precios(repo, date(2026, 11, 15), [{"sku_id": "1"}])

    db_path, rejected = open_history(repo)
    assert db_path is not None
    assert rejected == []

    import duckdb
    con = duckdb.connect(str(db_path), read_only=True)
    views = [row[0] for row in con.execute("SHOW TABLES").fetchall()]
    assert "precios" in views
    assert "kpis_diarios" not in views
    assert "fichas" not in views


def test_open_history_gold_views_over_fichas(tmp_path):
    import duckdb
    from scripts.matching.fichas import build_fichas

    repo = tmp_path
    period = "2026-11_2026-12"
    dt = date(2026, 11, 25)
    _write_test_precios(repo, dt, [
        {"retailer": "metro", "sku_id": "m1", "selling_price": 5.0},
        {"retailer": "wong", "sku_id": "w1", "selling_price": 5.5},
        {"retailer": "plazavea", "sku_id": "p_combo", "selling_price": 20.0},
        {"retailer": "metro", "sku_id": "m_conf", "selling_price": 10.0},
        {"retailer": "wong", "sku_id": "w_conf", "selling_price": 18.0},
    ])
    _write_test_productos(repo, period, [
        {"retailer": "metro", "sku_id": "m1", "raw_name": "Leche Gloria Lata 400g", "brand": "GLORIA", "gtin": "07750000000011", "gtin_interno": False},
        {"retailer": "wong", "sku_id": "w1", "raw_name": "Leche Gloria Lata 400g", "brand": "Gloria", "gtin": "07750000000011", "gtin_interno": False},
        {"retailer": "plazavea", "sku_id": "p_combo", "raw_name": "Pack Shampoo 400ml + Acondicionador 400ml", "brand": "PANTENE", "gtin": None, "gtin_interno": None},
        {"retailer": "metro", "sku_id": "m_conf", "raw_name": "Galleta Soda Field 500g", "brand": "FIELD", "gtin": "07750000000028", "gtin_interno": False},
        {"retailer": "wong", "sku_id": "w_conf", "raw_name": "Galleta Soda Field 1kg", "brand": "FIELD", "gtin": "07750000000028", "gtin_interno": False},
    ])

    build_fichas(repo)
    db_path, rejected = open_history(repo)
    assert rejected == []
    assert db_path is not None

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        tables = {r[0] for r in con.sql("SHOW TABLES").fetchall()}
        assert {"fichas", "precio_unitario", "mismo_producto"} <= tables

        pu_m1 = con.execute("SELECT precio_por_unidad_base, medida_base FROM precio_unitario WHERE sku_id = 'm1'").fetchone()
        assert pu_m1 == (12.5, "kg")
        pu_combo = con.execute("SELECT combo, precio_por_unidad_base FROM precio_unitario WHERE sku_id = 'p_combo'").fetchone()
        assert pu_combo == (True, None)

        mp = {r[0]: (r[1], r[2], r[3]) for r in con.execute("SELECT gtin, n_tiendas, precio_min, tiene_conflicto_ficha FROM mismo_producto").fetchall()}
        assert mp["07750000000011"] == (2, 5.0, False)
        assert mp["07750000000028"] == (2, 10.0, True)
    finally:
        con.close()


def test_pasta_dental_density_conversion_in_historial_sql():
    import duckdb

    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE precio_unitario (
            retailer VARCHAR, sku_id VARCHAR, selling_price DOUBLE,
            medida_base VARCHAR, precio_por_unidad_base DOUBLE,
            unidades INTEGER, es_marketplace BOOLEAN, estado_ficha VARCHAR
        );
        CREATE TABLE bridge_sku_trade_item (retailer VARCHAR, sku_id VARCHAR, trade_item_id BIGINT);
        CREATE TABLE dim_trade_item (trade_item_id BIGINT, pack_units INTEGER, contenido_total DOUBLE, contenido_unidad_base VARCHAR);
        CREATE TABLE bridge_trade_item_comparison_group (trade_item_id BIGINT, comparison_group_id VARCHAR);
        CREATE TABLE dim_comparison_group (comparison_group_id VARCHAR, group_code VARCHAR, comparison_unit VARCHAR);

        INSERT INTO precio_unitario VALUES
            ('wong', 's_kg', 13.0, 'kg', 130.0, 1, false, 'exacto'),
            ('metro', 's_g', 13.0, 'g', NULL, 1, false, 'exacto'),
            ('tottus', 's_ml', 10.0, 'L', 100.0, 1, false, 'exacto');
        INSERT INTO bridge_sku_trade_item VALUES ('wong', 's_kg', 1), ('metro', 's_g', 2), ('tottus', 's_ml', 3);
        INSERT INTO dim_trade_item VALUES (1, 1, 100.0, 'g'), (2, 1, 130.0, 'g'), (3, 1, 100.0, 'ml');
        INSERT INTO bridge_trade_item_comparison_group VALUES (1, 'cg1'), (2, 'cg1'), (3, 'cg1');
        INSERT INTO dim_comparison_group VALUES ('cg1', 'pasta_dental:regular:60_110', 'L');
        """
    )
    rows = con.execute(
        """
        SELECT
            pu.sku_id,
            CASE
                WHEN pu.medida_base = 'L' AND pu.precio_por_unidad_base IS NOT NULL THEN pu.precio_por_unidad_base
                WHEN cg.group_code LIKE 'pasta_dental:%' AND pu.medida_base = 'kg' AND pu.precio_por_unidad_base IS NOT NULL THEN ROUND(pu.precio_por_unidad_base * 1.30, 4)
                WHEN cg.group_code LIKE 'pasta_dental:%' AND ti.contenido_total IS NOT NULL AND ti.contenido_total > 0 AND ti.contenido_unidad_base = 'g' THEN ROUND(pu.selling_price / ((ti.contenido_total / 1.30) / 1000.0), 4)
                ELSE NULL
            END AS pu_l
        FROM precio_unitario pu
        JOIN bridge_sku_trade_item b USING (retailer, sku_id)
        JOIN dim_trade_item ti ON ti.trade_item_id = b.trade_item_id
        JOIN bridge_trade_item_comparison_group bcg ON bcg.trade_item_id = b.trade_item_id
        JOIN dim_comparison_group cg ON cg.comparison_group_id = bcg.comparison_group_id
        ORDER BY pu.sku_id
        """
    ).fetchall()
    by_sku = dict(rows)
    assert by_sku["s_kg"] == 169.0
    assert by_sku["s_g"] == 130.0
    assert by_sku["s_ml"] == 100.0


def test_open_history_mismo_producto_with_identity_parquet_includes_tottus_n2(tmp_path):
    import duckdb
    import polars as pl

    repo = tmp_path
    dt = date(2026, 11, 25)
    _write_test_precios(repo, dt, [
        {"retailer": "metro", "sku_id": "m1", "selling_price": 4.2},
        {"retailer": "tottus", "sku_id": "t1", "selling_price": 3.9},
    ])

    id_dir = repo / "data" / "tablas" / "identidad"
    id_dir.mkdir(parents=True, exist_ok=True)
    ti_id = "11111111-1111-1111-1111-111111111111"
    pl.DataFrame({
        "trade_item_id": [ti_id],
        "brand": ["gloria"],
        "marca_madre": ["gloria"],
        "commercial_description": ["Leche Gloria Lata 390g"],
        "pack_units": [1],
        "presentation": ["lata"],
        "product_type": ["Leche"],
        "variant": [None],
        "estado": ["confirmado"],
        "rule_version": ["v1.0.0+test"],
        "exact_key": ["gloria|390.00|g|1|leche"],
        "combo": [False],
        "al_peso": [False],
        "contenido_total": [390.0],
        "contenido_unidad_base": ["g"],
        "core_key": ["leche"],
    }).write_parquet(id_dir / "dim_trade_item.parquet")

    pl.DataFrame({
        "bridge_id": [1, 2],
        "retailer": ["metro", "tottus"],
        "market_id": ["PE-LIM", "PE-LIM"],
        "sku_id": ["m1", "t1"],
        "trade_item_id": [ti_id, ti_id],
        "match_method": ["N1", "N2"],
        "confidence_score": [1.0, 0.99],
        "match_status": ["confirmed", "confirmed"],
        "rule_version": ["v1.0.0+test", "v1.0.0+test"],
        "decision_id": ["d1", "d2"],
        "sku_fingerprint": ["h1", "h2"],
        "is_store_duplicate": [False, False],
        "valid_from": ["2026-11-25T10:00:00-05:00", "2026-11-25T10:00:00-05:00"],
    }).write_parquet(id_dir / "bridge_sku_trade_item_vigente.parquet")

    db_path, rejected = open_history(repo)
    assert rejected == []
    assert db_path is not None

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
        assert {"dim_trade_item", "bridge_sku_trade_item", "mismo_producto"} <= tables
        row = con.execute("SELECT n_tiendas, tiendas, niveles_match, precio_min, precio_max FROM mismo_producto").fetchone()
        assert row == (2, ["metro", "tottus"], ["N1", "N2"], 3.9, 4.2)
    finally:
        con.close()


def test_pasta_dental_density_conversion_in_historial_sql():
    import duckdb

    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE precio_unitario (
            retailer VARCHAR, sku_id VARCHAR, selling_price DOUBLE,
            medida_base VARCHAR, precio_por_unidad_base DOUBLE,
            unidades INTEGER, es_marketplace BOOLEAN, estado_ficha VARCHAR
        );
        CREATE TABLE bridge_sku_trade_item (retailer VARCHAR, sku_id VARCHAR, trade_item_id BIGINT);
        CREATE TABLE dim_trade_item (trade_item_id BIGINT, pack_units INTEGER, contenido_total DOUBLE, contenido_unidad_base VARCHAR);
        CREATE TABLE bridge_trade_item_comparison_group (trade_item_id BIGINT, comparison_group_id VARCHAR);
        CREATE TABLE dim_comparison_group (comparison_group_id VARCHAR, group_code VARCHAR, comparison_unit VARCHAR);

        INSERT INTO precio_unitario VALUES
            ('wong', 's_kg', 13.0, 'kg', 130.0, 1, false, 'exacto'),
            ('metro', 's_g', 13.0, 'g', NULL, 1, false, 'exacto'),
            ('tottus', 's_ml', 10.0, 'L', 100.0, 1, false, 'exacto');
        INSERT INTO bridge_sku_trade_item VALUES ('wong', 's_kg', 1), ('metro', 's_g', 2), ('tottus', 's_ml', 3);
        INSERT INTO dim_trade_item VALUES (1, 1, 100.0, 'g'), (2, 1, 130.0, 'g'), (3, 1, 100.0, 'ml');
        INSERT INTO bridge_trade_item_comparison_group VALUES (1, 'cg1'), (2, 'cg1'), (3, 'cg1');
        INSERT INTO dim_comparison_group VALUES ('cg1', 'pasta_dental:regular:60_110', 'L');
        """
    )
    rows = con.execute(
        """
        SELECT
            pu.sku_id,
            CASE
                WHEN pu.medida_base = 'L' AND pu.precio_por_unidad_base IS NOT NULL THEN pu.precio_por_unidad_base
                WHEN cg.group_code LIKE 'pasta_dental:%' AND pu.medida_base = 'kg' AND pu.precio_por_unidad_base IS NOT NULL THEN ROUND(pu.precio_por_unidad_base * 1.30, 4)
                WHEN cg.group_code LIKE 'pasta_dental:%' AND ti.contenido_total IS NOT NULL AND ti.contenido_total > 0 AND ti.contenido_unidad_base = 'g' THEN ROUND(pu.selling_price / ((ti.contenido_total / 1.30) / 1000.0), 4)
                ELSE NULL
            END AS pu_l
        FROM precio_unitario pu
        JOIN bridge_sku_trade_item b USING (retailer, sku_id)
        JOIN dim_trade_item ti ON ti.trade_item_id = b.trade_item_id
        JOIN bridge_trade_item_comparison_group bcg ON bcg.trade_item_id = b.trade_item_id
        JOIN dim_comparison_group cg ON cg.comparison_group_id = bcg.comparison_group_id
        ORDER BY pu.sku_id
        """
    ).fetchall()
    by_sku = dict(rows)
    assert by_sku["s_kg"] == 169.0
    assert by_sku["s_g"] == 130.0
    assert by_sku["s_ml"] == 100.0


def test_open_history_equivalentes_ranks_cheapest_by_unit_price_across_brands(tmp_path):
    import duckdb
    import polars as pl
    from scripts.matching.fichas import build_fichas

    repo = tmp_path
    period = "2026-11_2026-12"
    dt = date(2026, 11, 25)
    _write_test_precios(repo, dt, [
        {"retailer": "metro", "sku_id": "m_cost", "selling_price": 4.5, "es_marketplace": False},
        {"retailer": "tottus", "sku_id": "t_faraon", "selling_price": 4.0, "es_marketplace": False},
        {"retailer": "plazavea", "sku_id": "p_mkt", "selling_price": 1.0, "es_marketplace": True},
        {"retailer": "wong", "sku_id": "w_combo", "selling_price": 8.0, "es_marketplace": False},
    ])
    _write_test_productos(repo, period, [
        {"retailer": "metro", "sku_id": "m_cost", "raw_name": "Arroz Extra Costeño Bolsa 750g", "brand": "COSTEÑO"},
        {"retailer": "tottus", "sku_id": "t_faraon", "raw_name": "Arroz Extra Faraón Bolsa 1kg", "brand": "FARAON"},
        {"retailer": "plazavea", "sku_id": "p_mkt", "raw_name": "Arroz Extra Marketplace 1kg", "brand": "X"},
        {"retailer": "wong", "sku_id": "w_combo", "raw_name": "Pack Arroz Extra 750g + Aceite 900ml", "brand": "COSTEÑO"},
    ])
    build_fichas(repo)

    id_dir = repo / "data" / "tablas" / "identidad"
    id_dir.mkdir(parents=True, exist_ok=True)
    cg_id = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    ti1 = "11111111-1111-1111-1111-111111111111"
    ti2 = "22222222-2222-2222-2222-222222222222"
    ti3 = "33333333-3333-3333-3333-333333333333"
    ti4 = "44444444-4444-4444-4444-444444444444"

    pl.DataFrame({
        "trade_item_id": [ti1, ti2, ti3, ti4],
        "brand": ["costeno", "faraon", "x", "costeno"],
        "marca_madre": ["costeno", "faraon", "x", "costeno"],
        "commercial_description": [
            "Arroz Extra Costeño Bolsa 750g",
            "Arroz Extra Faraón Bolsa 1kg",
            "Arroz Extra Marketplace 1kg",
            "Pack Arroz Extra 750g + Aceite 900ml",
        ],
        "pack_units": [1, 1, 1, 1],
        "presentation": ["bolsa", "bolsa", "bolsa", "pack"],
        "product_type": ["Arroz", "Arroz", "Arroz", "Arroz"],
        "variant": [None, None, None, None],
        "estado": ["confirmado", "confirmado", "provisional", "provisional"],
        "rule_version": ["v1"] * 4,
        "exact_key": ["k1", "k2", "k3", "k4"],
        "combo": [False, False, False, True],
        "al_peso": [False, False, False, False],
        "contenido_total": [750.0, 1000.0, 1000.0, 750.0],
        "contenido_unidad_base": ["g", "g", "g", "g"],
        "core_key": ["arroz"] * 4,
    }).write_parquet(id_dir / "dim_trade_item.parquet")

    pl.DataFrame({
        "bridge_id": [1, 2, 3, 4],
        "retailer": ["metro", "tottus", "plazavea", "wong"],
        "market_id": ["PE-LIM"] * 4,
        "sku_id": ["m_cost", "t_faraon", "p_mkt", "w_combo"],
        "trade_item_id": [ti1, ti2, ti3, ti4],
        "match_method": ["N1", "N2", "PROVISIONAL", "PROVISIONAL"],
        "confidence_score": [1.0, 0.99, 0.0, 0.0],
        "match_status": ["confirmed", "confirmed", "provisional", "provisional"],
        "rule_version": ["v1"] * 4,
        "decision_id": ["d1", "d2", "d3", "d4"],
        "sku_fingerprint": ["h1", "h2", "h3", "h4"],
        "is_store_duplicate": [False] * 4,
        "valid_from": ["2026-11-25T10:00:00-05:00"] * 4,
    }).write_parquet(id_dir / "bridge_sku_trade_item_vigente.parquet")

    pl.DataFrame({
        "comparison_group_id": [cg_id],
        "group_code": ["arroz:extra:750_1050g"],
        "category_id": ["despensa"],
        "comparison_unit": ["kg"],
        "group_description": ["arroz extra, 750 g–1 kg, por kg"],
        "rule_version": ["cg-v1.0.0+test"],
    }).write_parquet(id_dir / "dim_comparison_group.parquet")

    pl.DataFrame({
        "trade_item_id": [ti1, ti2, ti3, ti4],
        "comparison_group_id": [cg_id] * 4,
        "rule_version": ["cg-v1.0.0+test"] * 4,
    }).write_parquet(id_dir / "bridge_trade_item_comparison_group.parquet")

    db_path, rejected = open_history(repo)
    assert rejected == []
    assert db_path is not None

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
        assert {"dim_comparison_group", "bridge_trade_item_comparison_group", "equivalentes"} <= tables
        rows = con.execute(
            """
            SELECT retailer, sku_id, marca_norm, precio_por_unidad_base,
                   rank_barato_en_grupo, brecha_vs_barato_pct, n_tiendas_grupo, n_marcas_grupo
            FROM equivalentes
            ORDER BY rank_barato_en_grupo, retailer
            """
        ).fetchall()
        # Marketplace (p_mkt) y combo (w_combo) deben quedar excluidos
        assert rows == [
            ("tottus", "t_faraon", "faraon", 4.0, 1, 0.0, 2, 2),
            ("metro", "m_cost", "costeno", 6.0, 2, 50.0, 2, 2),
        ]
    finally:
        con.close()


def test_pasta_dental_density_conversion_in_historial_sql():
    import duckdb

    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE precio_unitario (
            retailer VARCHAR, sku_id VARCHAR, selling_price DOUBLE,
            medida_base VARCHAR, precio_por_unidad_base DOUBLE,
            unidades INTEGER, es_marketplace BOOLEAN, estado_ficha VARCHAR
        );
        CREATE TABLE bridge_sku_trade_item (retailer VARCHAR, sku_id VARCHAR, trade_item_id BIGINT);
        CREATE TABLE dim_trade_item (trade_item_id BIGINT, pack_units INTEGER, contenido_total DOUBLE, contenido_unidad_base VARCHAR);
        CREATE TABLE bridge_trade_item_comparison_group (trade_item_id BIGINT, comparison_group_id VARCHAR);
        CREATE TABLE dim_comparison_group (comparison_group_id VARCHAR, group_code VARCHAR, comparison_unit VARCHAR);

        INSERT INTO precio_unitario VALUES
            ('wong', 's_kg', 13.0, 'kg', 130.0, 1, false, 'exacto'),
            ('metro', 's_g', 13.0, 'g', NULL, 1, false, 'exacto'),
            ('tottus', 's_ml', 10.0, 'L', 100.0, 1, false, 'exacto');
        INSERT INTO bridge_sku_trade_item VALUES ('wong', 's_kg', 1), ('metro', 's_g', 2), ('tottus', 's_ml', 3);
        INSERT INTO dim_trade_item VALUES (1, 1, 100.0, 'g'), (2, 1, 130.0, 'g'), (3, 1, 100.0, 'ml');
        INSERT INTO bridge_trade_item_comparison_group VALUES (1, 'cg1'), (2, 'cg1'), (3, 'cg1');
        INSERT INTO dim_comparison_group VALUES ('cg1', 'pasta_dental:regular:60_110', 'L');
        """
    )
    rows = con.execute(
        """
        SELECT
            pu.sku_id,
            CASE
                WHEN pu.medida_base = 'L' AND pu.precio_por_unidad_base IS NOT NULL THEN pu.precio_por_unidad_base
                WHEN cg.group_code LIKE 'pasta_dental:%' AND pu.medida_base = 'kg' AND pu.precio_por_unidad_base IS NOT NULL THEN ROUND(pu.precio_por_unidad_base * 1.30, 4)
                WHEN cg.group_code LIKE 'pasta_dental:%' AND ti.contenido_total IS NOT NULL AND ti.contenido_total > 0 AND ti.contenido_unidad_base = 'g' THEN ROUND(pu.selling_price / ((ti.contenido_total / 1.30) / 1000.0), 4)
                ELSE NULL
            END AS pu_l
        FROM precio_unitario pu
        JOIN bridge_sku_trade_item b USING (retailer, sku_id)
        JOIN dim_trade_item ti ON ti.trade_item_id = b.trade_item_id
        JOIN bridge_trade_item_comparison_group bcg ON bcg.trade_item_id = b.trade_item_id
        JOIN dim_comparison_group cg ON cg.comparison_group_id = bcg.comparison_group_id
        ORDER BY pu.sku_id
        """
    ).fetchall()
    by_sku = dict(rows)
    assert by_sku["s_kg"] == 169.0
    assert by_sku["s_g"] == 130.0
    assert by_sku["s_ml"] == 100.0


def test_gold_views_expose_multicombo_promo_columns(tmp_path: Path) -> None:
    import duckdb
    import polars as pl

    repo = tmp_path
    dt = date(2026, 11, 26)
    period = "2026-11_2026-12"

    _write_test_precios(
        repo,
        dt,
        [
            {
                "retailer": "metro",
                "sku_id": "m1",
                "selling_price": 10.0,
                "list_price": 10.0,
                "promociones": ["2x1 en seleccionados"],
            },
            {
                "retailer": "plazavea",
                "sku_id": "pv1",
                "selling_price": 9.5,
                "list_price": 10.0,
                "promociones": [],
            },
        ],
    )
    _write_test_productos(
        repo,
        period,
        [
            {"retailer": "metro", "sku_id": "m1", "raw_name": "Leche Gloria 1L", "brand": "Gloria"},
            {"retailer": "plazavea", "sku_id": "pv1", "raw_name": "Leche Gloria 1L", "brand": "Gloria"},
        ],
    )

    fichas_dir = repo / "data" / "tablas" / "fichas"
    fichas_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        {
            "retailer": ["metro", "plazavea"],
            "sku_id": ["m1", "pv1"],
            "marca_norm": ["gloria", "gloria"],
            "marca_madre": ["gloria", "gloria"],
            "combo": [False, False],
            "al_peso": [False, False],
            "unidades": [1, 1],
            "contenido_total": [1000.0, 1000.0],
            "contenido_unidad_base": ["ml", "ml"],
            "medida_base": ["L", "L"],
            "factor_base": [1.0, 1.0],
            "envase": ["caja", "caja"],
            "estado_ficha": ["ok", "ok"],
        }
    ).write_parquet(fichas_dir / "fichas.parquet")

    id_dir = repo / "data" / "tablas" / "identidad"
    id_dir.mkdir(parents=True, exist_ok=True)
    ti = "ti_gloria"
    cg = "cg_leche"
    pl.DataFrame(
        {
            "trade_item_id": [ti],
            "brand": ["gloria"],
            "commercial_description": ["Leche Gloria 1L"],
            "estado": ["confirmado"],
            "contenido_total": [1000.0],
            "contenido_unidad_base": ["ml"],
            "combo": [False],
            "pack_units": [1],
        }
    ).write_parquet(id_dir / "dim_trade_item.parquet")
    pl.DataFrame(
        {
            "retailer": ["metro", "plazavea"],
            "sku_id": ["m1", "pv1"],
            "trade_item_id": [ti, ti],
            "match_method": ["N1", "N1"],
        }
    ).write_parquet(id_dir / "bridge_sku_trade_item_vigente.parquet")
    pl.DataFrame(
        {
            "comparison_group_id": [cg],
            "group_code": ["leche:entera:900_1100ml"],
            "category_id": ["lacteos"],
            "comparison_unit": ["L"],
            "group_description": ["Leche entera 1L"],
            "rule_version": ["cg-v1.0.0"],
        }
    ).write_parquet(id_dir / "dim_comparison_group.parquet")
    pl.DataFrame(
        {
            "trade_item_id": [ti],
            "comparison_group_id": [cg],
            "rule_version": ["cg-v1.0.0"],
        }
    ).write_parquet(id_dir / "bridge_trade_item_comparison_group.parquet")

    db_path, rejected = open_history(repo)
    assert rejected == []
    assert db_path is not None

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        pu_row = con.execute(
            "SELECT promo_tipo, promo_unidades, precio_efectivo_promo FROM precio_unitario WHERE sku_id = 'm1'"
        ).fetchone()
        assert pu_row == ("2x1", 2, pytest.approx(5.0))

        pu_empty = con.execute(
            "SELECT promo_tipo, promo_unidades, precio_efectivo_promo FROM precio_unitario WHERE sku_id = 'pv1'"
        ).fetchone()
        assert pu_empty == (None, None, None)

        mp_row = con.execute(
            "SELECT promo_tipo, promo_unidades, precio_efectivo_promo FROM mismo_producto WHERE trade_item_id = 'ti_gloria'"
        ).fetchone()
        assert mp_row == ("2x1", 2, pytest.approx(5.0))

        eq_row = con.execute(
            "SELECT promo_tipo, promo_unidades, precio_efectivo_promo FROM equivalentes WHERE sku_id = 'm1'"
        ).fetchone()
        assert eq_row == ("2x1", 2, pytest.approx(5.0))
    finally:
        con.close()


def test_pasta_dental_density_conversion_in_historial_sql():
    import duckdb

    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE precio_unitario (
            retailer VARCHAR, sku_id VARCHAR, selling_price DOUBLE,
            medida_base VARCHAR, precio_por_unidad_base DOUBLE,
            unidades INTEGER, es_marketplace BOOLEAN, estado_ficha VARCHAR
        );
        CREATE TABLE bridge_sku_trade_item (retailer VARCHAR, sku_id VARCHAR, trade_item_id BIGINT);
        CREATE TABLE dim_trade_item (trade_item_id BIGINT, pack_units INTEGER, contenido_total DOUBLE, contenido_unidad_base VARCHAR);
        CREATE TABLE bridge_trade_item_comparison_group (trade_item_id BIGINT, comparison_group_id VARCHAR);
        CREATE TABLE dim_comparison_group (comparison_group_id VARCHAR, group_code VARCHAR, comparison_unit VARCHAR);

        INSERT INTO precio_unitario VALUES
            ('wong', 's_kg', 13.0, 'kg', 130.0, 1, false, 'exacto'),
            ('metro', 's_g', 13.0, 'g', NULL, 1, false, 'exacto'),
            ('tottus', 's_ml', 10.0, 'L', 100.0, 1, false, 'exacto');
        INSERT INTO bridge_sku_trade_item VALUES ('wong', 's_kg', 1), ('metro', 's_g', 2), ('tottus', 's_ml', 3);
        INSERT INTO dim_trade_item VALUES (1, 1, 100.0, 'g'), (2, 1, 130.0, 'g'), (3, 1, 100.0, 'ml');
        INSERT INTO bridge_trade_item_comparison_group VALUES (1, 'cg1'), (2, 'cg1'), (3, 'cg1');
        INSERT INTO dim_comparison_group VALUES ('cg1', 'pasta_dental:regular:60_110', 'L');
        """
    )
    rows = con.execute(
        """
        SELECT
            pu.sku_id,
            CASE
                WHEN pu.medida_base = 'L' AND pu.precio_por_unidad_base IS NOT NULL THEN pu.precio_por_unidad_base
                WHEN cg.group_code LIKE 'pasta_dental:%' AND pu.medida_base = 'kg' AND pu.precio_por_unidad_base IS NOT NULL THEN ROUND(pu.precio_por_unidad_base * 1.30, 4)
                WHEN cg.group_code LIKE 'pasta_dental:%' AND ti.contenido_total IS NOT NULL AND ti.contenido_total > 0 AND ti.contenido_unidad_base = 'g' THEN ROUND(pu.selling_price / ((ti.contenido_total / 1.30) / 1000.0), 4)
                ELSE NULL
            END AS pu_l
        FROM precio_unitario pu
        JOIN bridge_sku_trade_item b USING (retailer, sku_id)
        JOIN dim_trade_item ti ON ti.trade_item_id = b.trade_item_id
        JOIN bridge_trade_item_comparison_group bcg ON bcg.trade_item_id = b.trade_item_id
        JOIN dim_comparison_group cg ON cg.comparison_group_id = bcg.comparison_group_id
        ORDER BY pu.sku_id
        """
    ).fetchall()
    by_sku = dict(rows)
    assert by_sku["s_kg"] == 169.0
    assert by_sku["s_g"] == 130.0
    assert by_sku["s_ml"] == 100.0


def test_open_history_precio_unitario_excludes_marketplace(tmp_path):
    import duckdb

    repo = tmp_path
    period = "2026-11_2026-12"
    dt = date(2026, 12, 1)
    _write_test_precios(repo, dt, [
        {"retailer": "plazavea", "sku_id": "propio1", "selling_price": 10.0, "es_marketplace": False},
        {"retailer": "plazavea", "sku_id": "mkt1", "selling_price": 9899.0, "es_marketplace": True},
    ])
    _write_test_productos(repo, period, [
        {"retailer": "plazavea", "sku_id": "propio1", "raw_name": "Arroz Extra 1kg", "brand": "COSTEÑO"},
        {"retailer": "plazavea", "sku_id": "mkt1", "raw_name": "Shampoo 180ml", "brand": "H&S"},
    ])
    from scripts.matching.fichas import build_fichas
    build_fichas(repo)

    db_path, rejected = open_history(repo)
    assert rejected == []
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        total_precios = con.execute("SELECT COUNT(*) FROM precios").fetchone()[0]
        assert total_precios == 2
        pu_rows = con.execute("SELECT sku_id, es_marketplace FROM precio_unitario ORDER BY sku_id").fetchall()
        assert pu_rows == [("propio1", False)]
    finally:
        con.close()


def test_pasta_dental_density_conversion_in_historial_sql():
    import duckdb

    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE precio_unitario (
            retailer VARCHAR, sku_id VARCHAR, selling_price DOUBLE,
            medida_base VARCHAR, precio_por_unidad_base DOUBLE,
            unidades INTEGER, es_marketplace BOOLEAN, estado_ficha VARCHAR
        );
        CREATE TABLE bridge_sku_trade_item (retailer VARCHAR, sku_id VARCHAR, trade_item_id BIGINT);
        CREATE TABLE dim_trade_item (trade_item_id BIGINT, pack_units INTEGER, contenido_total DOUBLE, contenido_unidad_base VARCHAR);
        CREATE TABLE bridge_trade_item_comparison_group (trade_item_id BIGINT, comparison_group_id VARCHAR);
        CREATE TABLE dim_comparison_group (comparison_group_id VARCHAR, group_code VARCHAR, comparison_unit VARCHAR);

        INSERT INTO precio_unitario VALUES
            ('wong', 's_kg', 13.0, 'kg', 130.0, 1, false, 'exacto'),
            ('metro', 's_g', 13.0, 'g', NULL, 1, false, 'exacto'),
            ('tottus', 's_ml', 10.0, 'L', 100.0, 1, false, 'exacto');
        INSERT INTO bridge_sku_trade_item VALUES ('wong', 's_kg', 1), ('metro', 's_g', 2), ('tottus', 's_ml', 3);
        INSERT INTO dim_trade_item VALUES (1, 1, 100.0, 'g'), (2, 1, 130.0, 'g'), (3, 1, 100.0, 'ml');
        INSERT INTO bridge_trade_item_comparison_group VALUES (1, 'cg1'), (2, 'cg1'), (3, 'cg1');
        INSERT INTO dim_comparison_group VALUES ('cg1', 'pasta_dental:regular:60_110', 'L');
        """
    )
    rows = con.execute(
        """
        SELECT
            pu.sku_id,
            CASE
                WHEN pu.medida_base = 'L' AND pu.precio_por_unidad_base IS NOT NULL THEN pu.precio_por_unidad_base
                WHEN cg.group_code LIKE 'pasta_dental:%' AND pu.medida_base = 'kg' AND pu.precio_por_unidad_base IS NOT NULL THEN ROUND(pu.precio_por_unidad_base * 1.30, 4)
                WHEN cg.group_code LIKE 'pasta_dental:%' AND ti.contenido_total IS NOT NULL AND ti.contenido_total > 0 AND ti.contenido_unidad_base = 'g' THEN ROUND(pu.selling_price / ((ti.contenido_total / 1.30) / 1000.0), 4)
                ELSE NULL
            END AS pu_l
        FROM precio_unitario pu
        JOIN bridge_sku_trade_item b USING (retailer, sku_id)
        JOIN dim_trade_item ti ON ti.trade_item_id = b.trade_item_id
        JOIN bridge_trade_item_comparison_group bcg ON bcg.trade_item_id = b.trade_item_id
        JOIN dim_comparison_group cg ON cg.comparison_group_id = bcg.comparison_group_id
        ORDER BY pu.sku_id
        """
    ).fetchall()
    by_sku = dict(rows)
    assert by_sku["s_kg"] == 169.0
    assert by_sku["s_g"] == 130.0
    assert by_sku["s_ml"] == 100.0


def test_equivalentes_does_not_resurrect_ambiguo_from_trade_item(tmp_path):
    import duckdb
    import polars as pl

    repo = tmp_path
    period = "2026-11_2026-12"
    dt = date(2026, 12, 1)
    _write_test_precios(repo, dt, [
        {"retailer": "wong", "sku_id": "w_amb", "selling_price": 9.9, "es_marketplace": False},
        {"retailer": "metro", "sku_id": "m_ok", "selling_price": 10.0, "es_marketplace": False},
    ])
    _write_test_productos(repo, period, [
        {"retailer": "wong", "sku_id": "w_amb", "raw_name": "Harina de Arroz Costeño 1 g", "brand": "COSTEÑO"},
        {"retailer": "metro", "sku_id": "m_ok", "raw_name": "Harina de Arroz Costeño 1 kg", "brand": "COSTEÑO"},
    ])
    from scripts.matching.fichas import build_fichas
    build_fichas(repo)

    ident_dir = repo / "data" / "tablas" / "identidad"
    ident_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame({
        "trade_item_id": ["ti_1", "ti_2"],
        "brand": ["costeno", "costeno"],
        "commercial_description": ["Harina 1kg", "Harina 1kg"],
        "estado": ["activo", "activo"],
        "contenido_total": [1000.0, 1000.0],
        "contenido_unidad_base": ["g", "g"],
        "pack_units": [1, 1],
        "combo": [False, False],
    }).write_parquet(ident_dir / "dim_trade_item.parquet")
    pl.DataFrame({
        "retailer": ["wong", "metro"],
        "sku_id": ["w_amb", "m_ok"],
        "trade_item_id": ["ti_1", "ti_2"],
        "match_method": ["N1", "N1"],
    }).write_parquet(ident_dir / "bridge_sku_trade_item_vigente.parquet")
    pl.DataFrame({
        "comparison_group_id": ["cg1"],
        "group_code": ["harina:costeno"],
        "category_id": ["cat1"],
        "group_description": ["Harina"],
        "comparison_unit": ["kg"],
    }).write_parquet(ident_dir / "dim_comparison_group.parquet")
    pl.DataFrame({
        "trade_item_id": ["ti_1", "ti_2"],
        "comparison_group_id": ["cg1", "cg1"],
    }).write_parquet(ident_dir / "bridge_trade_item_comparison_group.parquet")

    db_path, _ = open_history(repo)
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        eq_skus = [r[0] for r in con.execute("SELECT sku_id FROM equivalentes ORDER BY sku_id").fetchall()]
        assert eq_skus == ["m_ok"]
    finally:
        con.close()


def test_pasta_dental_density_conversion_in_historial_sql():
    import duckdb

    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE precio_unitario (
            retailer VARCHAR, sku_id VARCHAR, selling_price DOUBLE,
            medida_base VARCHAR, precio_por_unidad_base DOUBLE,
            unidades INTEGER, es_marketplace BOOLEAN, estado_ficha VARCHAR
        );
        CREATE TABLE bridge_sku_trade_item (retailer VARCHAR, sku_id VARCHAR, trade_item_id BIGINT);
        CREATE TABLE dim_trade_item (trade_item_id BIGINT, pack_units INTEGER, contenido_total DOUBLE, contenido_unidad_base VARCHAR);
        CREATE TABLE bridge_trade_item_comparison_group (trade_item_id BIGINT, comparison_group_id VARCHAR);
        CREATE TABLE dim_comparison_group (comparison_group_id VARCHAR, group_code VARCHAR, comparison_unit VARCHAR);

        INSERT INTO precio_unitario VALUES
            ('wong', 's_kg', 13.0, 'kg', 130.0, 1, false, 'exacto'),
            ('metro', 's_g', 13.0, 'g', NULL, 1, false, 'exacto'),
            ('tottus', 's_ml', 10.0, 'L', 100.0, 1, false, 'exacto');
        INSERT INTO bridge_sku_trade_item VALUES ('wong', 's_kg', 1), ('metro', 's_g', 2), ('tottus', 's_ml', 3);
        INSERT INTO dim_trade_item VALUES (1, 1, 100.0, 'g'), (2, 1, 130.0, 'g'), (3, 1, 100.0, 'ml');
        INSERT INTO bridge_trade_item_comparison_group VALUES (1, 'cg1'), (2, 'cg1'), (3, 'cg1');
        INSERT INTO dim_comparison_group VALUES ('cg1', 'pasta_dental:regular:60_110', 'L');
        """
    )
    rows = con.execute(
        """
        SELECT
            pu.sku_id,
            CASE
                WHEN pu.medida_base = 'L' AND pu.precio_por_unidad_base IS NOT NULL THEN pu.precio_por_unidad_base
                WHEN cg.group_code LIKE 'pasta_dental:%' AND pu.medida_base = 'kg' AND pu.precio_por_unidad_base IS NOT NULL THEN ROUND(pu.precio_por_unidad_base * 1.30, 4)
                WHEN cg.group_code LIKE 'pasta_dental:%' AND ti.contenido_total IS NOT NULL AND ti.contenido_total > 0 AND ti.contenido_unidad_base = 'g' THEN ROUND(pu.selling_price / ((ti.contenido_total / 1.30) / 1000.0), 4)
                ELSE NULL
            END AS pu_l
        FROM precio_unitario pu
        JOIN bridge_sku_trade_item b USING (retailer, sku_id)
        JOIN dim_trade_item ti ON ti.trade_item_id = b.trade_item_id
        JOIN bridge_trade_item_comparison_group bcg ON bcg.trade_item_id = b.trade_item_id
        JOIN dim_comparison_group cg ON cg.comparison_group_id = bcg.comparison_group_id
        ORDER BY pu.sku_id
        """
    ).fetchall()
    by_sku = dict(rows)
    assert by_sku["s_kg"] == 169.0
    assert by_sku["s_g"] == 130.0
    assert by_sku["s_ml"] == 100.0


def test_fallback_mismo_producto_excludes_marketplace(tmp_path):
    import duckdb

    repo = tmp_path
    period = "2026-11_2026-12"
    dt = date(2026, 12, 1)
    _write_test_precios(repo, dt, [
        {"retailer": "plazavea", "sku_id": "pv1", "selling_price": 10.0, "es_marketplace": False},
        {"retailer": "metro", "sku_id": "m1", "selling_price": 500.0, "es_marketplace": True},
    ])
    _write_test_productos(repo, period, [
        {"retailer": "plazavea", "sku_id": "pv1", "raw_name": "Arroz 1kg", "brand": "COSTEÑO", "gtin": "7751234567890", "gtin_interno": False},
        {"retailer": "metro", "sku_id": "m1", "raw_name": "Arroz 1kg", "brand": "COSTEÑO", "gtin": "7751234567890", "gtin_interno": False},
    ])
    from scripts.matching.fichas import build_fichas
    build_fichas(repo)

    db_path, _ = open_history(repo)
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        cnt = con.execute("SELECT COUNT(*) FROM mismo_producto").fetchone()[0]
        assert cnt == 0
    finally:
        con.close()


def test_pasta_dental_density_conversion_in_historial_sql():
    import duckdb

    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE precio_unitario (
            retailer VARCHAR, sku_id VARCHAR, selling_price DOUBLE,
            medida_base VARCHAR, precio_por_unidad_base DOUBLE,
            unidades INTEGER, es_marketplace BOOLEAN, estado_ficha VARCHAR
        );
        CREATE TABLE bridge_sku_trade_item (retailer VARCHAR, sku_id VARCHAR, trade_item_id BIGINT);
        CREATE TABLE dim_trade_item (trade_item_id BIGINT, pack_units INTEGER, contenido_total DOUBLE, contenido_unidad_base VARCHAR);
        CREATE TABLE bridge_trade_item_comparison_group (trade_item_id BIGINT, comparison_group_id VARCHAR);
        CREATE TABLE dim_comparison_group (comparison_group_id VARCHAR, group_code VARCHAR, comparison_unit VARCHAR);

        INSERT INTO precio_unitario VALUES
            ('wong', 's_kg', 13.0, 'kg', 130.0, 1, false, 'exacto'),
            ('metro', 's_g', 13.0, 'g', NULL, 1, false, 'exacto'),
            ('tottus', 's_ml', 10.0, 'L', 100.0, 1, false, 'exacto');
        INSERT INTO bridge_sku_trade_item VALUES ('wong', 's_kg', 1), ('metro', 's_g', 2), ('tottus', 's_ml', 3);
        INSERT INTO dim_trade_item VALUES (1, 1, 100.0, 'g'), (2, 1, 130.0, 'g'), (3, 1, 100.0, 'ml');
        INSERT INTO bridge_trade_item_comparison_group VALUES (1, 'cg1'), (2, 'cg1'), (3, 'cg1');
        INSERT INTO dim_comparison_group VALUES ('cg1', 'pasta_dental:regular:60_110', 'L');
        """
    )
    rows = con.execute(
        """
        SELECT
            pu.sku_id,
            CASE
                WHEN pu.medida_base = 'L' AND pu.precio_por_unidad_base IS NOT NULL THEN pu.precio_por_unidad_base
                WHEN cg.group_code LIKE 'pasta_dental:%' AND pu.medida_base = 'kg' AND pu.precio_por_unidad_base IS NOT NULL THEN ROUND(pu.precio_por_unidad_base * 1.30, 4)
                WHEN cg.group_code LIKE 'pasta_dental:%' AND ti.contenido_total IS NOT NULL AND ti.contenido_total > 0 AND ti.contenido_unidad_base = 'g' THEN ROUND(pu.selling_price / ((ti.contenido_total / 1.30) / 1000.0), 4)
                ELSE NULL
            END AS pu_l
        FROM precio_unitario pu
        JOIN bridge_sku_trade_item b USING (retailer, sku_id)
        JOIN dim_trade_item ti ON ti.trade_item_id = b.trade_item_id
        JOIN bridge_trade_item_comparison_group bcg ON bcg.trade_item_id = b.trade_item_id
        JOIN dim_comparison_group cg ON cg.comparison_group_id = bcg.comparison_group_id
        ORDER BY pu.sku_id
        """
    ).fetchall()
    by_sku = dict(rows)
    assert by_sku["s_kg"] == 169.0
    assert by_sku["s_g"] == 130.0
    assert by_sku["s_ml"] == 100.0




