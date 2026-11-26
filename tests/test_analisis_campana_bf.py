from __future__ import annotations

from datetime import date
from pathlib import Path
import sys

import duckdb
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.analisis.segmentacion_campana import (
    classify_campaign_phase,
    define_campaign_views,
)


def test_campaign_phase_classification() -> None:
    assert classify_campaign_phase(date(2026, 11, 14)) == "PRE_EVENTO"
    assert classify_campaign_phase(date(2026, 11, 15)) == "PRE_BF"
    assert classify_campaign_phase(date(2026, 11, 20)) == "PRE_BF"
    assert classify_campaign_phase(date(2026, 11, 26)) == "PRE_BF"
    assert classify_campaign_phase(date(2026, 11, 27)) == "BLACK_FRIDAY"
    assert classify_campaign_phase(date(2026, 11, 28)) == "BLACK_FRIDAY"
    assert classify_campaign_phase(date(2026, 11, 29)) == "BLACK_FRIDAY"
    assert classify_campaign_phase(date(2026, 11, 30)) == "CYBER"
    assert classify_campaign_phase(date(2026, 12, 1)) == "CYBER"
    assert classify_campaign_phase(date(2026, 12, 2)) == "CYBER"
    assert classify_campaign_phase(date(2026, 12, 3)) == "POST_CYBER"


def test_define_campaign_views_computes_phase_metrics_and_jevons() -> None:
    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE precios (
            dt DATE,
            retailer VARCHAR,
            sku_id VARCHAR,
            list_price DOUBLE,
            selling_price DOUBLE,
            es_marketplace BOOLEAN
        );
        INSERT INTO precios VALUES
            ('2026-11-20', 'plazavea', 's1', 10.0, 10.0, false),
            ('2026-11-28', 'plazavea', 's1', 10.0, 8.0, false),
            ('2026-12-01', 'plazavea', 's1', 10.0, 9.0, false),
            ('2026-11-28', 'plazavea', 's_mkp', 50.0, 40.0, true);
        """
    )
    define_campaign_views(con)
    rows = {
        r[0]: r[1:]
        for r in con.execute(
            "SELECT fase_campana, n_obs, pct_con_descuento, variacion_jevons_pct FROM campana_bf_resumen WHERE retailer = 'plazavea'"
        ).fetchall()
    }
    assert set(rows.keys()) == {"PRE_BF", "BLACK_FRIDAY", "CYBER"}
    # Marketplace row excluded so BLACK_FRIDAY only has 1 obs
    assert rows["BLACK_FRIDAY"][0] == 1
    assert rows["BLACK_FRIDAY"][1] == pytest.approx(100.0)
    assert rows["BLACK_FRIDAY"][2] == pytest.approx(-20.0, abs=0.1)
    assert rows["CYBER"][2] == pytest.approx(-10.0, abs=0.1)
