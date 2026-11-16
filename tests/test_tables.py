import json
import sys
from datetime import date
from pathlib import Path
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.tables import (
    period_of,
    period_bounds,
    extract_promotions,
    RAW_RETENTION_DAYS,
    VTEX_RETAILERS,
    PRECIOS_SCHEMA,
    PRODUCTOS_SCHEMA,
    precios_path,
    productos_path,
    build_day_tables,
)


def test_period_of_and_bounds():
    assert RAW_RETENTION_DAYS == 7
    assert VTEX_RETAILERS == frozenset({"plazavea", "metro", "wong"})

    assert period_of(date(2026, 11, 15)) == "2026-11_2026-12"
    assert period_of(date(2026, 12, 31)) == "2026-11_2026-12"
    assert period_of(date(2027, 1, 1)) == "2027-01_2027-02"

    assert period_bounds("2026-11_2026-12") == (date(2026, 11, 1), date(2026, 12, 31))
    assert period_bounds("2027-01_2027-02") == (date(2027, 1, 1), date(2027, 2, 28))

    with pytest.raises(ValueError):
        period_bounds("2026-12_2027-01")

    with pytest.raises(ValueError):
        period_bounds("2026-11")


def test_extract_promotions_vtex_uses_row_item_and_seller():
    payload = json.dumps({
        "items": [
            {
                "itemId": "101",
                "sellers": [
                    {
                        "sellerId": "1",
                        "commertialOffer": {
                            "PromotionTeasers": [
                                {"Name": "Tag-p2x23.90|Tag - Metro X"}
                            ]
                        },
                    }
                ],
            },
            {
                "itemId": "102",
                "sellers": [
                    {
                        "sellerId": "1",
                        "commertialOffer": {
                            "PromotionTeasers": [
                                {"Name": "Otra"}
                            ]
                        },
                    }
                ],
            },
        ]
    })
    res = extract_promotions("metro", payload, "101", "1")
    assert res == ["Tag-p2x23.90|Tag - Metro X"]


def test_extract_promotions_vtex_falls_back_to_teasers():
    payload = json.dumps({
        "items": [
            {
                "itemId": "101",
                "sellers": [
                    {
                        "sellerId": "1",
                        "sellerDefault": True,
                        "commertialOffer": {
                            "PromotionTeasers": [],
                            "Teasers": [
                                {"<Name>k__BackingField": "TARJETA OH - PVEA"}
                            ],
                        },
                    }
                ],
            }
        ]
    })
    res = extract_promotions("plazavea", payload, "101", None)
    assert res == ["TARJETA OH - PVEA"]


def test_extract_promotions_tottus_reads_badges():
    payload = json.dumps({
        "multipurposeBadges": [
            {"label": "2X9.9"},
            {"label": "2DO A 50%"},
            {"label": "2X9.9"},
        ],
        "discountBadge": {"label": "-10%"},
    })
    res = extract_promotions("tottus", payload, "T1", None)
    assert res == ["2DO A 50%", "2X9.9"]


def test_extract_promotions_bad_payload():
    assert extract_promotions("metro", None, "101", "1") == []
    assert extract_promotions("metro", "no-json", "101", "1") == []
    assert extract_promotions("metro", "{}", "101", "1") == []


def _write_test_bronze(repo: Path, dt: date, retailer: str, rows: list[dict]):
    import pyarrow as pa
    import pyarrow.parquet as pq
    from datetime import datetime, timezone

    part_dir = repo / "data" / "bronze" / f"dt={dt}" / f"retailer={retailer}"
    part_dir.mkdir(parents=True, exist_ok=True)

    data = {
        "retailer": [retailer] * len(rows),
        "sku_id": [r["sku_id"] for r in rows],
        "product_id": [r.get("product_id", r["sku_id"]) for r in rows],
        "ean": [r.get("ean", "7750000000001") for r in rows],
        "seller_id": [r.get("seller_id", "1") for r in rows],
        "seller_name": [r.get("seller_name", retailer) for r in rows],
        "raw_name": [r.get("raw_name", f"Product {r['sku_id']}") for r in rows],
        "brand": [r.get("brand", "Gloria") for r in rows],
        "category_path": [r.get("category_path", "Lacteos > Leche") for r in rows],
        "product_url": [r.get("product_url", f"https://{retailer}.pe/p/{r['sku_id']}") for r in rows],
        "list_price": [r.get("list_price") for r in rows],
        "selling_price": [r.get("selling_price") for r in rows],
        "card_price": [r.get("card_price") for r in rows],
        "card_program": [r.get("card_program") for r in rows],
        "measurement_unit": [r.get("measurement_unit", "un") for r in rows],
        "unit_multiplier": [r.get("unit_multiplier", 1.0) for r in rows],
        "scraped_at": [r.get("scraped_at", datetime.now(timezone.utc)) for r in rows],
        "raw_payload": [r.get("raw_payload") for r in rows],
        "availability_status": [r.get("availability_status", "in_stock") for r in rows],
        "query_term": [r.get("query_term", "lacteos") for r in rows],
    }
    table = pa.Table.from_pydict(data)
    pq.write_table(table, part_dir / "part-0.parquet", compression="zstd")


