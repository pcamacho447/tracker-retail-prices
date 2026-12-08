from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from analisis.auditoria_extraccion_lib import (
    ParsedPayloadPrices,
    ReviewRow,
    audit_bronze_vs_precios,
    build_today_review_list,
    classify_absolute_high_price,
    classify_unit_price_anomaly,
    iqr_upper_fence,
    modified_z_scores_log,
    parse_bronze_payload_prices,
    run_duckdb_forensics,
    sample_control_skus,
    wilson_ci,
    write_review_list_csv,
    write_review_list_md,
)


def _write_bronze_parquet(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    schema = pa.schema(
        [
            pa.field("retailer", pa.string()),
            pa.field("sku_id", pa.string()),
            pa.field("seller_id", pa.string()),
            pa.field("list_price", pa.float64()),
            pa.field("selling_price", pa.float64()),
            pa.field("card_price", pa.float64()),
            pa.field("measurement_unit", pa.string()),
            pa.field("unit_multiplier", pa.float64()),
            pa.field("raw_payload", pa.string()),
            pa.field("availability_status", pa.string()),
            pa.field("scraped_at", pa.timestamp("us", tz="UTC")),
        ]
    )
    table = pa.Table.from_pylist(rows, schema=schema)
    pq.write_table(table, str(path))


def test_parse_vtex_payload_extracts_seller_prices_and_multiplier() -> None:
    payload = json.dumps(
        {
            "productId": "1001",
            "items": [
                {
                    "itemId": "2823",
                    "measurementUnit": "kg",
                    "unitMultiplier": 0.1,
                    "sellers": [
                        {
                            "sellerId": "1",
                            "sellerDefault": True,
                            "commertialOffer": {
                                "ListPrice": 4.79,
                                "Price": 4.19,
                            },
                        },
                        {
                            "sellerId": "mkt",
                            "sellerDefault": False,
                            "commertialOffer": {
                                "ListPrice": 6.50,
                                "Price": 5.90,
                            },
                        },
                    ],
                }
            ],
        }
    )

    res_own = parse_bronze_payload_prices("wong", "2823", "1", payload)
    assert isinstance(res_own, ParsedPayloadPrices)
    assert res_own.seller_found is True
    assert res_own.parse_error is None
    assert res_own.list_price == pytest.approx(4.79)
    assert res_own.selling_price == pytest.approx(4.19)
    assert res_own.unit_multiplier == pytest.approx(0.1)
    assert res_own.measurement_unit == "kg"

    res_mkt = parse_bronze_payload_prices("wong", "2823", "mkt", payload)
    assert res_mkt.seller_found is True
    assert res_mkt.parse_error is None
    assert res_mkt.list_price == pytest.approx(6.50)
    assert res_mkt.selling_price == pytest.approx(5.90)
    assert res_mkt.unit_multiplier == pytest.approx(0.1)
    assert res_mkt.measurement_unit == "kg"


def test_parse_falabella_payload_handles_commas_event_price_and_missing_normal() -> None:
    payload = json.dumps(
        {
            "skuId": "127741183",
            "prices": [
                {"type": "internetPrice", "price": ["1,299.50"]},
                {"type": "eventPrice", "price": ["1,199.00"]},
            ],
        }
    )

    res = parse_bronze_payload_prices("tottus", "127741183", "TOTTUS_PERU", payload)
    assert res.selling_price == pytest.approx(1199.0)
    assert res.list_price is None
    assert res.parse_error is None
    assert res.seller_found is True


def test_audit_bronze_vs_precios_ignores_expected_list_price_fill_and_flags_real_mismatch(
    tmp_path: Path,
) -> None:
    bronze_dt_dir = tmp_path / "bronze" / "dt=2026-12-01"
    ts = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)

    tottus_payload = json.dumps(
        {
            "skuId": "t1",
            "prices": [{"type": "internetPrice", "price": ["25.50"]}],
        }
    )
    wong_payload = json.dumps(
        {
            "items": [
                {
                    "itemId": "w1",
                    "measurementUnit": "un",
                    "unitMultiplier": 1.0,
                    "sellers": [
                        {
                            "sellerId": "1",
                            "sellerDefault": True,
                            "commertialOffer": {"ListPrice": 59.90, "Price": 49.90},
                        }
                    ],
                }
            ]
        }
    )
    inv_payload = json.dumps(
        {
            "items": [
                {
                    "itemId": "m1",
                    "measurementUnit": "un",
                    "unitMultiplier": 1.0,
                    "sellers": [
                        {
                            "sellerId": "1",
                            "sellerDefault": True,
                            "commertialOffer": {"ListPrice": 10.00, "Price": 12.50},
                        }
                    ],
                }
            ]
        }
    )

    _write_bronze_parquet(
        bronze_dt_dir / "retailer=tottus" / "part-00000.parquet",
        [
            {
                "retailer": "tottus",
                "sku_id": "t1",
                "seller_id": "TOTTUS_PERU",
                "list_price": None,
                "selling_price": 25.50,
                "card_price": None,
                "measurement_unit": None,
                "unit_multiplier": None,
                "raw_payload": tottus_payload,
                "availability_status": "in_stock",
                "scraped_at": ts,
            }
        ],
    )
    _write_bronze_parquet(
        bronze_dt_dir / "retailer=wong" / "part-00000.parquet",
        [
            {
                "retailer": "wong",
                "sku_id": "w1",
                "seller_id": "1",
                "list_price": 59.90,
                "selling_price": 49.90,
                "card_price": None,
                "measurement_unit": "un",
                "unit_multiplier": 1.0,
                "raw_payload": wong_payload,
                "availability_status": "in_stock",
                "scraped_at": ts,
            }
        ],
    )
    _write_bronze_parquet(
        bronze_dt_dir / "retailer=metro" / "part-00000.parquet",
        [
            {
                "retailer": "metro",
                "sku_id": "m1",
                "seller_id": "1",
                "list_price": 10.00,
                "selling_price": 12.50,
                "card_price": None,
                "measurement_unit": "un",
                "unit_multiplier": 1.0,
                "raw_payload": inv_payload,
                "availability_status": "in_stock",
                "scraped_at": ts,
            }
        ],
    )

    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE precios (
            dt DATE,
            retailer VARCHAR,
            sku_id VARCHAR,
            list_price DOUBLE,
            selling_price DOUBLE,
            card_price DOUBLE,
            seller_id VARCHAR,
            es_marketplace BOOLEAN
        );
        INSERT INTO precios VALUES
            (DATE '2026-12-01', 'tottus', 't1', 25.50, 25.50, NULL, 'TOTTUS_PERU', false),
            (DATE '2026-12-01', 'wong',   'w1', 59.90, 4990.0, NULL, '1', false),
            (DATE '2026-12-01', 'metro',  'm1', 10.00, 12.50, NULL, '1', false);
        """
    )

    res = audit_bronze_vs_precios(con, bronze_dt_dir, target_dt="2026-12-01", tol=0.01)

    assert res["total_audited"] == 3
    assert res["payload_vs_bronze_mismatches"] == 0
    assert res["bronze_vs_precios_mismatches"] == 1
    assert res["list_price_fill_ignored"] == 1
    assert res["inversions_selling_gt_list"] == 2

    assert res["by_retailer"]["tottus"]["bronze_vs_precios_mismatches"] == 0
    assert res["by_retailer"]["tottus"]["payload_vs_bronze_mismatches"] == 0
    assert res["by_retailer"]["tottus"]["list_price_fill_ignored"] == 1

    assert res["by_retailer"]["wong"]["bronze_vs_precios_mismatches"] == 1
    assert res["by_retailer"]["metro"]["inversions_selling_gt_list"] == 1

    wong_diffs = [
        d for d in res["discrepancias"] if d["retailer"] == "wong" and d["sku_id"] == "w1"
    ]
    assert len(wong_diffs) == 2
    wong_selling_diff = [d for d in wong_diffs if d["campo"] == "selling_price"]
    assert len(wong_selling_diff) == 1
    assert wong_selling_diff[0]["valor_payload"] == pytest.approx(49.90)
    assert wong_selling_diff[0]["valor_bronze"] == pytest.approx(49.90)
    assert wong_selling_diff[0]["valor_precios"] == pytest.approx(4990.0)

    inv_diffs = [
        d for d in res["discrepancias"] if d["retailer"] == "metro" and d["sku_id"] == "m1"
    ]
    assert len(inv_diffs) == 1
    assert "inversion" in inv_diffs[0]["campo"]


def test_audit_bronze_vs_precios_deduplicates_latest_excludes_oos_and_uses_best_payload(
    tmp_path: Path,
) -> None:
    bronze_dt_dir = tmp_path / "bronze" / "dt=2026-12-01"
    ts_old = datetime(2026, 12, 1, 8, 0, 0, tzinfo=timezone.utc)
    ts_new = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)

    tottus_payload = json.dumps(
        {
            "skuId": "t_dup",
            "prices": [
                {"type": "normalPrice", "price": ["15.00"]},
                {"type": "internetPrice", "price": ["12.00"]},
            ],
        }
    )
    oos_payload = json.dumps(
        {
            "items": [
                {
                    "itemId": "w_oos",
                    "measurementUnit": "un",
                    "unitMultiplier": 1.0,
                    "sellers": [
                        {
                            "sellerId": "1",
                            "sellerDefault": True,
                            "commertialOffer": {"ListPrice": 10.0, "Price": 10.0},
                        }
                    ],
                }
            ]
        }
    )

    # t_dup: older row has raw_payload, newer row has raw_payload=None (duplicate payload)
    _write_bronze_parquet(
        bronze_dt_dir / "retailer=tottus" / "part-00000.parquet",
        [
            {
                "retailer": "tottus",
                "sku_id": "t_dup",
                "seller_id": "TOTTUS_PERU",
                "list_price": 15.0,
                "selling_price": 12.0,
                "card_price": None,
                "measurement_unit": None,
                "unit_multiplier": None,
                "raw_payload": tottus_payload,
                "availability_status": "in_stock",
                "scraped_at": ts_old,
            },
            {
                "retailer": "tottus",
                "sku_id": "t_dup",
                "seller_id": "TOTTUS_PERU",
                "list_price": 15.0,
                "selling_price": 12.0,
                "card_price": None,
                "measurement_unit": None,
                "unit_multiplier": None,
                "raw_payload": None,
                "availability_status": "in_stock",
                "scraped_at": ts_new,
            },
        ],
    )
    # w_oos: in_stock earlier, out_of_stock later -> must be excluded from audited rows
    _write_bronze_parquet(
        bronze_dt_dir / "retailer=wong" / "part-00000.parquet",
        [
            {
                "retailer": "wong",
                "sku_id": "w_oos",
                "seller_id": "1",
                "list_price": 10.0,
                "selling_price": 10.0,
                "card_price": None,
                "measurement_unit": "un",
                "unit_multiplier": 1.0,
                "raw_payload": oos_payload,
                "availability_status": "in_stock",
                "scraped_at": ts_old,
            },
            {
                "retailer": "wong",
                "sku_id": "w_oos",
                "seller_id": "1",
                "list_price": 10.0,
                "selling_price": 10.0,
                "card_price": None,
                "measurement_unit": "un",
                "unit_multiplier": 1.0,
                "raw_payload": oos_payload,
                "availability_status": "out_of_stock",
                "scraped_at": ts_new,
            },
        ],
    )

    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE precios (
            dt DATE,
            retailer VARCHAR,
            sku_id VARCHAR,
            list_price DOUBLE,
            selling_price DOUBLE,
            card_price DOUBLE,
            seller_id VARCHAR,
            es_marketplace BOOLEAN
        );
        INSERT INTO precios VALUES
            (DATE '2026-12-01', 'tottus', 't_dup', 15.0, 12.0, NULL, 'TOTTUS_PERU', false);
        """
    )

    res = audit_bronze_vs_precios(con, bronze_dt_dir, target_dt="2026-12-01", tol=0.01)
    assert res["total_audited"] == 1
    assert res["total_matched"] == 1
    assert res["parse_errors"] == 0
    assert res["payload_vs_bronze_mismatches"] == 0
    assert res["bronze_vs_precios_mismatches"] == 0
    assert res["discrepancias"] == []


