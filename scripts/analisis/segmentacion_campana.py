"""Segmentación temporal y métricas analíticas para tracking de campañas retail desde config/analisis/campanas.json."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import json
from pathlib import Path
from typing import Any

import duckdb

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CAMPAIGNS_PATH = REPO_ROOT / "config" / "analisis" / "campanas.json"


def _parse_date(dt: date | datetime | str) -> date:
    if isinstance(dt, datetime):
        return dt.date()
    if isinstance(dt, str):
        return date.fromisoformat(dt)
    return dt


def load_campaigns_config(config_path: Path = DEFAULT_CAMPAIGNS_PATH) -> dict[str, Any]:
    """Carga el calendario declarativo de campañas y resuelve ventanas baseline automáticas."""
    raw = json.loads(Path(config_path).read_text(encoding="utf-8"))
    default_base = int(raw.get("default_baseline_days", 12))
    campaigns: list[dict[str, Any]] = []
    for c in raw.get("campaigns", []):
        start = date.fromisoformat(c["start_date"])
        end = date.fromisoformat(c["end_date"])
        b_days = int(c.get("baseline_days", default_base))
        phases: list[dict[str, Any]] = []
        if c.get("phases"):
            for ph in c["phases"]:
                phases.append(
                    {
                        "name": str(ph["name"]),
                        "start": date.fromisoformat(ph["start_date"]),
                        "end": date.fromisoformat(ph["end_date"]),
                    }
                )
        else:
            if b_days > 0:
                phases.append(
                    {
                        "name": "PRE_BASELINE",
                        "start": start - timedelta(days=b_days),
                        "end": start - timedelta(days=1),
                    }
                )
            phases.append(
                {
                    "name": c["id"].upper(),
                    "start": start,
                    "end": end,
                }
            )
        campaigns.append(
            {
                "id": str(c["id"]),
                "name": str(c["name"]),
                "start": start,
                "end": end,
                "baseline_days": b_days,
                "phases": phases,
            }
        )
    return {"default_baseline_days": default_base, "campaigns": campaigns}


def _bf_phase_bounds(config_path: Path = DEFAULT_CAMPAIGNS_PATH) -> tuple[date, date, date, date]:
    cfg = load_campaigns_config(config_path)
    bf_camp = next((c for c in cfg["campaigns"] if c["id"] == "black_friday_cyber_2026"), None)
    if bf_camp is None:
        return date(2026, 11, 15), date(2026, 11, 26), date(2026, 11, 29), date(2026, 12, 2)
    by_name = {ph["name"]: ph for ph in bf_camp["phases"]}
    pre_bf = by_name["PRE_BF"]
    bf = by_name["BLACK_FRIDAY"]
    cyber = by_name["CYBER"]
    return pre_bf["start"], pre_bf["end"], bf["end"], cyber["end"]


def classify_campaign_phase(
    dt: date | datetime | str,
    *,
    config_path: Path = DEFAULT_CAMPAIGNS_PATH,
) -> str:
    """Clasifica una fecha de captura en `PRE_BF`, `BLACK_FRIDAY`, `CYBER`, `PRE_EVENTO` o `POST_CYBER`."""
    d = _parse_date(dt)
    pre_start, pre_end, bf_end, cyber_end = _bf_phase_bounds(config_path)

    if d < pre_start:
        return "PRE_EVENTO"
    if d <= pre_end:
        return "PRE_BF"
    if d <= bf_end:
        return "BLACK_FRIDAY"
    if d <= cyber_end:
        return "CYBER"
    return "POST_CYBER"


def classify_calendar_event(
    dt: date | datetime | str,
    *,
    config_path: Path = DEFAULT_CAMPAIGNS_PATH,
) -> dict[str, str]:
    """Identifica la campaña activa o ventana baseline pre-campaña para cualquier fecha del calendario."""
    d = _parse_date(dt)
    cfg = load_campaigns_config(config_path)
    for camp in cfg["campaigns"]:
        for ph in camp["phases"]:
            if ph["start"] <= d <= ph["end"]:
                return {
                    "campaign_id": camp["id"],
                    "campaign_name": camp["name"],
                    "phase": ph["name"],
                    "start_date": ph["start"].isoformat(),
                    "end_date": ph["end"].isoformat(),
                }
    return {
        "campaign_id": "regular",
        "campaign_name": "Periodo Regular",
        "phase": "REGULAR",
        "start_date": d.isoformat(),
        "end_date": d.isoformat(),
    }


def define_campaign_views(
    con: duckdb.DuckDBPyConnection,
    *,
    config_path: Path = DEFAULT_CAMPAIGNS_PATH,
) -> None:
    """Crea la vista `campana_bf_resumen` sobre `precios` (canal propio) con Jevons vs `PRE_BF`."""
    pre_start, pre_end, bf_end, cyber_end = _bf_phase_bounds(config_path)
    cols = {str(r[0]) for r in con.execute("DESCRIBE precios").fetchall()}
    mkt_clause = "AND NOT COALESCE(es_marketplace, false)" if "es_marketplace" in cols else ""
    con.execute(
        f"""
        CREATE OR REPLACE VIEW campana_bf_resumen AS
        WITH propio AS (
            SELECT
                dt,
                retailer,
                sku_id,
                list_price,
                selling_price,
                CASE
                    WHEN dt < DATE '{pre_start.isoformat()}' THEN 'PRE_EVENTO'
                    WHEN dt <= DATE '{pre_end.isoformat()}' THEN 'PRE_BF'
                    WHEN dt <= DATE '{bf_end.isoformat()}' THEN 'BLACK_FRIDAY'
                    WHEN dt <= DATE '{cyber_end.isoformat()}' THEN 'CYBER'
                    ELSE 'POST_CYBER'
                END AS fase_campana,
                CASE
                    WHEN list_price IS NOT NULL AND list_price > selling_price + 0.005 THEN 1.0
                    ELSE 0.0
                END AS tiene_descuento
            FROM precios
            WHERE selling_price IS NOT NULL
              AND selling_price > 0
              {mkt_clause}
        ),
        baseline AS (
            SELECT
                retailer,
                sku_id,
                median(selling_price) AS precio_base_pre_bf
            FROM propio
            WHERE fase_campana = 'PRE_BF'
            GROUP BY retailer, sku_id
        ),
        con_base AS (
            SELECT
                p.*,
                CASE
                    WHEN b.precio_base_pre_bf > 0 THEN ln(p.selling_price / b.precio_base_pre_bf)
                    ELSE NULL
                END AS log_ratio_pre_bf
            FROM propio p
            LEFT JOIN baseline b USING (retailer, sku_id)
        )
        SELECT
            retailer,
            fase_campana,
            count(*) AS n_obs,
            count(DISTINCT sku_id) AS n_skus,
            ROUND(avg(tiene_descuento) * 100.0, 2) AS pct_con_descuento,
            ROUND((exp(avg(log_ratio_pre_bf)) - 1.0) * 100.0, 2) AS variacion_jevons_pct
        FROM con_base
        GROUP BY retailer, fase_campana
        """
    )
