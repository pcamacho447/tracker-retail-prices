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
    classify_calendar_event,
    classify_campaign_phase,
    define_campaign_views,
    load_campaigns_config,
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


def test_declarative_calendar_events_and_auto_baseline() -> None:
    cfg = load_campaigns_config()
    ids = {c["id"] for c in cfg["campaigns"]}
    assert {
        "escolar_2026",
        "dia_madre_2026",
        "cyber_wow_julio_2026",
        "fiestas_patrias_2026",
        "black_friday_cyber_2026",
        "navidad_2026",
        "ano_nuevo_2027",
    }.issubset(ids)

    # Automatic pre-campaign baseline for Navidad (starts 2026-12-15, baseline 12 days -> 2026-12-03..2026-12-14)
    ev_pre_nav = classify_calendar_event(date(2026, 12, 3))
    assert ev_pre_nav["campaign_id"] == "navidad_2026"
    assert ev_pre_nav["phase"] == "PRE_BASELINE"

    ev_nav = classify_calendar_event(date(2026, 12, 24))
    assert ev_nav["campaign_id"] == "navidad_2026"
    assert ev_nav["phase"] == "NAVIDAD_2026"

    ev_ny = classify_calendar_event(date(2027, 1, 1))
    assert ev_ny["campaign_id"] == "ano_nuevo_2027"

    ev_esc = classify_calendar_event(date(2026, 2, 1))
    assert ev_esc["campaign_id"] == "escolar_2026"
    assert ev_esc["phase"] == "PRE_BASELINE"

    ev_madre = classify_calendar_event(date(2026, 5, 10))
    assert ev_madre["campaign_id"] == "dia_madre_2026"

    ev_cw = classify_calendar_event(date(2026, 7, 8))
    assert ev_cw["campaign_id"] == "cyber_wow_julio_2026"

    ev_fp = classify_calendar_event(date(2026, 7, 28))
    assert ev_fp["campaign_id"] == "fiestas_patrias_2026"

    ev_reg = classify_calendar_event(date(2026, 9, 15))
    assert ev_reg["campaign_id"] == "regular"
    assert ev_reg["phase"] == "REGULAR"
