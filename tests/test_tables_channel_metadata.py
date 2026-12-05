from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
import sys

import pyarrow as pa
import pyarrow.parquet as pq

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.historial import open_history
from scripts.tables import (
    PRECIOS_SCHEMA,
    PRODUCTOS_SCHEMA,
    build_day_tables,
    package_period,
    precios_path,
    productos_path,
)


def _write_bronze_day(repo: Path, dt: date, rows: list[dict]) -> None:
    bdir = repo / "data" / "bronze" / f"dt={dt}" / "plazavea"
    bdir.mkdir(parents=True, exist_ok=True)
    schema = pa.schema([
        pa.field("retailer", pa.string()),
        pa.field("sku_id", pa.string()),
        pa.field("product_id", pa.string()),
        pa.field("ean", pa.string()),
        pa.field("raw_name", pa.string()),
        pa.field("brand", pa.string()),
        pa.field("category_path", pa.string()),
        pa.field("measurement_unit", pa.string()),
        pa.field("unit_multiplier", pa.float64()),
        pa.field("product_url", pa.string()),
        pa.field("seller_id", pa.string()),
        pa.field("seller_name", pa.string()),
        pa.field("list_price", pa.float64()),
        pa.field("selling_price", pa.float64()),
        pa.field("card_price", pa.float64()),
        pa.field("card_program", pa.string()),
        pa.field("scraped_at", pa.timestamp("us", tz="UTC")),
        pa.field("raw_payload", pa.string()),
        pa.field("availability_status", pa.string()),
        pa.field("query_term", pa.string()),
    ])
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), bdir / "part-000.parquet")


def test_productos_populates_es_marketplace_and_departamento_including_oos_and_seller_flip(tmp_path: Path) -> None:
    repo = tmp_path
    dt1 = date(2026, 12, 1)
    dt2 = date(2026, 12, 2)
    ts1 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    ts2 = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)

    _write_bronze_day(
        repo,
        dt1,
        [
            {
                "retailer": "plazavea",
                "sku_id": "pv_oos_mkt",
                "product_id": "p1",
                "ean": "7750000000011",
                "raw_name": "Producto Marketplace OOS",
                "brand": "X",
                "category_path": "/Mascotas/Perros/",
                "measurement_unit": "un",
                "unit_multiplier": 1.0,
                "product_url": "https://pv/1",
                "seller_id": "seller_3p_99",
                "seller_name": "Tienda 3P",
                "list_price": 50.0,
                "selling_price": 45.0,
                "card_price": None,
                "card_program": None,
                "scraped_at": ts1,
                "raw_payload": None,
                "availability_status": "out_of_stock",
                "query_term": "mascotas",
            },
            {
                "retailer": "plazavea",
                "sku_id": "pv_flip",
                "product_id": "p2",
                "ean": "7750000000028",
                "raw_name": "Producto Flip Seller",
                "brand": "Gloria",
                "category_path": "/Abarrotes/Leches/",
                "measurement_unit": "un",
                "unit_multiplier": 1.0,
                "product_url": "https://pv/2",
                "seller_id": "seller_3p_77",
                "seller_name": "Tienda 3P",
                "list_price": 10.0,
                "selling_price": 10.0,
                "card_price": None,
                "card_program": None,
                "scraped_at": ts1,
                "raw_payload": None,
                "availability_status": "available",
                "query_term": "abarrotes",
            },
        ],
    )
    build_day_tables(repo, dt1)

    # Día 2: pv_flip vuelve a seller propio ("1") -> es_marketplace debe pasar a False
    _write_bronze_day(
        repo,
        dt2,
        [
            {
                "retailer": "plazavea",
                "sku_id": "pv_flip",
                "product_id": "p2",
                "ean": "7750000000028",
                "raw_name": "Producto Flip Seller",
                "brand": "Gloria",
                "category_path": "/Abarrotes/Leches/",
                "measurement_unit": "un",
                "unit_multiplier": 1.0,
                "product_url": "https://pv/2",
                "seller_id": "1",
                "seller_name": "Plaza Vea",
                "list_price": 10.0,
                "selling_price": 9.5,
                "card_price": None,
                "card_program": None,
                "scraped_at": ts2,
                "raw_payload": None,
                "availability_status": "available",
                "query_term": "abarrotes",
            },
        ],
    )
    build_day_tables(repo, dt2)

    prod_df = pq.read_table(productos_path(repo, "2026-11_2026-12")).to_pylist()
    by_sku = {r["sku_id"]: r for r in prod_df}
    assert by_sku["pv_oos_mkt"]["es_marketplace"] is True
    assert by_sku["pv_oos_mkt"]["departamento"] == "Mascotas"
    assert by_sku["pv_flip"]["es_marketplace"] is False
    assert by_sku["pv_flip"]["last_seller_id"] == "1"
    assert by_sku["pv_flip"]["departamento"] == "Abarrotes"