def test_modified_z_scores_log_handles_degenerate_mad_zero() -> None:
    degenerate = modified_z_scores_log([10.0, 10.0, 10.0, 10.0, 999.0])
    assert degenerate == [None, None, None, None, None]

    dispersed = modified_z_scores_log([10.0, 12.0, 15.0, 18.0, 20.0, 5000.0])
    assert len(dispersed) == 6
    assert all(z is not None for z in dispersed)
    assert dispersed[-1] is not None and dispersed[-1] > 3.5

    assert modified_z_scores_log([]) == []
    with_non_positive = modified_z_scores_log([0.0, -5.0, 10.0, 12.0, 15.0, 20.0, 5000.0])
    assert with_non_positive[0] is None
    assert with_non_positive[1] is None
    assert with_non_positive[-1] is not None and with_non_positive[-1] > 3.5


def test_iqr_upper_fence_linear_interpolation_and_min_length() -> None:
    assert iqr_upper_fence([10.0, 20.0, 30.0]) is None
    # For [10, 20, 30, 40]: Q1 = 17.5, Q3 = 32.5, IQR = 15.0 -> fence(k=3.0) = 77.5
    assert iqr_upper_fence([40.0, 10.0, 30.0, 20.0], k=3.0) == pytest.approx(77.5)
    assert iqr_upper_fence([10.0, 20.0, 30.0, 40.0], k=1.5) == pytest.approx(55.0)


def test_wilson_ci_bounds() -> None:
    lo, hi = wilson_ci(38, 40)
    assert 0.83 < lo < 0.85
    assert 0.98 < hi < 0.995
    assert wilson_ci(0, 0) == (0.0, 0.0)


