"""Segmentación temporal y métricas analíticas para tracking de Black Friday y Cyber."""

from __future__ import annotations

from datetime import date, datetime

import duckdb

PRE_BF_START = date(2026, 11, 15)
PRE_BF_END = date(2026, 11, 26)
BF_START = date(2026, 11, 27)
BF_END = date(2026, 11, 29)
CYBER_START = date(2026, 11, 30)
CYBER_END = date(2026, 12, 2)


def classify_campaign_phase(dt: date | datetime | str) -> str:
    """Clasifica una fecha de captura en `PRE_BF`, `BLACK_FRIDAY`, `CYBER`, `PRE_EVENTO` o `POST_CYBER`."""
    if isinstance(dt, datetime):
        d = dt.date()
    elif isinstance(dt, str):
        d = date.fromisoformat(dt)
    else:
        d = dt

    if d < PRE_BF_START:
        return "PRE_EVENTO"
    if d <= PRE_BF_END:
        return "PRE_BF"
    if d <= BF_END:
        return "BLACK_FRIDAY"
    if d <= CYBER_END:
        return "CYBER"
    return "POST_CYBER"


def define_campaign_views(con: duckdb.DuckDBPyConnection) -> None:
    """Crea la vista `campana_bf_resumen` sobre `precios` (canal propio) con Jevons vs `PRE_BF`."""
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
                    WHEN dt < DATE '{PRE_BF_START.isoformat()}' THEN 'PRE_EVENTO'
                    WHEN dt <= DATE '{PRE_BF_END.isoformat()}' THEN 'PRE_BF'
                    WHEN dt <= DATE '{BF_END.isoformat()}' THEN 'BLACK_FRIDAY'
                    WHEN dt <= DATE '{CYBER_END.isoformat()}' THEN 'CYBER'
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
