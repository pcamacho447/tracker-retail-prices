import json
import shutil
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
    normalize_gtin,
    department_of,
    OWN_SELLERS,
    TOTTUS_DEPARTMENTS,
    RAW_RETENTION_DAYS,
    VTEX_RETAILERS,
    PRECIOS_SCHEMA,
    PRODUCTOS_SCHEMA,
    precios_path,
    productos_path,
    build_day_tables,
    package_dir,
    pending_packages,
    package_period,
    mark_uploaded,
    prune_raw,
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


def test_normalize_gtin():
    assert normalize_gtin("7750243071970") == "07750243071970"
    assert normalize_gtin("7750243071971") is None
    assert normalize_gtin("75004352493") == "00075004352493"
    assert normalize_gtin("40170725") == "00000040170725"
    assert normalize_gtin("2001234000000") == "02001234000000"
    assert normalize_gtin("123457") is None
    assert normalize_gtin("") is None
    assert normalize_gtin(None) is None
    assert normalize_gtin("77502430719A0") is None
    assert normalize_gtin("000007750243071970") is None


def test_department_of():
    assert department_of("metro", "/Abarrotes/Arroz/", "q") == "Abarrotes"
    assert (
        department_of(
            "tottus",
            "J0502050101",
            "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?sortBy=derived.price.search%2Casc",
        )
        == "Alimentos y bebidas"
    )
    assert (
        department_of("tottus", "J01", "/tottus-pe/category/cat1/Nueva-seccion?x=1")
        == "Nueva seccion"
    )
    assert department_of("wong", None, "q") is None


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
    assert counts["precios_rows"] == 2

    p_file = precios_path(repo, dt)
    assert p_file.exists()
    schema = pq.read_schema(p_file)
    assert schema == PRECIOS_SCHEMA

    rows = duckdb.connect().sql(
        f"SELECT retailer, sku_id, selling_price, promociones FROM read_parquet('{p_file}') ORDER BY retailer, sku_id"
    ).fetchall()
    assert len(rows) == 2
    assert rows[0][0] == "metro" and rows[0][1] == "101"
    assert rows[0][2] == 9.9
    assert rows[0][3] == ["Promo 101"]

    assert rows[1][0] == "tottus" and rows[1][1] == "T1"
    assert rows[1][2] == 5.0
    assert rows[1][3] == ["2X9.9"]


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


def test_build_day_tables_preserves_existing_ean_when_new_day_is_null(tmp_path):
    repo = tmp_path
    d16 = date(2026, 11, 16)
    d17 = date(2026, 11, 17)
    import duckdb

    _write_test_bronze(repo, d16, "tottus", [
        {"sku_id": "A", "ean": "7750000000001"},
        {"sku_id": "B", "ean": None},
    ])
    build_day_tables(repo, d16)

    _write_test_bronze(repo, d17, "tottus", [
        {"sku_id": "A", "ean": None},
        {"sku_id": "B", "ean": "7750000000002"},
    ])
    build_day_tables(repo, d17)

    prod_file = productos_path(repo, "2026-11_2026-12")
    rows = duckdb.connect().sql(
        f"SELECT sku_id, ean FROM read_parquet('{prod_file}') ORDER BY sku_id"
    ).fetchall()
    assert rows == [
        ("A", "7750000000001"),
        ("B", "7750000000002"),
    ]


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