def test_classify_unit_price_anomaly_all_four_root_causes() -> None:
    cases = [
        ("Harina de Arroz Costeño 1 g", 9.9, 9900.0, "kg", 0.001, 1, "typo_unidad_retailer"),
        (
            "Quitamanchas Líquido Sapolio Ropa Color 3.785 ml",
            34.9,
            9220.6,
            "L",
            0.003785,
            1,
            "typo_unidad_retailer",
        ),
        (
            "Pisco CUATRO GALLOS Italia Botella 1.75ml",
            79.9,
            45657.1,
            "L",
            0.00175,
            1,
            "typo_unidad_retailer",
        ),
        (
            "Endulzante Con Sucralosa Cuisine&Co Caja 200 Sobres de 1 gr c/u",
            33.2,
            33200.0,
            "kg",
            0.001,
            1,
            "bug_parser_multipack",
        ),
        (
            "Pack Alimento Húmedo DOG CHOW 85g x3un",
            46.75,
            550.0,
            "kg",
            0.085,
            3,
            "bug_parser_multipack",
        ),
        ("Zinc 30Mg Mason Natural 100Tab", 63.9, 2130000.0, "kg", 3e-05, 1, "bug_parser_dosis_mg"),
        (
            "Azafrán Hebra Carmencita Contenido 0.375 g",
            25.9,
            69066.7,
            "kg",
            0.000375,
            1,
            "formato_pequeno_legitimo",
        ),
        ("Sérum Facial ISDIN 30ml", 299.9, 9996.7, "L", 0.03, 1, "formato_pequeno_legitimo"),
        ("Producto Desconocido Extraño 500g", 600.0, 1200.0, "kg", 0.5, 1, "precio_unitario_revision"),
    ]
    for raw_name, selling_price, ppu, medida_base, factor_base, unidades, expected in cases:
        code, expl = classify_unit_price_anomaly(
            raw_name, selling_price, ppu, medida_base, factor_base, unidades
        )
        assert code == expected, f"Failed for {raw_name}: got {code} ({expl})"
        assert isinstance(expl, str) and len(expl) > 0


def test_classify_absolute_high_price_separates_miscategorized_luxury_and_marketplace() -> None:
    c1, e1 = classify_absolute_high_price(
        "Shampoo Head & Shoulders 180ml",
        "Cuidado Personal y Salud",
        None,
        9899.0,
        es_marketplace=True,
    )
    assert c1 == "marketplace_absurdo"
    assert e1

    c2, e2 = classify_absolute_high_price(
        "Cama Europea Pocket Max King 2 Plazas",
        "Higiene, Salud y Belleza",
        "/Higiene, Salud y Belleza/Cuidado Facial y Corporal/Cremas Corporales/",
        1399.0,
        es_marketplace=False,
    )
    assert c2 == "mal_categorizado"
    assert e2

    c3, e3 = classify_absolute_high_price(
        "Vino Tinto Tempranillo Vega Sicilia Único 750ml",
        "Cervezas, Vinos y Licores",
        None,
        4399.0,
        es_marketplace=False,
    )
    assert c3 == "lujo_o_electro_legitimo"
    assert e3

    c4, e4 = classify_absolute_high_price(
        "Televisor OLED 65 Pulgadas 4K",
        "Tecnología",
        None,
        5999.0,
        es_marketplace=True,
    )
    assert c4 == "marketplace_extremo"
    assert e4

    c5, e5 = classify_absolute_high_price(
        "Artículo Inusual Sin Clasificación Clara",
        "Abarrotes",
        None,
        1500.0,
        es_marketplace=False,
    )
    assert c5 == "canal_propio_revision"
    assert e5


