"""Cálculo de canasta ponderada IPC Lima Metropolitana (INEI) y comparación Líder vs. Marca Propia."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from statistics import median
from typing import Any

import duckdb

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CANASTA_PATH = REPO_ROOT / "config" / "analisis" / "canasta_inei.json"
DEFAULT_MARCAS_PATH = REPO_ROOT / "config" / "matching" / "marcas.json"


def load_canasta_inei(path: Path = DEFAULT_CANASTA_PATH) -> dict[str, Any]:
    """Carga la configuración declarativa de pesos y cantidades mensuales INEI."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_private_label_brands(marcas_path: Path = DEFAULT_MARCAS_PATH) -> tuple[frozenset[str], dict[str, str]]:
    """Carga marcas propias y mapa de submarcas desde config/matching/marcas.json."""
    data = json.loads(Path(marcas_path).read_text(encoding="utf-8"))
    propias = frozenset(str(b).strip().lower() for b in data.get("marcas_propias", []))
    submarcas = {str(k).strip().lower(): str(v).strip().lower() for k, v in data.get("submarcas", {}).items()}
    return propias, submarcas


def calcular_costo_canasta_ponderada(
    precios_tienda: dict[str, float],
    config: dict[str, Any] | None = None,
) -> float:
    """Calcula el costo mensual ponderado de la canasta INEI dado `{type_id: precio_unitario}`."""
    if not precios_tienda:
        return 0.0
    cfg = config if config is not None else load_canasta_inei()
    items_by_type = {it["type_id"]: it for it in cfg.get("items", [])}

    present_weight = 0.0
    weighted_cost = 0.0
    for type_id, price in precios_tienda.items():
        if price is None or price <= 0 or type_id not in items_by_type:
            continue
        it = items_by_type[type_id]
        qty = float(it["cantidad_mensual_hogar"])
        w = float(it["peso_relativo"])
        weighted_cost += float(price) * qty * w
        present_weight += w

    if present_weight <= 0.0:
        return 0.0
    # Re-normaliza al total de la canasta cuando solo está disponible un subconjunto de ítems
    return round(weighted_cost / present_weight, 4)


def comparar_canasta_lider_vs_propia(
    con: duckdb.DuckDBPyConnection,
    *,
    dt: date | None = None,
    config: dict[str, Any] | None = None,
    marcas_path: Path = DEFAULT_MARCAS_PATH,
) -> list[dict[str, Any]]:
    """Compara costo mensual INEI entre Marcas Líderes y Marcas Propias por cadena en `equivalentes`."""
    cfg = config if config is not None else load_canasta_inei()
    propias, submarcas = load_private_label_brands(marcas_path)
    target_types = {it["type_id"] for it in cfg.get("items", [])}

    dt_filter = f"WHERE dt = DATE '{dt.isoformat()}'" if dt is not None else ""
    rows = con.execute(
        f"""
        SELECT retailer, split_part(group_code, ':', 1) AS type_id, lower(coalesce(marca_norm, '')) AS marca, precio_por_unidad_base
        FROM equivalentes
        {dt_filter}
        """
    ).fetchall()

    # Agrupar precios por (retailer, segmento, type_id)
    buckets: dict[str, dict[str, dict[str, list[float]]]] = {}
    for retailer, type_id, marca, unit_price in rows:
        if type_id not in target_types or unit_price is None or unit_price <= 0:
            continue
        madre = submarcas.get(marca, marca)
        seg = "propia" if madre in propias or marca in propias else "lider"
        buckets.setdefault(str(retailer), {"lider": {}, "propia": {}})[seg].setdefault(str(type_id), []).append(float(unit_price))

    results: list[dict[str, Any]] = []
    for retailer in sorted(buckets):
        lider_prices = {tid: median(vals) for tid, vals in buckets[retailer]["lider"].items() if vals}
        propia_prices = {tid: median(vals) for tid, vals in buckets[retailer]["propia"].items() if vals}
        shared_types = set(lider_prices) & set(propia_prices)
        if shared_types:
            costo_lider = calcular_costo_canasta_ponderada({k: lider_prices[k] for k in shared_types}, cfg)
            costo_propia = calcular_costo_canasta_ponderada({k: propia_prices[k] for k in shared_types}, cfg)
        else:
            costo_lider = calcular_costo_canasta_ponderada(lider_prices, cfg)
            costo_propia = calcular_costo_canasta_ponderada(propia_prices, cfg)
        ahorro_pct = round((costo_lider - costo_propia) / costo_lider * 100.0, 2) if costo_lider > 0 else 0.0
        results.append(
            {
                "retailer": retailer,
                "n_tipos_comparados": len(shared_types) if shared_types else len(lider_prices),
                "costo_lider": costo_lider,
                "costo_propia": costo_propia,
                "ahorro_pct": ahorro_pct,
            }
        )
    return results