def test_package_period_writes_files_and_checksums(tmp_path):
    import hashlib
    import duckdb

    repo = tmp_path
    period = "2026-11_2026-12"

    _write_test_precios(repo, date(2026, 11, 15), [{"sku_id": "1"}, {"sku_id": "2"}])
    _write_test_precios(repo, date(2026, 11, 20), [{"sku_id": "3"}, {"sku_id": "4"}])
    _write_test_precios(repo, date(2026, 12, 3), [{"sku_id": "5"}])
    _write_test_productos(repo, period, [{"sku_id": "1"}, {"sku_id": "2"}, {"sku_id": "3"}])

    rep_dir = repo / "data" / "reports"
    rep_dir.mkdir(parents=True, exist_ok=True)
    (rep_dir / "daily-2026-11-15.md").write_text("# Report 15 nov\n", encoding="utf-8")

    pkg = package_period(repo, period)
    assert pkg == package_dir(repo, period)
    assert pkg.exists()

    precios_pkg = pkg / f"precios_{period}.parquet"
    assert precios_pkg.exists()
    con = duckdb.connect()
    count = con.sql(f"SELECT count(*) FROM read_parquet('{precios_pkg}')").fetchall()[0][0]
    assert count == 5

    prod_pkg = pkg / f"productos_{period}.parquet"
    assert prod_pkg.exists()

    rep_pkg = pkg / "reportes" / "daily-2026-11-15.md"
    assert rep_pkg.exists()

    leeme = (pkg / "LEEME.txt").read_text(encoding="utf-8")
    assert "2026-11-15" in leeme
    assert f"make subido PERIODO={period}" in leeme

    sums_file = pkg / "SHA256SUMS"
    assert sums_file.exists()
    lines = sums_file.read_text(encoding="utf-8").strip().splitlines()
    for line in lines:
        expected_hash, rel_path = line.split("  ", 1)
        actual_hash = hashlib.sha256((pkg / rel_path).read_bytes()).hexdigest()
        assert actual_hash == expected_hash


def test_pending_packages_only_closed_periods(tmp_path):
    repo = tmp_path
    period = "2026-11_2026-12"
    _write_test_precios(repo, date(2026, 11, 15), [{"sku_id": "1"}])

    assert pending_packages(repo, date(2026, 12, 31)) == []
    assert pending_packages(repo, date(2027, 1, 1)) == [period]

    # With package dir already created
    package_dir(repo, period).mkdir(parents=True, exist_ok=True)
    assert pending_packages(repo, date(2027, 1, 1)) == []

    package_dir(repo, period).rmdir()

    # With upload marker
    marker_dir = repo / "data" / "tablas" / "subidos"
    marker_dir.mkdir(parents=True, exist_ok=True)
    (marker_dir / f"{period}.json").write_text("{}", encoding="utf-8")
    assert pending_packages(repo, date(2027, 1, 1)) == []


def test_mark_uploaded_deletes_period_and_writes_marker(tmp_path):
    repo = tmp_path
    period = "2026-11_2026-12"
    _write_test_precios(repo, date(2026, 11, 15), [{"sku_id": "1"}])
    _write_test_precios(repo, date(2027, 1, 5), [{"sku_id": "99"}])
    _write_test_productos(repo, period, [{"sku_id": "1"}])
    package_period(repo, period)

    today = date(2027, 1, 1)
    deleted = mark_uploaded(repo, period, today)

    assert not package_dir(repo, period).exists()
    assert not precios_path(repo, date(2026, 11, 15)).exists()
    assert not productos_path(repo, period).exists()
    assert precios_path(repo, date(2027, 1, 5)).exists()

    marker = repo / "data" / "tablas" / "subidos" / f"{period}.json"
    assert marker.exists()
    data = json.loads(marker.read_text(encoding="utf-8"))
    assert data["period"] == period
    assert "marked_at" in data
    assert f"precios_{period}.parquet" in data["files"]


def test_mark_uploaded_refuses_open_missing_or_corrupt_package(tmp_path):
    repo = tmp_path
    period = "2026-11_2026-12"
    _write_test_precios(repo, date(2026, 11, 15), [{"sku_id": "1"}])
    _write_test_productos(repo, period, [{"sku_id": "1"}])

    # Period open
    with pytest.raises(ValueError):
        mark_uploaded(repo, period, date(2026, 12, 15))

    # Missing package
    with pytest.raises(FileNotFoundError):
        mark_uploaded(repo, period, date(2027, 1, 1))

    # Corrupt package
    package_period(repo, period)
    p_file = package_dir(repo, period) / f"precios_{period}.parquet"
    content = bytearray(p_file.read_bytes())
    content[0] ^= 0xFF
    p_file.write_bytes(bytes(content))

    with pytest.raises(RuntimeError):
        mark_uploaded(repo, period, date(2027, 1, 1))

    # All files still exist
    assert package_dir(repo, period).exists()
    assert precios_path(repo, date(2026, 11, 15)).exists()
    assert productos_path(repo, period).exists()