@pytest.fixture
def synthetic_duckdb() -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB with the 8 minimal views consumed by run_duckdb_forensics."""
    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE _raw_precios (
            dt DATE,
            retailer VARCHAR,
            sku_id VARCHAR,
            seller_name VARCHAR,
            category_path VARCHAR,
            list_price DOUBLE,
            selling_price DOUBLE,
            card_price DOUBLE,
            card_program VARCHAR,
            promociones VARCHAR[],
            seller_id VARCHAR,
            es_marketplace BOOLEAN,
            departamento VARCHAR
        );
        CREATE TABLE _raw_productos (
            retailer VARCHAR,
            sku_id VARCHAR,
            product_id VARCHAR,
            ean VARCHAR,
            raw_name VARCHAR,
            brand VARCHAR,
            category_path VARCHAR,
            measurement_unit VARCHAR,
            unit_multiplier DOUBLE,
            product_url VARCHAR,
            first_seen DATE,
            last_seen DATE,
            gtin VARCHAR,
            gtin_interno BOOLEAN
        );
        CREATE TABLE _raw_fichas (
            retailer VARCHAR,
            sku_id VARCHAR,
            marca_norm VARCHAR,
            combo BOOLEAN,
            al_peso BOOLEAN,
            unidades BIGINT,
            contenido_total DOUBLE,
            contenido_unidad_base VARCHAR,
            medida_base VARCHAR,
            factor_base DOUBLE,
            envase VARCHAR,
            estado_ficha VARCHAR
        );
        CREATE TABLE _raw_bridge (
            retailer VARCHAR,
            sku_id VARCHAR,
            trade_item_id VARCHAR,
            match_method VARCHAR
        );
        CREATE TABLE _raw_equivalentes (
            dt DATE,
            comparison_group_id VARCHAR,
            group_code VARCHAR,
            category_id VARCHAR,
            group_description VARCHAR,
            comparison_unit VARCHAR,
            trade_item_id VARCHAR,
            marca_norm VARCHAR,
            descripcion_canonica VARCHAR,
            retailer VARCHAR,
            sku_id VARCHAR,
            selling_price DOUBLE,
            card_price DOUBLE,
            contenido_total DOUBLE,
            contenido_unidad_base VARCHAR,
            medida_base VARCHAR,
            precio_por_unidad_base DOUBLE
        );

        INSERT INTO _raw_precios VALUES
            -- 2026-11-26, 2026-11-27, 2026-11-29, 2026-11-30, 2026-12-01 (2026-11-28 missing!)
            (DATE '2026-11-15', 'plazavea', 'pv_jump', 'PlazaVea', '/Abarrotes/', 10.0, 10.0, NULL, NULL, NULL, '1', false, 'Abarrotes'),
            (DATE '2026-11-26', 'plazavea', 'pv_jump', 'PlazaVea', '/Abarrotes/', 10.0, 10.0, NULL, NULL, NULL, '1', false, 'Abarrotes'),
            (DATE '2026-11-27', 'plazavea', 'pv_jump', 'PlazaVea', '/Abarrotes/', 10.0, 10.0, NULL, NULL, NULL, '1', false, 'Abarrotes'),
            (DATE '2026-11-29', 'plazavea', 'pv_jump', 'PlazaVea', '/Abarrotes/', 10.0, 10.0, NULL, NULL, NULL, '1', false, 'Abarrotes'),
            (DATE '2026-11-30', 'plazavea', 'pv_jump', 'PlazaVea', '/Abarrotes/', 30.0, 30.0, NULL, NULL, NULL, '1', false, 'Abarrotes'),
            (DATE '2026-12-01', 'plazavea', 'pv_jump', 'PlazaVea', '/Abarrotes/', 30.0, 30.0, NULL, NULL, NULL, '1', false, 'Abarrotes'),
            -- Harina 1 g (typo_unidad_retailer)
            (DATE '2026-12-01', 'plazavea', 'pv_harina', 'PlazaVea', '/Abarrotes/', 9.9, 9.9, NULL, NULL, NULL, '1', false, 'Abarrotes'),
            -- Normal Abarrotes SKUs on 2026-12-01 for MAD baseline
            (DATE '2026-12-01', 'plazavea', 'pv_n1', 'PlazaVea', '/Abarrotes/', 8.0, 8.0, NULL, NULL, NULL, '1', false, 'Abarrotes'),
            (DATE '2026-12-01', 'plazavea', 'pv_n2', 'PlazaVea', '/Abarrotes/', 12.0, 12.0, NULL, NULL, NULL, '1', false, 'Abarrotes'),
            (DATE '2026-12-01', 'plazavea', 'pv_n3', 'PlazaVea', '/Abarrotes/', 15.0, 15.0, NULL, NULL, NULL, '1', false, 'Abarrotes'),
            (DATE '2026-12-01', 'plazavea', 'pv_n4', 'PlazaVea', '/Abarrotes/', 18.0, 18.0, NULL, NULL, NULL, '1', false, 'Abarrotes'),
            -- Absolute high price own channel
            (DATE '2026-12-01', 'plazavea', 'pv_cama', 'PlazaVea', '/Higiene/Cremas/', 1399.0, 1399.0, NULL, NULL, NULL, '1', false, 'Higiene, Salud y Belleza'),
            -- Extreme marketplace price
            (DATE '2026-12-01', 'plazavea', 'pv_mkt', 'SellerX', '/Cuidado Personal/', 9899.0, 9899.0, NULL, NULL, NULL, '99', true, 'Cuidado Personal y Salud'),
            -- al_peso SKU (unit_multiplier = 0.1)
            (DATE '2026-12-01', 'wong', 'w_peso', 'Wong', '/Quesos/', 8.5, 8.5, NULL, NULL, NULL, '1', false, 'Quesos y Fiambres'),
            -- mismo_producto 2.5x gap between plazavea (20.0) and wong (50.0)
            (DATE '2026-12-01', 'plazavea', 'pv_gap', 'PlazaVea', '/Lácteos/', 20.0, 20.0, NULL, NULL, NULL, '1', false, 'Lácteos'),
            (DATE '2026-12-01', 'wong', 'w_gap', 'Wong', '/Lácteos/', 50.0, 50.0, NULL, NULL, NULL, '1', false, 'Lácteos'),
            -- NULL es_marketplace row
            (DATE '2026-12-01', 'tottus', 't_null_mkt', NULL, '/Abarrotes/', 14.0, 14.0, NULL, NULL, NULL, NULL, NULL, 'Abarrotes');

        INSERT INTO _raw_productos VALUES
            ('plazavea', 'pv_jump', 'p1', '7750001', 'Aceite Vegetal 1L', 'Primor', '/Abarrotes/', 'un', 1.0, 'https://plazavea.com/p1', DATE '2026-11-15', DATE '2026-12-01', '7750001', false),
            ('plazavea', 'pv_harina', 'p2', '7750002', 'Harina de Arroz Costeño 1 g', 'Costeño', '/Abarrotes/', 'un', 1.0, 'https://plazavea.com/p2', DATE '2026-12-01', DATE '2026-12-01', '7750002', false),
            ('plazavea', 'pv_n1', 'p3', '7750003', 'Arroz Extra 1kg', 'Costeño', '/Abarrotes/', 'un', 1.0, 'https://plazavea.com/p3', DATE '2026-12-01', DATE '2026-12-01', '7750003', false),
            ('plazavea', 'pv_n2', 'p4', '7750004', 'Azúcar Rubia 1kg', 'Cartavio', '/Abarrotes/', 'un', 1.0, 'https://plazavea.com/p4', DATE '2026-12-01', DATE '2026-12-01', '7750004', false),
            ('plazavea', 'pv_n3', 'p5', '7750005', 'Fideos Tallarín 1kg', 'Don Vittorio', '/Abarrotes/', 'un', 1.0, 'https://plazavea.com/p5', DATE '2026-12-01', DATE '2026-12-01', '7750005', false),
            ('plazavea', 'pv_n4', 'p6', '7750006', 'Avena Clásica 1kg', 'Quaker', '/Abarrotes/', 'un', 1.0, 'https://plazavea.com/p6', DATE '2026-12-01', DATE '2026-12-01', '7750006', false),
            ('plazavea', 'pv_cama', 'p7', '7750007', 'Cama Europea Pocket Max King 2 Plazas', 'Paraíso', '/Higiene/Cremas/', 'un', 1.0, 'https://plazavea.com/p7', DATE '2026-12-01', DATE '2026-12-01', '7750007', false),
            ('plazavea', 'pv_mkt', 'p8', '7750008', 'Shampoo Head & Shoulders 180ml', 'H&S', '/Cuidado Personal/', 'un', 1.0, 'https://plazavea.com/p8', DATE '2026-12-01', DATE '2026-12-01', '7750008', false),
            ('wong', 'w_peso', 'p9', '7750009', 'Queso Edam x 100g', 'Bonlé', '/Quesos/', 'kg', 0.1, 'https://wong.pe/p9', DATE '2026-12-01', DATE '2026-12-01', '7750009', false),
            ('plazavea', 'pv_gap', 'p10', '7750010', 'Leche Evaporada Pack', 'Gloria', '/Lácteos/', 'un', 1.0, 'https://plazavea.com/p10', DATE '2026-12-01', DATE '2026-12-01', '7750010', false),
            ('wong', 'w_gap', 'p11', '7750010', 'Leche Evaporada Pack', 'Gloria', '/Lácteos/', 'un', 1.0, 'https://wong.pe/p11', DATE '2026-12-01', DATE '2026-12-01', '7750010', false),
            ('tottus', 't_null_mkt', 'p12', '7750012', 'Galleta Soda Pack', 'San Jorge', '/Abarrotes/', NULL, NULL, 'https://tottus.com.pe/p12', DATE '2026-12-01', DATE '2026-12-01', '7750012', false);

        INSERT INTO _raw_fichas VALUES
            ('plazavea', 'pv_jump', 'Primor', false, false, 1, 1000.0, 'ml', 'L', 1.0, 'botella', 'ok'),
            ('plazavea', 'pv_harina', 'Costeño', false, false, 1, 1.0, 'g', 'kg', 0.001, 'bolsa', 'ok'),
            ('plazavea', 'pv_n1', 'Costeño', false, false, 1, 1000.0, 'g', 'kg', 1.0, 'bolsa', 'ok'),
            ('plazavea', 'pv_n2', 'Cartavio', false, false, 1, 1000.0, 'g', 'kg', 1.0, 'bolsa', 'ok'),
            ('plazavea', 'pv_n3', 'Don Vittorio', false, false, 1, 1000.0, 'g', 'kg', 1.0, 'bolsa', 'ok'),
            ('plazavea', 'pv_n4', 'Quaker', false, false, 1, 1000.0, 'g', 'kg', 1.0, 'bolsa', 'ok'),
            ('wong', 'w_peso', 'Bonlé', false, true, 1, 100.0, 'g', 'kg', 0.1, 'granel', 'ok'),
            ('plazavea', 'pv_gap', 'Gloria', false, false, 1, 1000.0, 'ml', 'L', 1.0, 'lata', 'ok'),
            ('wong', 'w_gap', 'Gloria', false, false, 1, 1000.0, 'ml', 'L', 1.0, 'lata', 'ok');

        INSERT INTO _raw_bridge VALUES
            ('plazavea', 'pv_gap', 'ti_gap', 'gtin'),
            ('wong', 'w_gap', 'ti_gap', 'gtin');

        INSERT INTO _raw_equivalentes VALUES
            -- Same group_code with kg, plus an extreme outlier (pv_harina = 9900)
            (DATE '2026-12-01', 'cg_harina', 'harina:arroz', 'cat1', 'Harina', 'kg', 'ti_h1', 'Costeño', 'Harina 1kg', 'plazavea', 'pv_n1', 8.0, NULL, 1000.0, 'g', 'kg', 8.0),
            (DATE '2026-12-01', 'cg_harina', 'harina:arroz', 'cat1', 'Harina', 'kg', 'ti_h2', 'Cartavio', 'Harina 1kg B', 'plazavea', 'pv_n2', 12.0, NULL, 1000.0, 'g', 'kg', 12.0),
            (DATE '2026-12-01', 'cg_harina', 'harina:arroz', 'cat1', 'Harina', 'kg', 'ti_h3', 'Don Vittorio', 'Harina 1kg C', 'plazavea', 'pv_n3', 15.0, NULL, 1000.0, 'g', 'kg', 15.0),
            (DATE '2026-12-01', 'cg_harina', 'harina:arroz', 'cat1', 'Harina', 'kg', 'ti_h4', 'Quaker', 'Harina 1kg D', 'plazavea', 'pv_n4', 18.0, NULL, 1000.0, 'g', 'kg', 18.0),
            (DATE '2026-12-01', 'cg_harina', 'harina:arroz', 'cat1', 'Harina', 'kg', 'ti_h5', 'Costeño', 'Harina 1 g', 'plazavea', 'pv_harina', 9.9, NULL, 1.0, 'g', 'kg', 9900.0),
            -- Different medida_base (L) that must not be mixed with kg
            (DATE '2026-12-01', 'cg_aceite', 'aceite:vegetal', 'cat2', 'Aceite', 'L', 'ti_a1', 'Primor', 'Aceite 1L', 'plazavea', 'pv_jump', 30.0, NULL, 1000.0, 'ml', 'L', 30.0);

        CREATE VIEW precios AS SELECT * FROM _raw_precios;
        CREATE VIEW productos AS SELECT * FROM _raw_productos;
        CREATE VIEW fichas AS SELECT * FROM _raw_fichas;
        CREATE VIEW bridge_sku_trade_item AS SELECT * FROM _raw_bridge;
        CREATE VIEW equivalentes AS SELECT * FROM _raw_equivalentes;

        CREATE VIEW precio_unitario AS
        SELECT
            p.dt,
            p.retailer,
            p.sku_id,
            p.departamento,
            p.es_marketplace,
            p.selling_price,
            p.list_price,
            p.card_price,
            f.marca_norm,
            f.combo,
            f.al_peso,
            f.unidades,
            f.contenido_total,
            f.contenido_unidad_base,
            f.medida_base,
            f.factor_base,
            f.envase,
            f.estado_ficha,
            CASE
                WHEN COALESCE(f.combo, false) THEN NULL
                WHEN p.selling_price IS NULL OR p.selling_price <= 0 THEN NULL
                WHEN f.factor_base IS NULL OR f.factor_base <= 0 THEN NULL
                ELSE ROUND(p.selling_price / f.factor_base, 4)
            END AS precio_por_unidad_base
        FROM precios p
        LEFT JOIN fichas f USING (retailer, sku_id);

        CREATE VIEW mismo_producto AS
        SELECT
            p.dt,
            b.trade_item_id,
            'Gloria' AS marca_norm,
            'Leche Evaporada Pack' AS descripcion_canonica,
            'vigente' AS estado_trade_item,
            count(DISTINCT p.retailer) AS n_tiendas,
            count(*) AS n_skus,
            list(DISTINCT p.retailer ORDER BY p.retailer) AS tiendas,
            min(p.selling_price) AS precio_min,
            max(p.selling_price) AS precio_max,
            ROUND((max(p.selling_price) - min(p.selling_price)) / NULLIF(min(p.selling_price), 0) * 100.0, 2) AS brecha_pct
        FROM precios p
        JOIN bridge_sku_trade_item b USING (retailer, sku_id)
        WHERE NOT COALESCE(p.es_marketplace, false)
        GROUP BY p.dt, b.trade_item_id
        HAVING count(DISTINCT p.retailer) >= 2;

        CREATE VIEW auditoria_ofertas_30d AS
        SELECT
            dt,
            retailer,
            sku_id,
            list_price,
            selling_price,
            CAST(12 AS BIGINT) AS n_obs_30d,
            selling_price AS mediana_30d,
            list_price AS min_list_prev_7d,
            0.0 AS list_price_inflado_pct,
            0.0 AS selling_vs_mediana_30d_pct,
            (list_price > selling_price + 0.005) AS es_descuento_ficticio
        FROM precios
        WHERE NOT COALESCE(es_marketplace, false);
        """
    )
    return con