def test_build_day_tables_writes_one_price_row_per_sku(tmp_path):
    repo = tmp_path
    dt = date(2026, 11, 15)
    from datetime import datetime, timezone
    import pyarrow.parquet as pq
    import duckdb

    t1 = datetime(2026, 11, 15, 10, 0, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 11, 15, 10, 5, 0, tzinfo=timezone.utc)

    metro_payload_101 = json.dumps({
        "items": [{
            "itemId": "101",
            "sellers": [{
                "sellerId": "1",
                "sellerDefault": True,
                "commertialOffer": {"PromotionTeasers": [{"Name": "Promo 101"}]}
            }]
        }]
    })
    metro_rows = [
        {"sku_id": "101", "selling_price": 10.0, "scraped_at": t1, "query_term": "q1", "raw_payload": metro_payload_101},
        {"sku_id": "101", "selling_price": 9.9, "scraped_at": t2, "query_term": "q2", "raw_payload": metro_payload_101},
        {"sku_id": "102", "selling_price": None, "scraped_at": t1, "availability_status": "out_of_stock"},
    ]
    _write_test_bronze(repo, dt, "metro", metro_rows)

    tottus_payload_t1 = json.dumps({
        "multipurposeBadges": [{"label": "2X9.9"}]
    })
    tottus_rows = [
        {"sku_id": "T1", "selling_price": 5.0, "scraped_at": t1, "raw_payload": tottus_payload_t1},
        {"sku_id": "T1", "selling_price": 5.0, "scraped_at": t2, "raw_payload": None},
    ]
    _write_test_bronze(repo, dt, "tottus", tottus_rows)

    counts = build_day_tables(repo, dt)
    assert counts["precios_rows"] == 3

    p_file = precios_path(repo, dt)
    assert p_file.exists()
    schema = pq.read_schema(p_file)
    assert schema == PRECIOS_SCHEMA

    rows = duckdb.connect().sql(
        f"SELECT retailer, sku_id, selling_price, promociones FROM read_parquet('{p_file}') ORDER BY retailer, sku_id"
    ).fetchall()
    assert len(rows) == 3
    assert rows[0][0] == "metro" and rows[0][1] == "101"
    assert rows[0][2] == 9.9
    assert rows[0][3] == ["Promo 101"]

    assert rows[1][0] == "metro" and rows[1][1] == "102"
    assert rows[1][2] is None

    assert rows[2][0] == "tottus" and rows[2][1] == "T1"
    assert rows[2][2] == 5.0
    assert rows[2][3] == ["2X9.9"]


def test_build_day_tables_upserts_productos_first_and_last_seen(tmp_path):
    repo = tmp_path
    d16 = date(2026, 11, 16)
    d17 = date(2026, 11, 17)
    import duckdb

    _write_test_bronze(repo, d16, "metro", [
        {"sku_id": "A", "raw_name": "Nombre A viejo"},
        {"sku_id": "B", "raw_name": "Nombre B"},
    ])
    build_day_tables(repo, d16)

    _write_test_bronze(repo, d17, "metro", [
        {"sku_id": "A", "raw_name": "Nombre A nuevo"},
    ])
    build_day_tables(repo, d17)

    prod_file = productos_path(repo, "2026-11_2026-12")
    rows = duckdb.connect().sql(
        f"SELECT sku_id, raw_name, first_seen, last_seen FROM read_parquet('{prod_file}') ORDER BY sku_id"
    ).fetchall()
    assert rows[0] == ("A", "Nombre A nuevo", d16, d17)
    assert rows[1] == ("B", "Nombre B", d16, d16)

    build_day_tables(repo, d16)
    rows_after = duckdb.connect().sql(
        f"SELECT sku_id, raw_name, first_seen, last_seen FROM read_parquet('{prod_file}') ORDER BY sku_id"
    ).fetchall()
    assert rows_after[0] == ("A", "Nombre A nuevo", d16, d17)


def test_build_day_tables_is_idempotent(tmp_path):
    repo = tmp_path
    dt = date(2026, 11, 15)
    import duckdb

    _write_test_bronze(repo, dt, "metro", [
        {"sku_id": "101", "selling_price": 10.0},
    ])
    c1 = build_day_tables(repo, dt)
    c2 = build_day_tables(repo, dt)
    assert c1 == c2

    prod_file = productos_path(repo, "2026-11_2026-12")
    dups = duckdb.connect().sql(
        f"SELECT retailer, sku_id, count(*) FROM read_parquet('{prod_file}') GROUP BY retailer, sku_id HAVING count(*) > 1"
    ).fetchall()
    assert dups == []


def test_build_day_tables_without_bronze_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        build_day_tables(tmp_path, date(2026, 11, 15))