def test_prune_raw_requires_tables_and_age(tmp_path):
    repo = tmp_path
    today = date(2026, 11, 23)

    # 15-nov: older than 7 days, has precios
    d15 = date(2026, 11, 15)
    (repo / "data" / "bronze" / f"dt={d15}").mkdir(parents=True)
    (repo / "data" / "catalog" / f"dt={d15}").mkdir(parents=True)
    (repo / "data" / "logs" / f"dt={d15}").mkdir(parents=True)
    _write_test_precios(repo, d15, [{"sku_id": "1"}])

    # 14-nov: older than 7 days, NO precios, NO marker
    d14 = date(2026, 11, 14)
    (repo / "data" / "bronze" / f"dt={d14}").mkdir(parents=True)
    (repo / "data" / "catalog" / f"dt={d14}").mkdir(parents=True)

    # 16-nov: NOT older than 7 days (today - 7d is 16-nov), has precios
    d16 = date(2026, 11, 16)
    (repo / "data" / "bronze" / f"dt={d16}").mkdir(parents=True)
    _write_test_precios(repo, d16, [{"sku_id": "2"}])

    # 10-sep: older than 7 days, NO precios, but has upload marker with days
    d10 = date(2026, 9, 10)
    (repo / "data" / "bronze" / f"dt={d10}").mkdir(parents=True)
    marker_dir = repo / "data" / "tablas" / "subidos"
    marker_dir.mkdir(parents=True, exist_ok=True)
    (marker_dir / "2026-09_2026-10.json").write_text(
        json.dumps({"period": "2026-09_2026-10", "days": ["2026-09-10"]}), encoding="utf-8"
    )

    # 12-sep: older than 7 days, NO precios, absent from marker days: preserved!
    d12 = date(2026, 9, 12)
    (repo / "data" / "bronze" / f"dt={d12}").mkdir(parents=True)

    # Untouchable folders
    (repo / "data" / "archive" / "x").mkdir(parents=True)
    (repo / "data" / "scratch" / "y").mkdir(parents=True)

    pruned = prune_raw(repo, today)

    assert d15 in pruned
    assert d10 in pruned
    assert d12 not in pruned
    assert not (repo / "data" / "bronze" / f"dt={d15}").exists()
    assert not (repo / "data" / "catalog" / f"dt={d15}").exists()
    assert not (repo / "data" / "logs" / f"dt={d15}").exists()
    assert not (repo / "data" / "bronze" / f"dt={d10}").exists()
    assert (repo / "data" / "bronze" / f"dt={d12}").exists()

    assert (repo / "data" / "bronze" / f"dt={d14}").exists()
    assert (repo / "data" / "catalog" / f"dt={d14}").exists()
    assert (repo / "data" / "bronze" / f"dt={d16}").exists()
    assert (repo / "data" / "archive" / "x").exists()
    assert (repo / "data" / "scratch" / "y").exists()


def test_package_period_leaves_no_partial_package_on_failure(tmp_path, monkeypatch):
    repo = tmp_path
    period = "2026-11_2026-12"
    _write_test_precios(repo, date(2026, 11, 15), [{"sku_id": "1"}])
    _write_test_productos(repo, period, [{"sku_id": "1"}])
    today = date(2027, 1, 1)

    real_copy2 = shutil.copy2

    def failing_copy2(src, dst, **kwargs):
        if "productos_" in str(dst) or "productos_" in str(src):
            raise OSError("disk full simulation")
        return real_copy2(src, dst, **kwargs)

    monkeypatch.setattr(shutil, "copy2", failing_copy2)

    with pytest.raises(OSError):
        package_period(repo, period)

    pkg = package_dir(repo, period)
    assert not pkg.exists()
    assert period in pending_packages(repo, today)

    # Second call without the monkeypatch succeeds
    monkeypatch.undo()
    res = package_period(repo, period)
    assert res.exists()
    assert (res / f"precios_{period}.parquet").exists()
    assert (res / f"productos_{period}.parquet").exists()
    assert period not in pending_packages(repo, today)


