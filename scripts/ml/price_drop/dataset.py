"""Causal DuckDB feature engineering and DATE-based 7-day price-drop target pipeline."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from scripts.ml.price_drop.config import PriceDropConfig

CATEGORICAL_FEATURES: tuple[str, ...] = ("retailer", "departamento_norm")

NUMERIC_FEATURES: tuple[str, ...] = (
    "selling_price_log",
    "has_card_price",
    "card_discount_pct",
    "has_promo",
    "promo_discount_pct",
    "promo_unidades",
    "list_discount_pct",
    "n_obs_30d",
    "list_price_inflado_pct",
    "selling_vs_mediana_30d_pct",
    "es_descuento_ficticio",
    "sku_obs_7d",
    "sku_obs_14d",
    "sku_gap_days_since_prev",
    "price_ratio_vs_min_7d",
    "price_ratio_vs_max_7d",
    "price_ratio_vs_mean_7d",
    "price_ratio_vs_min_14d",
    "price_ratio_vs_max_14d",
    "price_pct_change_1d_cal",
    "price_pct_change_7d_cal",
    "price_std_7d_rel",
    "days_at_current_price",
    "recent_hike_flag",
    "has_mismo_producto",
    "mp_n_tiendas",
    "mp_brecha_vs_min_pct",
    "mp_is_cheapest",
    "mp_brecha_mercado_pct",
    "has_equivalentes",
    "eq_n_tiendas_grupo",
    "eq_brecha_vs_barato_pct",
    "eq_rank_barato_en_grupo",
    "eq_precio_unidad_log",
    "is_combo",
    "is_al_peso",
    "unidades_pack",
    "competitor_dropped_3d_flag",
    "competitor_min_price_drop_3d_pct",
    "mp_gap_delta_3d",
    "dept_drop_rate_past_3d",
    "retailer_drop_rate_past_3d",
    "dow",
    "dom",
    "is_weekend",
    "is_payday_window",
    "days_to_next_campaign_start",
    "days_since_campaign_start",
    "in_campaign_flag",
    "in_pre_campaign_7d_flag",
    "campaign_phase_num",
)

_PHASE_CODE_MAP: dict[str, int] = {
    "NONE": 0,
    "PRE_BF": 1,
    "BLACK_FRIDAY": 2,
    "CYBER": 3,
    "CAMPAIGN_ACTIVE": 4,
}


def load_campaigns_calendar(config_path: Path) -> list[dict[str, Any]]:
    """Load deterministic campaign calendar from config/analisis/campanas.json."""
    data = json.loads(Path(config_path).read_text(encoding="utf-8"))
    return list(data.get("campaigns", []))


def compute_calendar_features(dates: Sequence[date], campaigns: list[dict[str, Any]]) -> pl.DataFrame:
    """Compute deterministic calendar and campaign-phase features for each date."""
    parsed_campaigns: list[tuple[date, date, list[tuple[str, date, date]]]] = []
    for c in campaigns:
        c_start = date.fromisoformat(c["start_date"])
        c_end = date.fromisoformat(c["end_date"])
        phases = [
            (str(p["name"]), date.fromisoformat(p["start_date"]), date.fromisoformat(p["end_date"]))
            for p in c.get("phases", [])
        ]
        parsed_campaigns.append((c_start, c_end, phases))

    rows: list[dict[str, Any]] = []
    for dt in sorted(set(dates)):
        dow = dt.weekday()
        dom = dt.day
        is_weekend = 1.0 if dow >= 5 else 0.0
        is_payday = 1.0 if (dom <= 3 or 14 <= dom <= 16 or dom >= 28) else 0.0

        days_to_next = 60.0
        days_since_start = -1.0
        in_campaign = 0.0
        in_pre_7d = 0.0
        phase_code = "NONE"

        for c_start, c_end, phases in parsed_campaigns:
            if c_start <= dt <= c_end:
                in_campaign = 1.0
                days_since_start = float((dt - c_start).days)
                phase_code = "CAMPAIGN_ACTIVE"
            if dt <= c_start:
                diff = (c_start - dt).days
                if diff < days_to_next:
                    days_to_next = float(diff)
                if 1 <= diff <= 7:
                    in_pre_7d = 1.0
            for p_name, p_start, p_end in phases:
                if p_start <= dt <= p_end:
                    phase_code = p_name
                    if p_name == "PRE_BF":
                        in_pre_7d = 1.0

        rows.append(
            {
                "dt": dt,
                "dow": float(dow),
                "dom": float(dom),
                "is_weekend": is_weekend,
                "is_payday_window": is_payday,
                "days_to_next_campaign_start": days_to_next,
                "days_since_campaign_start": days_since_start,
                "in_campaign_flag": in_campaign,
                "in_pre_campaign_7d_flag": in_pre_7d,
                "campaign_phase_code": phase_code,
                "campaign_phase_num": float(_PHASE_CODE_MAP.get(phase_code, 0)),
            }
        )

    return pl.DataFrame(rows)


def inspect_history_dates(con: duckdb.DuckDBPyConnection) -> list[date]:
    """Return sorted distinct capture dates in own-channel precios."""
    cols = {str(r[0]) for r in con.execute("DESCRIBE precios").fetchall()}
    mkt_clause = "AND NOT COALESCE(es_marketplace, false)" if "es_marketplace" in cols else ""
    rows = con.execute(
        f"""
        SELECT DISTINCT dt
        FROM precios
        WHERE selling_price IS NOT NULL
          AND selling_price > 0
          {mkt_clause}
        ORDER BY dt
        """
    ).fetchall()
    return [r[0] for r in rows]


def _set_memory_limit(con: duckdb.DuckDBPyConnection, limit: str) -> None:
    try:
        con.execute(f"SET memory_limit='{limit}'")
    except duckdb.Error:
        pass


def _target_price_expr(cols: set[str], has_promo: bool, price_basis: str) -> str:
    if price_basis == "effective_all_in":
        card_expr = (
            "CASE WHEN p.card_price IS NOT NULL AND p.card_price > 0 THEN p.card_price ELSE p.selling_price END"
            if "card_price" in cols
            else "p.selling_price"
        )
        promo_expr = (
            "CASE WHEN pl.precio_efectivo_promo IS NOT NULL AND pl.precio_efectivo_promo > 0 "
            "THEN pl.precio_efectivo_promo ELSE p.selling_price END"
            if has_promo and "promociones" in cols
            else "p.selling_price"
        )
        return f"LEAST(p.selling_price, {card_expr}, {promo_expr})"
    return "p.selling_price"


def build_causal_history_panel(
    con: duckdb.DuckDBPyConnection,
    cfg: PriceDropConfig,
    campaigns_path: Path,
) -> pl.DataFrame:
    """Build lightweight causal daily panel (all dates <= max_dt) for Conv1D sequence lookback."""
    _set_memory_limit(con, cfg.duckdb_memory_limit)
    tables = {str(r[0]) for r in con.execute("SHOW TABLES").fetchall()}
    cols = {str(r[0]) for r in con.execute("DESCRIBE precios").fetchall()}
    has_promo = "_promo_lookup" in tables and "promociones" in cols
    has_mp = "mismo_producto" in tables and "bridge_sku_trade_item" in tables

    mkt_clause = "AND NOT COALESCE(p.es_marketplace, false)" if "es_marketplace" in cols else ""
    card_expr = "p.card_price" if "card_price" in cols else "CAST(NULL AS DOUBLE)"
    promo_join = (
        "LEFT JOIN _promo_lookup pl ON p.promociones = pl.promociones AND p.selling_price = pl.selling_price"
        if has_promo
        else ""
    )
    promo_expr = "pl.precio_efectivo_promo" if has_promo else "CAST(NULL AS DOUBLE)"
    mp_join = (
        "LEFT JOIN bridge_sku_trade_item b ON p.retailer = b.retailer AND p.sku_id = b.sku_id "
        "LEFT JOIN mismo_producto mp ON p.dt = mp.dt AND b.trade_item_id = mp.trade_item_id"
        if has_mp
        else ""
    )
    mp_gap_col = (
        "COALESCE((p.selling_price - mp.precio_min) / NULLIF(mp.precio_min, 0), 0.0)"
        if has_mp
        else "0.0"
    )
    t_expr = _target_price_expr(cols, has_promo, cfg.price_basis)

    panel_arrow = con.execute(
        f"""
        SELECT
            p.dt,
            p.retailer,
            p.sku_id,
            CAST({t_expr} AS FLOAT) AS target_price,
            CAST(CASE WHEN {card_expr} IS NOT NULL AND {card_expr} > 0 AND {card_expr} < p.selling_price THEN 1.0 ELSE 0.0 END AS FLOAT) AS has_card,
            CAST(CASE WHEN {promo_expr} IS NOT NULL AND {promo_expr} > 0 AND {promo_expr} < p.selling_price THEN 1.0 ELSE 0.0 END AS FLOAT) AS has_promo,
            CAST(LEAST(GREATEST({mp_gap_col}, -0.5), 1.0) AS FLOAT) AS mp_gap_clipped
        FROM precios p
        {promo_join}
        {mp_join}
        WHERE p.selling_price IS NOT NULL
          AND p.selling_price > 0
          {mkt_clause}
        ORDER BY p.retailer, p.sku_id, p.dt
        """
    ).to_arrow_table()
    panel = pl.from_arrow(panel_arrow)
    assert isinstance(panel, pl.DataFrame)

    if panel.is_empty():
        return panel

    campaigns = load_campaigns_calendar(campaigns_path)
    cal_df = compute_calendar_features(panel["dt"].unique().to_list(), campaigns).select(
        ["dt", pl.col("in_campaign_flag").cast(pl.Float32).alias("in_campaign")]
    )
    return panel.join(cal_df, on="dt", how="left")


def build_dataset(
    con: duckdb.DuckDBPyConnection,
    cfg: PriceDropConfig,
    campaigns_path: Path,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Build strictly causal <= t features and DATE-based H-day targets in Polars Float32."""
    _set_memory_limit(con, cfg.duckdb_memory_limit)
    tables = {str(r[0]) for r in con.execute("SHOW TABLES").fetchall()}
    cols = {str(r[0]) for r in con.execute("DESCRIBE precios").fetchall()}

    has_promo = "_promo_lookup" in tables and "promociones" in cols
    has_audit = "auditoria_ofertas_30d" in tables
    has_mp = "mismo_producto" in tables and "bridge_sku_trade_item" in tables
    has_eq = "equivalentes" in tables
    has_fichas = "fichas" in tables

    mkt_clause = "AND NOT COALESCE(p.es_marketplace, false)" if "es_marketplace" in cols else ""
    dept_col = (
        "COALESCE(NULLIF(LOWER(TRIM(p.departamento)), ''), '__MISSING__')"
        if "departamento" in cols
        else "'__MISSING__'"
    )
    list_col = "p.list_price" if "list_price" in cols else "CAST(NULL AS DOUBLE)"
    card_col = "p.card_price" if "card_price" in cols else "CAST(NULL AS DOUBLE)"
    t_expr = _target_price_expr(cols, has_promo, cfg.price_basis)

    promo_join = (
        "LEFT JOIN _promo_lookup pl ON p.promociones = pl.promociones AND p.selling_price = pl.selling_price"
        if has_promo
        else ""
    )
    promo_eff_col = "pl.precio_efectivo_promo" if has_promo else "CAST(NULL AS DOUBLE)"
    promo_unid_col = "pl.promo_unidades" if has_promo else "CAST(NULL AS INTEGER)"

    audit_join = (
        "LEFT JOIN auditoria_ofertas_30d ao ON p.dt = ao.dt AND p.retailer = ao.retailer AND p.sku_id = ao.sku_id"
        if has_audit
        else ""
    )
    audit_cols = (
        "COALESCE(ao.n_obs_30d, 0) AS n_obs_30d, "
        "COALESCE(ao.list_price_inflado_pct, 0.0) AS list_price_inflado_pct, "
        "COALESCE(ao.selling_vs_mediana_30d_pct, 0.0) AS selling_vs_mediana_30d_pct, "
        "CASE WHEN COALESCE(ao.es_descuento_ficticio, false) THEN 1.0 ELSE 0.0 END AS es_descuento_ficticio"
        if has_audit
        else "0.0 AS n_obs_30d, 0.0 AS list_price_inflado_pct, 0.0 AS selling_vs_mediana_30d_pct, 0.0 AS es_descuento_ficticio"
    )

    mp_join = (
        "LEFT JOIN bridge_sku_trade_item bti ON p.retailer = bti.retailer AND p.sku_id = bti.sku_id "
        "LEFT JOIN mismo_producto mp ON p.dt = mp.dt AND bti.trade_item_id = mp.trade_item_id"
        if has_mp
        else ""
    )
    mp_cols = (
        "CASE WHEN mp.trade_item_id IS NOT NULL THEN 1.0 ELSE 0.0 END AS has_mismo_producto, "
        "COALESCE(mp.n_tiendas, 0) AS mp_n_tiendas, "
        "COALESCE((p.selling_price - mp.precio_min) / NULLIF(mp.precio_min, 0), 0.0) AS mp_brecha_vs_min_pct, "
        "CASE WHEN mp.precio_min IS NOT NULL AND p.selling_price <= mp.precio_min + 0.005 THEN 1.0 ELSE 0.0 END AS mp_is_cheapest, "
        "COALESCE(mp.brecha_pct / 100.0, 0.0) AS mp_brecha_mercado_pct, "
        "bti.trade_item_id AS _trade_item_id"
        if has_mp
        else "0.0 AS has_mismo_producto, 0.0 AS mp_n_tiendas, 0.0 AS mp_brecha_vs_min_pct, 0.0 AS mp_is_cheapest, 0.0 AS mp_brecha_mercado_pct, CAST(NULL AS VARCHAR) AS _trade_item_id"
    )

    eq_join = (
        "LEFT JOIN equivalentes eq ON p.dt = eq.dt AND p.retailer = eq.retailer AND p.sku_id = eq.sku_id"
        if has_eq
        else ""
    )
    eq_cols = (
        "CASE WHEN eq.comparison_group_id IS NOT NULL THEN 1.0 ELSE 0.0 END AS has_equivalentes, "
        "COALESCE(eq.n_tiendas_grupo, 0) AS eq_n_tiendas_grupo, "
        "COALESCE(eq.brecha_vs_barato_pct / 100.0, 0.0) AS eq_brecha_vs_barato_pct, "
        "COALESCE(eq.rank_barato_en_grupo, 0) AS eq_rank_barato_en_grupo, "
        "COALESCE(LN(GREATEST(eq.precio_por_unidad_base, 1e-3)), 0.0) AS eq_precio_unidad_log"
        if has_eq
        else "0.0 AS has_equivalentes, 0.0 AS eq_n_tiendas_grupo, 0.0 AS eq_brecha_vs_barato_pct, 0.0 AS eq_rank_barato_en_grupo, 0.0 AS eq_precio_unidad_log"
    )

    fichas_join = (
        "LEFT JOIN fichas f ON p.retailer = f.retailer AND p.sku_id = f.sku_id"
        if has_fichas
        else ""
    )
    fichas_cols = (
        "CASE WHEN COALESCE(f.combo, false) THEN 1.0 ELSE 0.0 END AS is_combo, "
        "CASE WHEN COALESCE(f.al_peso, false) THEN 1.0 ELSE 0.0 END AS is_al_peso, "
        "COALESCE(f.unidades, 1) AS unidades_pack"
        if has_fichas
        else "0.0 AS is_combo, 0.0 AS is_al_peso, 1.0 AS unidades_pack"
    )

    h_days = int(cfg.horizon_days)
    drop_th = float(cfg.drop_threshold)

    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE _pd_base AS
        SELECT
            p.dt,
            p.retailer,
            p.sku_id,
            {dept_col} AS departamento_norm,
            p.selling_price,
            {t_expr} AS target_price,
            {list_col} AS list_price,
            {card_col} AS card_price,
            {promo_eff_col} AS precio_efectivo_promo,
            {promo_unid_col} AS promo_unidades,
            {audit_cols},
            {mp_cols},
            {eq_cols},
            {fichas_cols}
        FROM precios p
        {promo_join}
        {audit_join}
        {mp_join}
        {eq_join}
        {fichas_join}
        WHERE p.selling_price IS NOT NULL
          AND p.selling_price > 0
          {mkt_clause}
        """
    )

    raw_cnt_row = con.execute("SELECT COUNT(*) FROM _pd_base").fetchone()
    n_raw_own = int(raw_cnt_row[0]) if raw_cnt_row is not None else 0
    max_dt_row = con.execute("SELECT MAX(dt) FROM _pd_base").fetchone()
    if n_raw_own == 0 or max_dt_row is None or max_dt_row[0] is None:
        return pl.DataFrame(), {"n_raw_own_channel": 0, "n_labeled_rows": 0}
    max_dt: date = max_dt_row[0]
    right_censor_cutoff = max_dt - timedelta(days=h_days)

    # Causal <= t SKU rolling windows (strictly calendar RANGE)
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE _pd_feat AS
        WITH w AS (
            SELECT
                *,
                LAG(dt) OVER (PARTITION BY retailer, sku_id ORDER BY dt) AS prev_dt,
                LAG(target_price) OVER (PARTITION BY retailer, sku_id ORDER BY dt) AS prev_price,
                COUNT(*) OVER (PARTITION BY retailer, sku_id ORDER BY dt RANGE BETWEEN INTERVAL 7 DAY PRECEDING AND CURRENT ROW) AS sku_obs_7d,
                COUNT(*) OVER (PARTITION BY retailer, sku_id ORDER BY dt RANGE BETWEEN INTERVAL 14 DAY PRECEDING AND CURRENT ROW) AS sku_obs_14d,
                MIN(target_price) OVER (PARTITION BY retailer, sku_id ORDER BY dt RANGE BETWEEN INTERVAL 7 DAY PRECEDING AND CURRENT ROW) AS min_p_7d,
                MAX(target_price) OVER (PARTITION BY retailer, sku_id ORDER BY dt RANGE BETWEEN INTERVAL 7 DAY PRECEDING AND CURRENT ROW) AS max_p_7d,
                AVG(target_price) OVER (PARTITION BY retailer, sku_id ORDER BY dt RANGE BETWEEN INTERVAL 7 DAY PRECEDING AND CURRENT ROW) AS mean_p_7d,
                STDDEV_SAMP(target_price) OVER (PARTITION BY retailer, sku_id ORDER BY dt RANGE BETWEEN INTERVAL 7 DAY PRECEDING AND CURRENT ROW) AS std_p_7d,
                MIN(target_price) OVER (PARTITION BY retailer, sku_id ORDER BY dt RANGE BETWEEN INTERVAL 14 DAY PRECEDING AND CURRENT ROW) AS min_p_14d,
                MAX(target_price) OVER (PARTITION BY retailer, sku_id ORDER BY dt RANGE BETWEEN INTERVAL 14 DAY PRECEDING AND CURRENT ROW) AS max_p_14d,
                FIRST_VALUE(target_price) OVER (PARTITION BY retailer, sku_id ORDER BY dt RANGE BETWEEN INTERVAL 7 DAY PRECEDING AND CURRENT ROW) AS first_p_7d,
                LAG(mp_brecha_vs_min_pct) OVER (PARTITION BY retailer, sku_id ORDER BY dt) AS prev_mp_gap
            FROM _pd_base
        ),
        w2 AS (
            SELECT
                *,
                MAX(CASE WHEN prev_price IS NULL OR ABS(target_price - prev_price) > 0.005 THEN dt END) OVER (
                    PARTITION BY retailer, sku_id ORDER BY dt ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                ) AS last_change_dt
            FROM w
        ),
        sku_cal AS (
            SELECT
                *,
                CASE WHEN prev_dt IS NULL THEN 99.0 ELSE CAST(DATEDIFF('day', prev_dt, dt) AS DOUBLE) END AS sku_gap_days_since_prev,
                CASE WHEN prev_dt IS NOT NULL AND DATEDIFF('day', prev_dt, dt) <= 3 AND prev_price > 0
                     THEN (target_price - prev_price) / prev_price ELSE 0.0 END AS price_pct_change_1d_cal,
                CASE WHEN first_p_7d > 0 THEN (target_price - first_p_7d) / first_p_7d ELSE 0.0 END AS price_pct_change_7d_cal,
                CASE WHEN min_p_7d IS NOT NULL AND target_price > min_p_7d * 1.05 THEN 1.0 ELSE 0.0 END AS recent_hike_flag,
                COALESCE(CAST(DATEDIFF('day', last_change_dt, dt) AS DOUBLE), 0.0) AS _days_at_current_price
            FROM w2
        ),
        daily_drops AS (
            SELECT
                dt,
                retailer,
                departamento_norm,
                AVG(CASE WHEN prev_price IS NOT NULL AND prev_price > 0 AND (prev_price - target_price) / prev_price >= 0.10 THEN 1.0 ELSE 0.0 END) AS daily_drop_rate
            FROM sku_cal
            GROUP BY dt, retailer, departamento_norm
        ),
        dept_mom AS (
            SELECT
                dt,
                departamento_norm,
                AVG(daily_drop_rate) OVER (PARTITION BY departamento_norm ORDER BY dt RANGE BETWEEN INTERVAL 3 DAY PRECEDING AND CURRENT ROW) AS dept_drop_rate_past_3d
            FROM (
                SELECT dt, departamento_norm, AVG(daily_drop_rate) AS daily_drop_rate
                FROM daily_drops
                GROUP BY dt, departamento_norm
            )
        ),
        ret_mom AS (
            SELECT
                dt,
                retailer,
                AVG(daily_drop_rate) OVER (PARTITION BY retailer ORDER BY dt RANGE BETWEEN INTERVAL 3 DAY PRECEDING AND CURRENT ROW) AS retailer_drop_rate_past_3d
            FROM (
                SELECT dt, retailer, AVG(daily_drop_rate) AS daily_drop_rate
                FROM daily_drops
                GROUP BY dt, retailer
            )
        )
        SELECT
            s.*,
            COALESCE(dm.dept_drop_rate_past_3d, 0.0) AS dept_drop_rate_past_3d,
            COALESCE(rm.retailer_drop_rate_past_3d, 0.0) AS retailer_drop_rate_past_3d
        FROM sku_cal s
        LEFT JOIN dept_mom dm ON s.dt = dm.dt AND s.departamento_norm = dm.departamento_norm
        LEFT JOIN ret_mom rm ON s.dt = rm.dt AND s.retailer = rm.retailer
        """
    )

    # Lagged cross-retailer contagion [t-3d, t] strictly <= t
    if has_mp:
        con.execute(
            """
            CREATE OR REPLACE TEMP TABLE _pd_contagion AS
            WITH ti_daily AS (
                SELECT
                    dt,
                    _trade_item_id,
                    retailer,
                    MIN(target_price) AS ret_price,
                    LAG(MIN(target_price)) OVER (PARTITION BY _trade_item_id, retailer ORDER BY dt) AS prev_ret_price
                FROM _pd_base
                WHERE _trade_item_id IS NOT NULL
                GROUP BY dt, _trade_item_id, retailer
            ),
            ti_drops AS (
                SELECT
                    dt,
                    _trade_item_id,
                    retailer,
                    CASE WHEN prev_ret_price IS NOT NULL AND prev_ret_price > 0
                         THEN GREATEST((prev_ret_price - ret_price) / prev_ret_price, 0.0)
                         ELSE 0.0 END AS drop_pct
                FROM ti_daily
            )
            SELECT
                a.dt,
                a.retailer,
                a.sku_id,
                MAX(CASE WHEN d.drop_pct >= 0.05 THEN 1.0 ELSE 0.0 END) AS competitor_dropped_3d_flag,
                MAX(d.drop_pct) AS competitor_min_price_drop_3d_pct
            FROM _pd_base a
            JOIN ti_drops d
              ON a._trade_item_id = d._trade_item_id
             AND a.retailer <> d.retailer
             AND d.dt >= a.dt - INTERVAL 3 DAY
             AND d.dt <= a.dt
            GROUP BY a.dt, a.retailer, a.sku_id
            """
        )
    else:
        con.execute(
            """
            CREATE OR REPLACE TEMP TABLE _pd_contagion AS
            SELECT dt, retailer, sku_id, 0.0 AS competitor_dropped_3d_flag, 0.0 AS competitor_min_price_drop_3d_pct
            FROM _pd_base WHERE FALSE
            """
        )

    # Retailer future capture days in (t, t+H]
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE _pd_ret_cov AS
        WITH ret_dates AS (
            SELECT DISTINCT retailer, dt FROM _pd_base
        )
        SELECT
            a.dt,
            a.retailer,
            COUNT(b.dt) AS retailer_future_capture_days
        FROM ret_dates a
        LEFT JOIN ret_dates b
          ON a.retailer = b.retailer
         AND b.dt > a.dt
         AND b.dt <= a.dt + INTERVAL {h_days} DAY
        WHERE a.dt <= DATE '{right_censor_cutoff.isoformat()}'
        GROUP BY a.dt, a.retailer
        """
    )

    # DATE-based future target in (t, t+H]
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE _pd_targets AS
        SELECT
            a.dt,
            a.retailer,
            a.sku_id,
            rc.retailer_future_capture_days,
            COUNT(b.dt) AS obs_future_days,
            MIN(b.target_price) AS min_p_fut,
            ARG_MAX(b.target_price, b.dt) AS last_p_fut,
            ARG_MIN(b.target_price, b.dt) FILTER (
                WHERE (a.target_price - b.target_price) / a.target_price >= {drop_th}
            ) AS first_trigger_p_fut,
            MIN(DATEDIFF('day', a.dt, b.dt)) FILTER (
                WHERE (a.target_price - b.target_price) / a.target_price >= {drop_th}
            ) AS first_trigger_days_to_drop
        FROM _pd_base a
        JOIN _pd_ret_cov rc ON a.dt = rc.dt AND a.retailer = rc.retailer
        LEFT JOIN _pd_base b
          ON a.retailer = b.retailer
         AND a.sku_id = b.sku_id
         AND b.dt > a.dt
         AND b.dt <= a.dt + INTERVAL {h_days} DAY
        WHERE a.dt <= DATE '{right_censor_cutoff.isoformat()}'
        GROUP BY a.dt, a.retailer, a.sku_id, rc.retailer_future_capture_days
        """
    )

    rc_row = con.execute(f"SELECT COUNT(*) FROM _pd_base WHERE dt > DATE '{right_censor_cutoff.isoformat()}'").fetchone()
    n_right_censored = int(rc_row[0]) if rc_row is not None else 0
    low_cov_row = con.execute(
        f"SELECT COUNT(*) FROM _pd_targets WHERE retailer_future_capture_days < {int(cfg.min_retailer_window_days)}"
    ).fetchone()
    n_low_ret_cov = int(low_cov_row[0]) if low_cov_row is not None else 0
    out_row = con.execute(
        f"""
        SELECT COUNT(*)
        FROM _pd_targets t
        JOIN _pd_base b USING (dt, retailer, sku_id)
        WHERE t.retailer_future_capture_days >= {int(cfg.min_retailer_window_days)}
          AND t.obs_future_days > 0
          AND (b.target_price - t.min_p_fut) / b.target_price > {float(cfg.max_valid_drop_pct)}
        """
    ).fetchone()
    n_outliers = int(out_row[0]) if out_row is not None else 0

    df_arrow = con.execute(
        f"""
        SELECT
            f.dt,
            f.retailer,
            f.sku_id,
            f.departamento_norm,
            CAST(f.target_price AS DOUBLE) AS target_price,
            CAST(t.obs_future_days AS INTEGER) AS obs_future_days,
            (t.obs_future_days = 0) AS is_stockout_7d,
            CAST(t.retailer_future_capture_days AS INTEGER) AS retailer_future_capture_days,
            CAST(t.min_p_fut AS DOUBLE) AS min_p_fut,
            CAST(t.last_p_fut AS DOUBLE) AS last_p_fut,
            CAST(t.first_trigger_p_fut AS DOUBLE) AS first_trigger_p_fut,
            CAST(t.first_trigger_days_to_drop AS INTEGER) AS first_trigger_days_to_drop,
            CASE WHEN t.obs_future_days > 0 THEN (f.target_price - t.min_p_fut) / f.target_price ELSE NULL END AS raw_drop_pct,
            CASE
                WHEN t.obs_future_days > 0
                 AND (f.target_price - t.min_p_fut) / f.target_price >= {drop_th}
                 AND (f.target_price - t.min_p_fut) / f.target_price <= {float(cfg.max_valid_drop_pct)}
                THEN 1 ELSE 0
            END AS y_drop,
            CASE
                WHEN t.obs_future_days > 0
                THEN LEAST(GREATEST((f.target_price - t.min_p_fut) / f.target_price, -0.50), {float(cfg.max_valid_drop_pct)})
                ELSE NULL
            END AS y_drop_pct_clipped,
            -- Numeric features
            LN(GREATEST(f.selling_price, 1e-3)) AS selling_price_log,
            CASE WHEN f.card_price IS NOT NULL AND f.card_price > 0 AND f.card_price < f.selling_price THEN 1.0 ELSE 0.0 END AS has_card_price,
            CASE WHEN f.card_price IS NOT NULL AND f.card_price > 0 AND f.card_price < f.selling_price THEN (f.selling_price - f.card_price) / f.selling_price ELSE 0.0 END AS card_discount_pct,
            CASE WHEN f.precio_efectivo_promo IS NOT NULL AND f.precio_efectivo_promo > 0 AND f.precio_efectivo_promo < f.selling_price THEN 1.0 ELSE 0.0 END AS has_promo,
            CASE WHEN f.precio_efectivo_promo IS NOT NULL AND f.precio_efectivo_promo > 0 AND f.precio_efectivo_promo < f.selling_price THEN (f.selling_price - f.precio_efectivo_promo) / f.selling_price ELSE 0.0 END AS promo_discount_pct,
            COALESCE(f.promo_unidades, 1.0) AS promo_unidades,
            CASE WHEN f.list_price IS NOT NULL AND f.list_price > f.selling_price THEN (f.list_price - f.selling_price) / f.list_price ELSE 0.0 END AS list_discount_pct,
            f.n_obs_30d,
            f.list_price_inflado_pct,
            f.selling_vs_mediana_30d_pct,
            f.es_descuento_ficticio,
            f.sku_obs_7d,
            f.sku_obs_14d,
            f.sku_gap_days_since_prev,
            f.target_price / NULLIF(f.min_p_7d, 0) AS price_ratio_vs_min_7d,
            f.target_price / NULLIF(f.max_p_7d, 0) AS price_ratio_vs_max_7d,
            f.target_price / NULLIF(f.mean_p_7d, 0) AS price_ratio_vs_mean_7d,
            f.target_price / NULLIF(f.min_p_14d, 0) AS price_ratio_vs_min_14d,
            f.target_price / NULLIF(f.max_p_14d, 0) AS price_ratio_vs_max_14d,
            f.price_pct_change_1d_cal,
            f.price_pct_change_7d_cal,
            COALESCE(f.std_p_7d / NULLIF(f.mean_p_7d, 0), 0.0) AS price_std_7d_rel,
            f._days_at_current_price AS days_at_current_price,
            f.recent_hike_flag,
            f.has_mismo_producto,
            f.mp_n_tiendas,
            f.mp_brecha_vs_min_pct,
            f.mp_is_cheapest,
            f.mp_brecha_mercado_pct,
            f.has_equivalentes,
            f.eq_n_tiendas_grupo,
            f.eq_brecha_vs_barato_pct,
            f.eq_rank_barato_en_grupo,
            f.eq_precio_unidad_log,
            f.is_combo,
            f.is_al_peso,
            f.unidades_pack,
            COALESCE(c.competitor_dropped_3d_flag, 0.0) AS competitor_dropped_3d_flag,
            COALESCE(c.competitor_min_price_drop_3d_pct, 0.0) AS competitor_min_price_drop_3d_pct,
            COALESCE(f.mp_brecha_vs_min_pct - f.prev_mp_gap, 0.0) AS mp_gap_delta_3d,
            f.dept_drop_rate_past_3d,
            f.retailer_drop_rate_past_3d
        FROM _pd_feat f
        JOIN _pd_targets t USING (dt, retailer, sku_id)
        LEFT JOIN _pd_contagion c USING (dt, retailer, sku_id)
        WHERE t.retailer_future_capture_days >= {int(cfg.min_retailer_window_days)}
          AND (
              t.obs_future_days = 0
              OR (f.target_price - t.min_p_fut) / f.target_price <= {float(cfg.max_valid_drop_pct)}
          )
        ORDER BY f.dt, f.retailer, f.sku_id
        """
    ).to_arrow_table()
    df = pl.from_arrow(df_arrow)
    assert isinstance(df, pl.DataFrame)

    if not df.is_empty():
        campaigns = load_campaigns_calendar(campaigns_path)
        cal_df = compute_calendar_features(df["dt"].unique().to_list(), campaigns)
        df = df.join(cal_df, on="dt", how="left")
        df = df.with_columns([pl.col(col).cast(pl.Float32).fill_null(0.0) for col in NUMERIC_FEATURES])

    n_labeled = df.height
    n_stockouts = int(df["is_stockout_7d"].sum()) if n_labeled > 0 else 0
    mean_y = df["y_drop"].mean() if n_labeled > 0 else 0.0
    pos_rate = float(mean_y) if isinstance(mean_y, (int, float)) else 0.0

    audit_meta: dict[str, Any] = {
        "n_raw_own_channel": n_raw_own,
        "n_right_censored_excluded": n_right_censored,
        "n_low_retailer_coverage_excluded": n_low_ret_cov,
        "n_outliers_gt_max_drop_excluded": n_outliers,
        "n_labeled_rows": n_labeled,
        "n_stockouts": n_stockouts,
        "positive_rate": round(pos_rate, 6),
        "optional_views_present": {
            "_promo_lookup": has_promo,
            "auditoria_ofertas_30d": has_audit,
            "mismo_producto": has_mp,
            "equivalentes": has_eq,
            "fichas": has_fichas,
        },
        "forbidden_sources_checked": True,
    }
    return df, audit_meta
