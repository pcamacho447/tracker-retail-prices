from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
import sys

import duckdb
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.analisis.auditoria_descuentos import (
    build_fake_discount_query,
    define_auditoria_ofertas_view,
)


def test_detects_inflated_list_price_fake_discount() -> None:
    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE precios (dt DATE, retailer VARCHAR, sku_id VARCHAR, list_price DOUBLE, selling_price DOUBLE);
        INSERT INTO precios VALUES
            ('2026-11-01', 'metro', 'sku1', 10.0, 10.0),
            ('2026-11-15', 'metro', 'sku1', 10.0, 10.0),
            ('2026-11-20', 'metro', 'sku1', 15.0, 11.0);
        """
    )
    query = build_fake_discount_query()
    con.execute(f"CREATE VIEW test_auditoria AS {query}")
    res = con.execute(
        "SELECT es_descuento_ficticio, list_price_inflado_pct FROM test_auditoria WHERE dt = '2026-11-20'"
    ).fetchone()
    assert res is not None
    assert res[0] is True
    assert res[1] == pytest.approx(50.0)


def test_low_support_and_high_support_and_marketplace_exclusion() -> None:
    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE precios (
            dt DATE, retailer VARCHAR, sku_id VARCHAR, list_price DOUBLE, selling_price DOUBLE, es_marketplace BOOLEAN
        );
        """
    )
    # SKU A: 5 observaciones previas a 12.0, luego oferta legitima a 10.0 (soporte < 10 -> no falso positivo)
    for i in range(5):
        d = date(2026, 11, 1) + timedelta(days=i)
        con.execute("INSERT INTO precios VALUES (?, 'plazavea', 'sku_low', 12.0, 12.0, false)", [d])
    con.execute("INSERT INTO precios VALUES ('2026-11-10', 'plazavea', 'sku_low', 12.0, 10.0, false)")

    # SKU B: 14 observaciones previas a 10.0, luego sube list_price 10% (no >15%) pero selling=10.5 >= mediana_30d
    for i in range(14):
        d = date(2026, 11, 1) + timedelta(days=i)
        con.execute("INSERT INTO precios VALUES (?, 'metro', 'sku_med', 10.0, 10.0, false)", [d])
    con.execute("INSERT INTO precios VALUES ('2026-11-16', 'metro', 'sku_med', 11.0, 10.5, false)")

    # SKU C: marketplace (debe quedar excluido)
    con.execute("INSERT INTO precios VALUES ('2026-11-15', 'plazavea', 'sku_mkp', 10.0, 10.0, true)")
    con.execute("INSERT INTO precios VALUES ('2026-11-16', 'plazavea', 'sku_mkp', 20.0, 12.0, true)")

    define_auditoria_ofertas_view(con)
    low = con.execute("SELECT es_descuento_ficticio FROM auditoria_ofertas_30d WHERE sku_id = 'sku_low' AND dt = '2026-11-10'").fetchone()
    assert low is not None and low[0] is False

    med = con.execute("SELECT es_descuento_ficticio, selling_vs_mediana_30d_pct FROM auditoria_ofertas_30d WHERE sku_id = 'sku_med' AND dt = '2026-11-16'").fetchone()
    assert med is not None and med[0] is True
    assert med[1] == pytest.approx(5.0)

    mkp_cnt = con.execute("SELECT count(*) FROM auditoria_ofertas_30d WHERE sku_id = 'sku_mkp'").fetchone()[0]
    assert mkp_cnt == 0