def test_run_duckdb_forensics_separates_null_marketplace_as_desconocido(
    synthetic_duckdb: duckdb.DuckDBPyConnection,
) -> None:
    res = run_duckdb_forensics(
        synthetic_duckdb, window_start="2026-11-26", target_dt="2026-12-01"
    )
    cobertura = res["cobertura"]

    assert "2026-11-28" in cobertura["huecos"]
    by_canal = cobertura["resumen_target_dt_canal"]
    assert by_canal["desconocido"] == 1
    assert by_canal["marketplace"] == 1
    assert by_canal["propio"] == 10

    tottus_rows = [
        r
        for r in cobertura["conteos_por_dt_retailer_canal"]
        if r["dt"] == "2026-12-01" and r["retailer"] == "tottus"
    ]
    assert len(tottus_rows) == 1
    assert tottus_rows[0]["canal"] == "desconocido"
    assert tottus_rows[0]["n_rows"] == 1
    assert res["cifras"]["cobertura_target_desconocido"] == 1
    assert res["cifras"]["cobertura_target_marketplace"] == 1


def test_run_duckdb_forensics_detects_unit_price_al_peso_jumps_and_gaps(
    synthetic_duckdb: duckdb.DuckDBPyConnection,
) -> None:
    res = run_duckdb_forensics(
        synthetic_duckdb, window_start="2026-11-26", target_dt="2026-12-01"
    )

    assert set(res.keys()) == {
        "cobertura",
        "absolutos",
        "precio_unitario",
        "al_peso",
        "dinamica_y_brechas",
        "cifras",
    }

    # Eje 1: absolutos (mal_categorizado own-channel + marketplace_absurdo)
    propio_extremos = res["absolutos"]["propio_extremos"]
    assert any(
        r["sku_id"] == "pv_cama" and r["causa_code"] == "mal_categorizado"
        for r in propio_extremos
    )
    mkt_extremos = res["absolutos"]["marketplace_extremos"]
    assert any(
        r["sku_id"] == "pv_mkt" and r["causa_code"] == "marketplace_absurdo"
        for r in mkt_extremos
    )

    # Eje 2: precio_unitario (Harina 1 g -> 9900 + equivalentes outlier + sensibilidad)
    pu = res["precio_unitario"]
    assert any(
        r["sku_id"] == "pv_harina" and r["causa_code"] == "typo_unidad_retailer"
        for r in pu["extremos"]
    )
    assert any(
        r["sku_id"] == "pv_harina" and r["medida_base"] == "kg"
        for r in pu["equivalentes_outliers"]
    )
    sens_kg = pu["sensibilidad"]["por_medida_base"]["kg"]
    assert sens_kg["antes"]["p99"] > sens_kg["despues"]["p99"]
    assert sens_kg["n_excluidos"] == 1

    # Eje 3: al_peso (unit_multiplier = 0.1)
    al_peso = res["al_peso"]
    assert any(
        g["retailer"] == "wong"
        and g["measurement_unit"] == "kg"
        and g["unit_multiplier"] == pytest.approx(0.1)
        and g["n_skus"] == 1
        for g in al_peso["grupos"]
    )

    # Eje 4: dinamica_y_brechas (3.0x jump + 2.5x mismo_producto gap)
    dyn = res["dinamica_y_brechas"]
    jumps = [j for j in dyn["saltos_temporales"] if j["sku_id"] == "pv_jump"]
    assert len(jumps) == 1
    assert jumps[0]["ratio_max_min"] == pytest.approx(3.0)
    assert jumps[0]["mediana_historica"] == pytest.approx(10.0)
    assert jumps[0]["activo_target_dt"] is True

    gaps = [g for g in dyn["brechas_mismo_producto"] if g["trade_item_id"] == "ti_gap"]
    assert len(gaps) == 1
    assert gaps[0]["ratio_max_min"] == pytest.approx(2.5)
    detalle_by_ret = {d["retailer"]: d for d in gaps[0]["tiendas_detalle"]}
    assert detalle_by_ret["plazavea"]["sku_id"] == "pv_gap"
    assert detalle_by_ret["plazavea"]["product_url"] == "https://plazavea.com/p10"
    assert detalle_by_ret["wong"]["sku_id"] == "w_gap"
    assert detalle_by_ret["wong"]["product_url"] == "https://wong.pe/p11"

    assert len(dyn["ofertas_30d_diario"]) >= 1

    # Eje 5: cifras flat scalars
    cifras = res["cifras"]
    assert all(isinstance(v, (int, float, str, bool)) for v in cifras.values())
    assert cifras["pu_causa_typo_unidad_retailer"] == 1
    assert cifras["al_peso_total_skus"] == 1
    assert cifras["dinamica_saltos_2x_ventana"] >= 1
    assert cifras["brechas_mismo_producto_gt_2x"] == 1


