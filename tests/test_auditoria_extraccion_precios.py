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
    audit_bronze_vs_precios,
    classify_absolute_high_price,
    classify_unit_price_anomaly,
    iqr_upper_fence,
    modified_z_scores_log,
    parse_bronze_payload_prices,
    wilson_ci,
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
