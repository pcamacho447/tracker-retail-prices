"""Detección de shrinkflation (reducción encubierta de gramaje con alza de precio unitario)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import duckdb


def _build_shrinkflation_alert(
    prev: dict[str, Any],
    curr: dict[str, Any],
    *,
    min_reduction_pct: float,
    max_reduction_pct: float,
    min_unit_price_hike_pct: float,
) -> dict[str, Any] | None:
    """Evalúa un par `(prev, curr)` válido en la misma unidad y retorna alerta si aplica."""
    if prev["unit"] and curr["unit"] and prev["unit"] != curr["unit"]:
        return None
    prev_c = prev["contenido_total"]
    curr_c = curr["contenido_total"]
    if curr_c >= prev_c:
        return None
    reduction_pct = (prev_c - curr_c) / prev_c * 100.0
    if not (min_reduction_pct <= reduction_pct <= max_reduction_pct):
        return None

    u_prev = prev["precio"] / prev_c
    u_curr = curr["precio"] / curr_c
    hike_pct = (u_curr - u_prev) / u_prev * 100.0
    if hike_pct <= min_unit_price_hike_pct:
        return None

    return {
        "retailer": curr["retailer"],
        "sku_id": curr["sku_id"],
        "gtin": curr["gtin"],
        "raw_name": curr["raw_name"],
        "dt_anterior": prev["dt"],
        "dt_actual": curr["dt"],
        "contenido_anterior": prev_c,
        "contenido_actual": curr_c,
        "precio_anterior": prev["precio"],
        "precio_actual": curr["precio"],
        "delta_contenido_pct": round(-reduction_pct, 2),
        "alza_precio_unitario_pct": round(hike_pct, 2),
    }


def detect_shrinkflation_events(
    events: list[dict[str, Any]],
    *,
    min_reduction_pct: float = 3.0,
    max_reduction_pct: float = 25.0,
    min_unit_price_hike_pct: float = 5.0,
) -> list[dict[str, Any]]:
    """Detecta reducciones de `contenido_total` entre 3 % y 25 % con alza unitaria > 5 %."""
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for ev in events:
        cont = ev.get("contenido_total")
        price = ev.get("precio") if ev.get("precio") is not None else ev.get("selling_price")
        dt_val = ev.get("dt")
        if cont is None or price is None or dt_val is None:
            continue
        try:
            c_f = float(cont)
            p_f = float(price)
        except (TypeError, ValueError):
            continue
        if c_f <= 0 or p_f <= 0:
            continue
        key_id = str(ev.get("gtin") or ev.get("sku_id") or "")
        if not key_id:
            continue
        ret = str(ev.get("retailer") or "")
        grouped[(ret, key_id)].append(
            {
                "dt": str(dt_val),
                "retailer": ret,
                "sku_id": str(ev.get("sku_id") or ""),
                "gtin": ev.get("gtin"),
                "raw_name": ev.get("raw_name"),
                "contenido_total": c_f,
                "unit": str(ev.get("contenido_unidad_base") or "").strip().lower(),
                "precio": p_f,
            }
        )

    alerts: list[dict[str, Any]] = []
    thresholds = {
        "min_reduction_pct": min_reduction_pct,
        "max_reduction_pct": max_reduction_pct,
        "min_unit_price_hike_pct": min_unit_price_hike_pct,
    }
    for (_, _), series in grouped.items():
        by_sku: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for rec in series:
            by_sku[rec["sku_id"]].append(rec)

        # Evaluar transiciones intra-SKU dentro de cada sku_id
        sku_windows: list[list[dict[str, Any]]] = []
        for sku_id in sorted(by_sku):
            sku_series = sorted(by_sku[sku_id], key=lambda r: r["dt"])
            sku_windows.append(sku_series)
            for prev, curr in zip(sku_series, sku_series[1:], strict=False):
                alert = _build_shrinkflation_alert(prev, curr, **thresholds)
                if alert is not None:
                    alerts.append(alert)

        # Si coexisten múltiples sku_id bajo un GTIN, solo comparar reemplazos no solapados en fechas
        if len(sku_windows) > 1:
            sku_windows.sort(key=lambda w: (w[0]["dt"], w[-1]["dt"], w[0]["sku_id"]))
            for prev_w, curr_w in zip(sku_windows, sku_windows[1:], strict=False):
                if curr_w[0]["dt"] > prev_w[-1]["dt"]:
                    alert = _build_shrinkflation_alert(prev_w[-1], curr_w[0], **thresholds)
                    if alert is not None:
                        alerts.append(alert)

    alerts.sort(key=lambda a: (a["dt_actual"], a["retailer"], a["sku_id"]))
    return alerts


def detect_shrinkflation_from_duckdb(con: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    """Consulta historial DuckDB (`precios` + `fichas`/`productos`) para detectar shrinkflation."""
    tables = {str(r[0]) for r in con.execute("SHOW TABLES").fetchall()}
    if "precios" not in tables or "fichas" not in tables:
        return []
    precios_cols = {str(r[0]) for r in con.execute("DESCRIBE precios").fetchall()}
    mkt_clause = "AND NOT COALESCE(p.es_marketplace, false)" if "es_marketplace" in precios_cols else ""
    has_productos = "productos" in tables
    prod_select = "pr.gtin, pr.raw_name" if has_productos else "NULL::VARCHAR AS gtin, NULL::VARCHAR AS raw_name"
    prod_join = "LEFT JOIN productos pr USING (retailer, sku_id)" if has_productos else ""
    rows = con.execute(
        f"""
        SELECT
            p.retailer,
            p.sku_id,
            f.contenido_total,
            f.contenido_unidad_base,
            {prod_select},
            min(p.dt) AS dt_min,
            arg_min(p.selling_price, p.dt) AS precio_min_dt,
            max(p.dt) AS dt_max,
            arg_max(p.selling_price, p.dt) AS precio_max_dt
        FROM precios p
        JOIN fichas f USING (retailer, sku_id)
        {prod_join}
        WHERE NOT COALESCE(f.combo, false)
          AND NOT COALESCE(f.al_peso, false)
          AND f.contenido_total IS NOT NULL
          AND f.contenido_total > 0
          AND p.selling_price IS NOT NULL
          AND p.selling_price > 0
          {mkt_clause}
        GROUP BY p.retailer, p.sku_id, f.contenido_total, f.contenido_unidad_base, gtin, raw_name
        """
    ).fetchall()
    events: list[dict[str, Any]] = []
    for retailer, sku_id, cont, unit, gtin, raw_name, dt_min, p_min, dt_max, p_max in rows:
        base = {
            "retailer": retailer,
            "sku_id": sku_id,
            "contenido_total": float(cont),
            "contenido_unidad_base": unit,
            "gtin": gtin,
            "raw_name": raw_name,
        }
        events.append({**base, "dt": str(dt_min), "precio": float(p_min)})
        if str(dt_max) != str(dt_min):
            events.append({**base, "dt": str(dt_max), "precio": float(p_max)})
    return detect_shrinkflation_events(events)