def test_build_today_review_list_excludes_non_today_skus_and_deduplicates_priority(
    synthetic_duckdb: duckdb.DuckDBPyConnection,
) -> None:
    # Add a SKU that only existed on 2026-11-30 (must be excluded from 2026-12-01 list)
    # and make pv_harina also have a 3x jump so it triggers both UNITARIO_EXTREMO (P0) and SALTO_TEMPORAL (P1).
    synthetic_duckdb.execute(
        """
        INSERT INTO _raw_precios VALUES
            (DATE '2026-11-29', 'metro', 'm_only_yesterday', 'Metro', '/Abarrotes/', 10.0, 10.0, NULL, NULL, NULL, '1', false, 'Abarrotes'),
            (DATE '2026-11-30', 'metro', 'm_only_yesterday', 'Metro', '/Abarrotes/', 1500.0, 1500.0, NULL, NULL, NULL, '1', false, 'Abarrotes'),
            (DATE '2026-11-30', 'plazavea', 'pv_harina', 'PlazaVea', '/Abarrotes/', 3.0, 3.0, NULL, NULL, NULL, '1', false, 'Abarrotes');
        INSERT INTO _raw_productos VALUES
            ('metro', 'm_only_yesterday', 'p_yest', '7759999', 'Producto Solo Ayer', 'MarcaX', '/Abarrotes/', 'un', 1.0, 'https://metro.pe/yest', DATE '2026-11-29', DATE '2026-11-30', '7759999', false);
        """
    )

    forensics = run_duckdb_forensics(
        synthetic_duckdb, window_start="2026-11-26", target_dt="2026-12-01"
    )
    # Inject stale/non-today discrepancies into bronze_audit and forensics to verify INNER JOIN filtering
    bronze_audit = {
        "discrepancias": [
            {
                "retailer": "metro",
                "sku_id": "m_only_yesterday",
                "capa": "bronze_vs_precios",
                "campo": "selling_price",
                "valor_payload": 1500.0,
                "valor_bronze": 1500.0,
                "valor_precios": 1500.0,
            },
            {
                "retailer": "plazavea",
                "sku_id": "pv_n1",
                "capa": "bronze_vs_precios",
                "campo": "selling_price",
                "valor_payload": 8.0,
                "valor_bronze": 8.0,
                "valor_precios": 8.0,
            },
        ]
    }
    forensics["absolutos"]["propio_extremos"].append(
        {
            "retailer": "metro",
            "sku_id": "m_only_yesterday",
            "raw_name": "Producto Solo Ayer",
            "departamento": "Abarrotes",
            "selling_price": 1500.0,
            "causa_code": "canal_propio_revision",
            "explicacion": "Inyectado de ayer",
            "product_url": "https://metro.pe/yest",
        }
    )

    rows = build_today_review_list(
        synthetic_duckdb,
        bronze_audit=bronze_audit,
        forensics=forensics,
        target_dt="2026-12-01",
        seed=20261201,
    )

    assert all(isinstance(r, ReviewRow) for r in rows)
    keys = [(r.retailer, r.sku_id) for r in rows]
    assert len(keys) == len(set(keys)), "Duplicate (retailer, sku_id) in review list"
    assert ("metro", "m_only_yesterday") not in keys

    # Verify 100% presence in precios on target_dt
    active_today = set(
        synthetic_duckdb.execute(
            "SELECT retailer, sku_id FROM precios WHERE dt = DATE '2026-12-01'"
        ).fetchall()
    )
    assert set(keys).issubset(active_today)

    # pv_harina triggered UNITARIO_EXTREMO (P0) and SALTO_TEMPORAL (P1)
    harina_rows = [r for r in rows if r.retailer == "plazavea" and r.sku_id == "pv_harina"]
    assert len(harina_rows) == 1
    harina = harina_rows[0]
    assert harina.prioridad == "P0"
    cats = harina.categoria_alerta.split("|")
    assert "UNITARIO_EXTREMO" in cats
    assert "SALTO_TEMPORAL" in cats

    # CONTROL rows must not overlap with P0/P1
    non_control_keys = {(r.retailer, r.sku_id) for r in rows if r.prioridad != "CONTROL"}
    control_keys = {(r.retailer, r.sku_id) for r in rows if r.prioridad == "CONTROL"}
    assert non_control_keys.isdisjoint(control_keys)