def test_mark_uploaded_records_packaged_days(tmp_path):
    repo = tmp_path
    period = "2026-11_2026-12"
    _write_test_precios(repo, date(2026, 11, 15), [{"sku_id": "1"}])
    _write_test_precios(repo, date(2026, 11, 17), [{"sku_id": "2"}])
    _write_test_productos(repo, period, [{"sku_id": "1"}])
    package_period(repo, period)

    today = date(2027, 1, 1)
    mark_uploaded(repo, period, today)

    marker = repo / "data" / "tablas" / "subidos" / f"{period}.json"
    assert marker.exists()
    data = json.loads(marker.read_text(encoding="utf-8"))
    assert data["days"] == ["2026-11-15", "2026-11-17"]


def test_build_day_tables_marks_sellers_and_drops_out_of_stock(tmp_path):
    repo = tmp_path
    dt = date(2026, 11, 15)
    from datetime import datetime, timezone
    import duckdb

    t1 = datetime(2026, 11, 15, 10, 0, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 11, 15, 10, 5, 0, tzinfo=timezone.utc)

    pv_rows = [
        {
            "sku_id": "P1",
            "seller_id": "1",
            "seller_name": "Plaza Vea",
            "availability_status": "in_stock",
            "selling_price": 10.0,
            "category_path": "/Abarrotes/Arroz/",
            "scraped_at": t1,
        },
        {
            "sku_id": "P2",
            "seller_id": "LUCNUTRITION",
            "seller_name": "LUC NUTRITION",
            "availability_status": "in_stock",
            "selling_price": 50.0,
            "category_path": "/Abarrotes/Arroz/",
            "scraped_at": t1,
        },
        {
            "sku_id": "P3",
            "seller_id": "1",
            "seller_name": "Plaza Vea",
            "availability_status": "out_of_stock",
            "selling_price": 12.0,
            "category_path": "/Abarrotes/Arroz/",
            "scraped_at": t1,
        },
        {
            "sku_id": "P4",
            "seller_id": "1",
            "seller_name": "Plaza Vea",
            "availability_status": "out_of_stock",
            "selling_price": 8.0,
            "category_path": "/Abarrotes/Arroz/",
            "scraped_at": t1,
        },
        {
            "sku_id": "P4",
            "seller_id": "1",
            "seller_name": "Plaza Vea",
            "availability_status": "in_stock",
            "selling_price": 8.0,
            "category_path": "/Abarrotes/Arroz/",
            "scraped_at": t2,
        },
    ]
    _write_test_bronze(repo, dt, "plazavea", pv_rows)

    tottus_rows = [
        {
            "sku_id": "T1",
            "seller_id": "TOTTUS_PERU",
            "seller_name": None,
            "list_price": None,
            "selling_price": 5.0,
            "availability_status": "in_stock",
            "category_path": "J0502050101",
            "query_term": "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?sortBy=x",
            "scraped_at": t1,
        }
    ]
    _write_test_bronze(repo, dt, "tottus", tottus_rows)

    counts = build_day_tables(repo, dt)
    assert counts["precios_rows"] == 4

    p_file = precios_path(repo, dt)
    con = duckdb.connect()
    rows = con.sql(
        f"""
        SELECT retailer, sku_id, seller_name, list_price, selling_price, es_marketplace, departamento
        FROM read_parquet('{p_file}')
        ORDER BY retailer, sku_id
        """
    ).fetchall()

    skus = [r[1] for r in rows]
    assert skus == ["P1", "P2", "P4", "T1"]

    by_sku = {r[1]: r for r in rows}
    assert by_sku["P1"][5] is False  # es_marketplace
    assert by_sku["P1"][6] == "Abarrotes"  # departamento

    assert by_sku["P2"][5] is True  # es_marketplace
    assert by_sku["P2"][6] == "Abarrotes"

    assert by_sku["P4"][5] is False

    assert by_sku["T1"][2] == "Tottus"  # seller_name
    assert by_sku["T1"][3] == 5.0  # list_price == selling_price
    assert by_sku["T1"][5] is False  # es_marketplace
    assert by_sku["T1"][6] == "Alimentos y bebidas"  # departamento


