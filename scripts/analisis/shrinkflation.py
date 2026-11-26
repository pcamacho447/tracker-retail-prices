"""Detección de shrinkflation (reducción encubierta de gramaje con alza de precio unitario)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import duckdb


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
                "precio": p_f,
            }
        )

    alerts: list[dict[str, Any]] = []
    for (_, _), series in grouped.items():
        series.sort(key=lambda r: r["dt"])
        for prev, curr in zip(series, series[1:]):
            prev_c = prev["contenido_total"]
            curr_c = curr["contenido_total"]
            if curr_c >= prev_c:
                continue
            reduction_pct = (prev_c - curr_c) / prev_c * 100.0
            if not (min_reduction_pct <= reduction_pct <= max_reduction_pct):
                continue

            u_prev = prev["precio"] / prev_c
            u_curr = curr["precio"] / curr_c
            hike_pct = (u_curr - u_prev) / u_prev * 100.0
            if hike_pct <= min_unit_price_hike_pct:
                continue

            alerts.append(
                {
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
            )

    alerts.sort(key=lambda a: (a["dt_actual"], a["retailer"], a["sku_id"]))
    return alerts


def detect_shrinkflation_from_duckdb(con: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    """Consulta historial DuckDB (`precios` + `fichas`/`productos`) para detectar shrinkflation."""
    tables = {str(r[0]) for r in con.execute("SHOW TABLES").fetchall()}
    if "precios" not in tables or "fichas" not in tables:
        return []
    rows = con.execute(
        """
        SELECT
            p.dt,
            p.retailer,
            p.sku_id,
            f.contenido_total,
            p.selling_price AS precio,
            pr.gtin,
            pr.raw_name
        FROM precios p
        JOIN fichas f USING (retailer, sku_id)
        LEFT JOIN productos pr USING (retailer, sku_id)
        WHERE NOT COALESCE(p.es_marketplace, false)
          AND NOT COALESCE(f.combo, false)
          AND NOT COALESCE(f.al_peso, false)
          AND f.contenido_total IS NOT NULL
          AND f.contenido_total > 0
          AND p.selling_price IS NOT NULL
          AND p.selling_price > 0
        """
    ).fetchall()
    events = [
        {
            "dt": str(r[0]),
            "retailer": r[1],
            "sku_id": r[2],
            "contenido_total": float(r[3]),
            "precio": float(r[4]),
            "gtin": r[5],
            "raw_name": r[6],
        }
        for r in rows
    ]
    return detect_shrinkflation_events(events)