def test_sample_control_skus_is_deterministic_and_stratified() -> None:
    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE precios (
            dt DATE, retailer VARCHAR, sku_id VARCHAR, departamento VARCHAR,
            list_price DOUBLE, selling_price DOUBLE, card_price DOUBLE, es_marketplace BOOLEAN
        );
        CREATE TABLE productos (
            retailer VARCHAR, sku_id VARCHAR, raw_name VARCHAR,
            unit_multiplier DOUBLE, product_url VARCHAR, category_path VARCHAR
        );
        CREATE TABLE fichas (
            retailer VARCHAR, sku_id VARCHAR, medida_base VARCHAR, factor_base DOUBLE
        );
        CREATE TABLE precio_unitario (
            dt DATE, retailer VARCHAR, sku_id VARCHAR,
            precio_por_unidad_base DOUBLE, medida_base VARCHAR, factor_base DOUBLE
        );
        """
    )
    for retailer in ("metro", "plazavea"):
        for i in range(1, 21):
            sku = f"{retailer}_s{i:02d}"
            price = float(i * 5)
            con.execute(
                "INSERT INTO precios VALUES (DATE '2026-12-01', ?, ?, 'Abarrotes', ?, ?, NULL, false)",
                [retailer, sku, price, price],
            )
            con.execute(
                "INSERT INTO productos VALUES (?, ?, ?, 1.0, ?, '/Abarrotes/')",
                [retailer, sku, f"Prod {sku}", f"https://{retailer}.pe/{sku}"],
            )
    # Add a marketplace row and a yesterday-only row that must never be sampled
    con.execute(
        "INSERT INTO precios VALUES (DATE '2026-12-01', 'metro', 'metro_mkt', 'Abarrotes', 99.0, 99.0, NULL, true)"
    )
    con.execute(
        "INSERT INTO precios VALUES (DATE '2026-11-30', 'metro', 'metro_old', 'Abarrotes', 50.0, 50.0, NULL, false)"
    )

    exclude = {("metro", "metro_s01"), ("plazavea", "plazavea_s20")}
    s1 = sample_control_skus(
        con, target_dt="2026-12-01", exclude_keys=exclude, per_retailer=8, seed=20261201
    )
    s2 = sample_control_skus(
        con, target_dt="2026-12-01", exclude_keys=exclude, per_retailer=8, seed=20261201
    )

    assert [(r.retailer, r.sku_id) for r in s1] == [(r.retailer, r.sku_id) for r in s2]
    assert len(s1) == 16
    assert all(r.prioridad == "CONTROL" and r.categoria_alerta == "CONTROL" for r in s1)

    sampled_keys = {(r.retailer, r.sku_id) for r in s1}
    assert sampled_keys.isdisjoint(exclude)
    assert ("metro", "metro_mkt") not in sampled_keys
    assert ("metro", "metro_old") not in sampled_keys

    # Verify stratification across all 4 price quartiles (Q1 <= 25, Q2 26..50, Q3 51..75, Q4 > 75)
    for retailer in ("metro", "plazavea"):
        prices = [r.selling_price for r in s1 if r.retailer == retailer and r.selling_price is not None]
        assert len(prices) == 8
        assert any(p <= 25.0 for p in prices)
        assert any(25.0 < p <= 50.0 for p in prices)
        assert any(50.0 < p <= 75.0 for p in prices)
        assert any(p > 75.0 for p in prices)


def test_write_review_list_md_handles_missing_url_without_broken_link(tmp_path: Path) -> None:
    rows = [
        ReviewRow(
            prioridad="P0",
            categoria_alerta="UNITARIO_EXTREMO|SALTO_TEMPORAL",
            retailer="plazavea",
            canal="propio",
            sku_id="sku_empty",
            raw_name="Aceite | Extra 1L",
            departamento="Abarrotes",
            list_price=20.0,
            selling_price=18.0,
            card_price=None,
            precio_unitario=18.0,
            medida_base="L",
            factor_base=1.0,
            unit_multiplier=1.0,
            causa_probable="typo_unidad_retailer: prueba",
            product_url="",
        ),
        ReviewRow(
            prioridad="P1",
            categoria_alerta="AL_PESO_MULTIPLIER",
            retailer="wong",
            canal="propio",
            sku_id="sku_none",
            raw_name="Queso | Fresco",
            departamento="Quesos",
            list_price=None,
            selling_price=9.5,
            card_price=8.9,
            precio_unitario=95.0,
            medida_base="kg",
            factor_base=0.1,
            unit_multiplier=0.1,
            causa_probable="unit_multiplier=0.1",
            product_url=None,
        ),
        ReviewRow(
            prioridad="CONTROL",
            categoria_alerta="CONTROL",
            retailer="metro",
            canal="propio",
            sku_id="sku_ok",
            raw_name="Arroz Extra 1kg",
            departamento="Abarrotes",
            list_price=5.5,
            selling_price=5.2,
            card_price=None,
            precio_unitario=5.2,
            medida_base="kg",
            factor_base=1.0,
            unit_multiplier=1.0,
            causa_probable="muestra_control_q1",
            product_url="https://metro.pe/arroz",
        ),
    ]

    md_path = tmp_path / "lista-revision-links-2026-12-01.md"
    csv_path = tmp_path / "lista-revision-links-2026-12-01.csv"
    write_review_list_md(rows, md_path, target_dt="2026-12-01")
    write_review_list_csv(rows, csv_path)

    md_text = md_path.read_text(encoding="utf-8")
    assert "[ver]()" not in md_text
    assert md_text.count("SIN_URL") == 2
    assert r"Aceite \| Extra 1L" in md_text
    assert r"Queso \| Fresco" in md_text
    assert "[ver](https://metro.pe/arroz)" in md_text

    csv_lines = csv_path.read_text(encoding="utf-8").splitlines()
    assert len(csv_lines) == 4
    expected_header = (
        "prioridad,categoria_alerta,retailer,canal,sku_id,raw_name,departamento,"
        "list_price,selling_price,card_price,precio_unitario,medida_base,factor_base,"
        "unit_multiplier,causa_probable,product_url,precio_web_observado,coincide_web,comentario"
    )
    assert csv_lines[0] == expected_header


def test_auditar_cifras_extraccion_detects_mismatch_and_non_today_csv_row(
    tmp_path: Path,
) -> None:
    from analisis.auditar_cifras_extraccion import main as auditar_main

    db_path = tmp_path / "historial.duckdb"
    con = duckdb.connect(str(db_path))
    con.execute(
        """
        CREATE TABLE precios (
            dt DATE,
            retailer VARCHAR,
            sku_id VARCHAR,
            selling_price DOUBLE
        )
        """
    )
    con.execute(
        """
        INSERT INTO precios VALUES
            (DATE '2026-12-01', 'plazavea', 'sku_today', 12.50),
            (DATE '2026-11-30', 'metro', 'sku_old', 9.90)
        """
    )
    con.close()

    assets_dir = tmp_path / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    fig_path = assets_dir / "fig_aud01_distribucion_canal.png"
    fig_path.write_bytes(b"png")

    json_path = assets_dir / "auditoria_extraccion_2026-12-01.json"
    json_path.write_text(
        json.dumps(
            {
                "target_dt": "2026-12-01",
                "bronze_vs_precios": {"total_bronze_rows": 123},
            }
        ),
        encoding="utf-8",
    )

    csv_path = assets_dir / "lista-revision-links-2026-12-01.csv"
    write_review_list_csv(
        [
            ReviewRow(
                prioridad="P0",
                categoria_alerta="UNIT_PRICE",
                retailer="plazavea",
                canal="propio",
                sku_id="sku_today",
                raw_name="Producto Hoy",
                departamento="Abarrotes",
                list_price=15.0,
                selling_price=12.5,
                card_price=None,
                precio_unitario=12.5,
                medida_base="kg",
                factor_base=1.0,
                unit_multiplier=1.0,
                causa_probable="typo_unidad_retailer",
                product_url="https://plazavea.com.pe/sku_today",
            )
        ],
        csv_path,
    )

    report_path = tmp_path / "reporte.md"
    report_path.write_text(
        "\n".join(
            [
                "# Reporte",
                "Total: <!-- cifra:bronze_vs_precios.total_bronze_rows=123 -->",
                "![Fig 1](assets/fig_aud01_distribucion_canal.png)",
                "[Lista CSV](assets/lista-revision-links-2026-12-01.csv)",
            ]
        ),
        encoding="utf-8",
    )

    # 1. Consistent case -> exit code 0
    rc_ok = auditar_main(
        [
            "--report",
            str(report_path),
            "--json",
            str(json_path),
            "--csv",
            str(csv_path),
            "--db",
            str(db_path),
            "--target-dt",
            "2026-12-01",
        ]
    )
    assert rc_ok == 0

    # 2. Mismatched cifra tag -> exit code 1
    bad_report_path = tmp_path / "reporte_bad.md"
    bad_report_path.write_text(
        "Total: <!-- cifra:bronze_vs_precios.total_bronze_rows=999 -->\n",
        encoding="utf-8",
    )
    rc_mismatch = auditar_main(
        [
            "--report",
            str(bad_report_path),
            "--json",
            str(json_path),
            "--csv",
            str(csv_path),
            "--db",
            str(db_path),
            "--target-dt",
            "2026-12-01",
        ]
    )
    assert rc_mismatch == 1

    # 3. CSV row not present on target_dt (only on 2026-11-30) -> exit code 1
    bad_csv_path = assets_dir / "lista-revision-links-bad.csv"
    write_review_list_csv(
        [
            ReviewRow(
                prioridad="P0",
                categoria_alerta="UNIT_PRICE",
                retailer="metro",
                canal="propio",
                sku_id="sku_old",
                raw_name="Producto Ayer",
                departamento="Abarrotes",
                list_price=10.0,
                selling_price=9.9,
                card_price=None,
                precio_unitario=9.9,
                medida_base="kg",
                factor_base=1.0,
                unit_multiplier=1.0,
                causa_probable="typo_unidad_retailer",
                product_url="https://metro.pe/sku_old",
            )
        ],
        bad_csv_path,
    )
    rc_non_today = auditar_main(
        [
            "--report",
            str(report_path),
            "--json",
            str(json_path),
            "--csv",
            str(bad_csv_path),
            "--db",
            str(db_path),
            "--target-dt",
            "2026-12-01",
        ]
    )
    assert rc_non_today == 1


def test_extract_chart_series_reads_non_empty_forensics() -> None:
    pytest.importorskip("matplotlib")
    from analisis.auditoria_extraccion_precios import extract_chart_series

    forensics = {
        "precio_unitario": {
            "resumen_por_causa_retailer": [
                {"causa_code": "typo_unidad_retailer", "retailer": "plazavea", "n_skus": 5},
                {"causa_code": "typo_unidad_retailer", "retailer": "wong", "n_skus": 2},
                {"causa_code": "bug_parser_multipack", "retailer": "metro", "n_skus": 3},
            ],
            "sensibilidad": {
                "por_medida_base": {
                    "kg": {
                        "antes": {"p95": 120.0, "p99": 450.0},
                        "despues": {"p95": 95.0, "p99": 210.0},
                    }
                }
            },
        },
        "dinamica_y_brechas": {
            "saltos_temporales": [
                {"retailer": "plazavea"},
                {"retailer": "plazavea"},
                {"retailer": "tottus"},
            ],
            "ofertas_30d_diario": [
                {"dt": "2026-12-01", "total_con_precio": 1000, "pct_descuento_ge_10": 15.0}
            ],
        },
    }
    series = extract_chart_series(forensics)
    total_causes = sum(
        sum(causes.values()) for causes in series["counts_by_ret_cause"].values()
    )
    assert total_causes == 10
    assert series["before_p95"] == 120.0
    assert series["after_p99"] == 210.0
    assert series["saltos_por_cadena"]["plazavea"] == 2
    assert series["saltos_por_cadena"]["tottus"] == 1
    assert len(series["ofertas_30d_diario"]) == 1


def test_pu_equivalentes_outlier_grupos_metric():
    outliers = [
        {"group_code": "g1", "sku_id": "1"},
        {"group_code": "g1", "sku_id": "2"},
        {"group_code": "g2", "sku_id": "3"},
    ]
    n_grupos = len({r["group_code"] for r in outliers})
    assert len(outliers) == 3
    assert n_grupos == 2