def test_build_day_tables_adds_gtin_and_accepts_old_productos_file(tmp_path):
    repo = tmp_path
    dt = date(2026, 11, 15)
    period = "2026-11_2026-12"
    import duckdb
    import pyarrow as pa
    import pyarrow.parquet as pq

    old_schema = pa.schema([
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
        pa.field("first_seen", pa.date32()),
        pa.field("last_seen", pa.date32()),
    ])
    old_file = productos_path(repo, period)
    old_file.parent.mkdir(parents=True, exist_ok=True)
    old_table = pa.Table.from_arrays(
        [
            pa.array(["metro"], type=pa.string()),
            pa.array(["old_1"], type=pa.string()),
            pa.array(["old_p1"], type=pa.string()),
            pa.array(["7750243071970"], type=pa.string()),
            pa.array(["Prod Old"], type=pa.string()),
            pa.array(["Gloria"], type=pa.string()),
            pa.array(["Lacteos"], type=pa.string()),
            pa.array(["un"], type=pa.string()),
            pa.array([1.0], type=pa.float64()),
            pa.array(["http://x"], type=pa.string()),
            pa.array([date(2026, 11, 1)], type=pa.date32()),
            pa.array([date(2026, 11, 1)], type=pa.date32()),
        ],
        schema=old_schema,
    )
    pq.write_table(old_table, old_file, compression="zstd")

    rows = [
        {"sku_id": "1", "ean": "7750243071970"},
        {"sku_id": "2", "ean": "2001234000000"},
    ]
    _write_test_bronze(repo, dt, "metro", rows)

    build_day_tables(repo, dt)

    prod_file = productos_path(repo, period)
    assert pq.read_schema(prod_file) == PRODUCTOS_SCHEMA

    con = duckdb.connect()
    res = con.sql(
        f"""
        SELECT sku_id, ean, gtin, gtin_interno
        FROM read_parquet('{prod_file}')
        WHERE sku_id IN ('1', '2')
        ORDER BY sku_id
        """
    ).fetchall()
    assert res[0] == ("1", "7750243071970", "07750243071970", False)
    assert res[1] == ("2", "2001234000000", "02001234000000", True)


def test_package_period_mixes_old_and_new_precios_schema(tmp_path):
    repo = tmp_path
    period = "2026-11_2026-12"
    d1 = date(2026, 11, 14)
    d2 = date(2026, 11, 15)
    import duckdb
    import pyarrow as pa
    import pyarrow.parquet as pq

    old_schema = pa.schema([
        pa.field("dt", pa.date32()),
        pa.field("retailer", pa.string()),
        pa.field("sku_id", pa.string()),
        pa.field("seller_name", pa.string()),
        pa.field("category_path", pa.string()),
        pa.field("list_price", pa.float64()),
        pa.field("selling_price", pa.float64()),
        pa.field("card_price", pa.float64()),
        pa.field("card_program", pa.string()),
        pa.field("promociones", pa.list_(pa.string())),
    ])
    p1_file = precios_path(repo, d1)
    p1_file.parent.mkdir(parents=True, exist_ok=True)
    t1 = pa.Table.from_arrays(
        [
            pa.array([d1], type=pa.date32()),
            pa.array(["metro"], type=pa.string()),
            pa.array(["S1"], type=pa.string()),
            pa.array(["Metro"], type=pa.string()),
            pa.array(["Cat"], type=pa.string()),
            pa.array([10.0], type=pa.float64()),
            pa.array([9.0], type=pa.float64()),
            pa.array([None], type=pa.float64()),
            pa.array([None], type=pa.string()),
            pa.array([[]], type=pa.list_(pa.string())),
        ],
        schema=old_schema,
    )
    pq.write_table(t1, p1_file, compression="zstd")

    _write_test_precios(
        repo,
        d2,
        [{"sku_id": "S2", "seller_id": "1", "es_marketplace": False, "departamento": "Lacteos"}],
    )
    _write_test_productos(repo, period, [{"sku_id": "S1"}, {"sku_id": "S2"}])

    pkg = package_period(repo, period)
    pkg_precios = pkg / f"precios_{period}.parquet"
    assert pq.read_schema(pkg_precios) == PRECIOS_SCHEMA

    con = duckdb.connect()
    rows = con.sql(
        f"""
        SELECT dt, sku_id, seller_id, es_marketplace, departamento
        FROM read_parquet('{pkg_precios}')
        ORDER BY dt
        """
    ).fetchall()
    assert len(rows) == 2
    assert rows[0] == (d1, "S1", None, None, None)
    assert rows[1] == (d2, "S2", "1", False, "Lacteos")



