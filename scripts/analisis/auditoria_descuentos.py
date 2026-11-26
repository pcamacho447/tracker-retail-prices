"""Auditoría SQL en DuckDB (ventana móvil 30d) de ofertas ficticias y precios lista inflados."""

from __future__ import annotations

import duckdb


def build_fake_discount_query(*, include_marketplace_filter: bool = False) -> str:
    """Construye la consulta DuckDB para detectar descuentos ficticios en ventana de 30 días."""
    mkt_clause = "AND NOT COALESCE(es_marketplace, false)" if include_marketplace_filter else ""
    return f"""
    WITH win AS (
        SELECT
            dt,
            retailer,
            sku_id,
            list_price,
            selling_price,
            count(*) OVER w_30d AS n_obs_30d,
            median(selling_price) OVER w_30d AS mediana_30d,
            min(list_price) OVER w_prev_7d AS min_list_prev_7d
        FROM precios
        WHERE selling_price IS NOT NULL
          AND selling_price > 0
          {mkt_clause}
        WINDOW
            w_30d AS (PARTITION BY retailer, sku_id ORDER BY dt RANGE BETWEEN INTERVAL 30 DAY PRECEDING AND INTERVAL 1 DAY PRECEDING),
            w_prev_7d AS (PARTITION BY retailer, sku_id ORDER BY dt RANGE BETWEEN INTERVAL 7 DAY PRECEDING AND INTERVAL 1 DAY PRECEDING)
    )
    SELECT
        dt,
        retailer,
        sku_id,
        list_price,
        selling_price,
        n_obs_30d,
        mediana_30d,
        min_list_prev_7d,
        ROUND((list_price - min_list_prev_7d) / NULLIF(min_list_prev_7d, 0) * 100.0, 2) AS list_price_inflado_pct,
        ROUND((selling_price - mediana_30d) / NULLIF(mediana_30d, 0) * 100.0, 2) AS selling_vs_mediana_30d_pct,
        CASE
            WHEN list_price IS NOT NULL
                 AND list_price > selling_price + 0.005
                 AND n_obs_30d >= 10
                 AND mediana_30d IS NOT NULL
                 AND selling_price >= mediana_30d THEN true
            WHEN list_price IS NOT NULL
                 AND list_price > selling_price + 0.005
                 AND min_list_prev_7d IS NOT NULL
                 AND min_list_prev_7d > 0
                 AND (list_price - min_list_prev_7d) / NULLIF(min_list_prev_7d, 0) > 0.15 THEN true
            ELSE false
        END AS es_descuento_ficticio
    FROM win
    """


def define_auditoria_ofertas_view(con: duckdb.DuckDBPyConnection) -> None:
    """Define la vista `auditoria_ofertas_30d` en DuckDB filtrando marketplace si existe la columna."""
    cols = {str(r[0]) for r in con.execute("DESCRIBE precios").fetchall()}
    q = build_fake_discount_query(include_marketplace_filter=("es_marketplace" in cols))
    con.execute(f"CREATE OR REPLACE VIEW auditoria_ofertas_30d AS {q}")
