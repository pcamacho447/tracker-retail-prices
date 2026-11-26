from __future__ import annotations

import sys
from pathlib import Path

import duckdb

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.historial import define_mismo_producto_view


def test_mismo_producto_excludes_marketplace_and_deduplicates() -> None:
    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE precios (
            dt DATE, retailer VARCHAR, sku_id VARCHAR, selling_price DOUBLE, es_marketplace BOOLEAN
        );
        CREATE TABLE bridge_sku_trade_item (
            retailer VARCHAR, sku_id VARCHAR, trade_item_id VARCHAR, match_method VARCHAR
        );
        CREATE TABLE dim_trade_item (
            trade_item_id VARCHAR, brand VARCHAR, commercial_description VARCHAR, estado VARCHAR
        );
        INSERT INTO dim_trade_item VALUES ('ti_1', 'GLORIA', 'Leche Gloria Entera 400g', 'VERIFICADO');
        INSERT INTO bridge_sku_trade_item VALUES
            ('plazavea', 'sku_pv_propio', 'ti_1', 'N1'),
            ('plazavea', 'sku_pv_mkp', 'ti_1', 'N1'),
            ('metro', 'sku_met_1', 'ti_1', 'N1'),
            ('metro', 'sku_met_2', 'ti_1', 'N2');
        INSERT INTO precios VALUES
            ('2026-11-26', 'plazavea', 'sku_pv_propio', 4.20, false),
            ('2026-11-26', 'plazavea', 'sku_pv_mkp', 8.50, true),
            ('2026-11-26', 'metro', 'sku_met_1', 4.30, false),
            ('2026-11-26', 'metro', 'sku_met_2', 5.10, false);
        """
    )
    define_mismo_producto_view(con)
    res = con.execute(
        "SELECT n_tiendas, n_skus, precio_min, precio_max, niveles_match FROM mismo_producto WHERE trade_item_id = 'ti_1'"
    ).fetchone()
    assert res is not None
    assert res[0] == 2
    assert res[1] == 3
    assert res[2] == 4.20
    assert res[3] == 4.30
    assert res[4] == ["N1", "N2"]