def test_package_period_upgrades_legacy_14col_productos(tmp_path: Path) -> None:
    repo = tmp_path
    period = "2026-11_2026-12"
    dt = date(2026, 11, 15)
    p_file = precios_path(repo, dt)
    p_file.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "dt": dt,
                    "retailer": "metro",
                    "sku_id": "m1",
                    "seller_name": "Metro",
                    "category_path": "/Abarrotes",
                    "list_price": 10.0,
                    "selling_price": 10.0,
                    "card_price": None,
                    "card_program": None,
                    "promociones": [],
                    "seller_id": "1",
                    "es_marketplace": False,
                    "departamento": "Abarrotes",
                }
            ],
            schema=PRECIOS_SCHEMA,
        ),
        p_file,
    )
    old_schema = pa.schema([PRODUCTOS_SCHEMA.field(i) for i in range(14)])
    prod_file = productos_path(repo, period)
    prod_file.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "retailer": "metro",
                    "sku_id": "m1",
                    "product_id": "p1",
                    "ean": "7750000000011",
                    "raw_name": "Arroz 1kg",
                    "brand": "Costeño",
                    "category_path": "/Abarrotes",
                    "measurement_unit": "un",
                    "unit_multiplier": 1.0,
                    "product_url": "https://metro/1",
                    "first_seen": dt,
                    "last_seen": dt,
                    "gtin": "07750000000011",
                    "gtin_interno": False,
                }
            ],
            schema=old_schema,
        ),
        prod_file,
    )
    pkg_dir = package_period(repo, period)
    pkg_prod = pkg_dir / f"productos_{period}.parquet"
    assert pq.read_schema(pkg_prod) == PRODUCTOS_SCHEMA
    assert pq.read_table(pkg_prod).num_rows == 1


def test_fallback_mismo_producto_excludes_marketplace(tmp_path: Path) -> None:
    repo = tmp_path
    dt = date(2026, 12, 1)
    p_file = precios_path(repo, dt)
    p_file.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "dt": dt,
                    "retailer": "metro",
                    "sku_id": "m1",
                    "seller_name": "Metro",
                    "category_path": "/Abarrotes",
                    "list_price": 10.0,
                    "selling_price": 10.0,
                    "card_price": None,
                    "card_program": None,
                    "promociones": [],
                    "seller_id": "1",
                    "es_marketplace": False,
                    "departamento": "Abarrotes",
                },
                {
                    "dt": dt,
                    "retailer": "plazavea",
                    "sku_id": "pv_mkt",
                    "seller_name": "Seller 3P",
                    "category_path": "/Abarrotes",
                    "list_price": 15.0,
                    "selling_price": 15.0,
                    "card_price": None,
                    "card_program": None,
                    "promociones": [],
                    "seller_id": "3p_1",
                    "es_marketplace": True,
                    "departamento": "Abarrotes",
                },
            ],
            schema=PRECIOS_SCHEMA,
        ),
        p_file,
    )
    prod_file = productos_path(repo, "2026-11_2026-12")
    prod_file.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "retailer": "metro",
                    "sku_id": "m1",
                    "product_id": "p1",
                    "ean": "7750000000011",
                    "raw_name": "Arroz 1kg",
                    "brand": "Costeño",
                    "category_path": "/Abarrotes",
                    "measurement_unit": "un",
                    "unit_multiplier": 1.0,
                    "product_url": "https://metro/1",
                    "first_seen": dt,
                    "last_seen": dt,
                    "gtin": "07750000000011",
                    "gtin_interno": False,
                    "last_seller_id": "1",
                    "es_marketplace": False,
                    "departamento": "Abarrotes",
                },
                {
                    "retailer": "plazavea",
                    "sku_id": "pv_mkt",
                    "product_id": "p2",
                    "ean": "7750000000011",
                    "raw_name": "Arroz 1kg",
                    "brand": "Costeño",
                    "category_path": "/Abarrotes",
                    "measurement_unit": "un",
                    "unit_multiplier": 1.0,
                    "product_url": "https://pv/2",
                    "first_seen": dt,
                    "last_seen": dt,
                    "gtin": "07750000000011",
                    "gtin_interno": False,
                    "last_seller_id": "3p_1",
                    "es_marketplace": True,
                    "departamento": "Abarrotes",
                },
            ],
            schema=PRODUCTOS_SCHEMA,
        ),
        prod_file,
    )
    import duckdb
    from scripts.matching.fichas import build_fichas
    build_fichas(repo)
    db_path, _ = open_history(repo)
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.sql("SELECT * FROM mismo_producto").fetchall()
        assert rows == []
    finally:
        con.close()
