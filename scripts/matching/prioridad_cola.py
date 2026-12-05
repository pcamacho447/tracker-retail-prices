"""Cálculo de prioridad de negocio para la cola de revisión humana (`revisar.py`)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import duckdb

from scripts.matching.equivalentes import ComparisonRules, load_comparison_rules
from scripts.matching.extractor import norm_text


def _load_inei_weights(repo: Path) -> dict[str, float]:
    cfg_path = Path(repo) / "config" / "analisis" / "canasta_inei.json"
    if not cfg_path.exists():
        return {}
    data = json.loads(cfg_path.read_text(encoding="utf-8"))
    weights: dict[str, float] = {}
    entries = data.get("items") or data.get("productos") or []
    for entry in entries:
        tid = entry.get("type_id")
        if tid:
            peso = entry.get("peso_relativo") if entry.get("peso_relativo") is not None else entry.get("peso", 0.0)
            weights[str(tid)] = float(peso)
    return weights


def _load_ti_group_types(repo: Path) -> dict[str, str]:
    id_dir = Path(repo) / "data" / "tablas" / "identidad"
    bcg = id_dir / "bridge_trade_item_comparison_group.parquet"
    dcg = id_dir / "dim_comparison_group.parquet"
    if not bcg.exists() or not dcg.exists():
        return {}
    con = duckdb.connect()
    try:
        cols_info = con.sql(f"DESCRIBE SELECT * FROM read_parquet('{dcg.as_posix()}')").fetchall()
        col_names = {str(r[0]) for r in cols_info}
        if "group_code" in col_names:
            expr = "split_part(d.group_code, ':', 1)"
        elif "comparability_rule" in col_names:
            expr = "split_part(d.comparability_rule->>'group_code', ':', 1)"
        else:
            return {}
        rows = con.sql(
            f"""
            SELECT b.trade_item_id, {expr} AS type_id
            FROM read_parquet('{bcg.as_posix()}') b
            JOIN read_parquet('{dcg.as_posix()}') d USING (comparison_group_id)
            """
        ).fetchall()
    finally:
        con.close()
    return {str(r[0]): str(r[1]) for r in rows if r[0] and r[1]}


def load_queue_signals(repo: Path, *, ventana_dias: int = 14) -> dict[str, Any]:
    """Carga señales de rotación, canal, departamento y Canasta INEI desde Parquets/configs."""
    repo = Path(repo).resolve()
    inei_weights = _load_inei_weights(repo)
    try:
        cg_rules: ComparisonRules | None = load_comparison_rules()
    except Exception:
        cg_rules = None
    ti_group_type = _load_ti_group_types(repo)

    precios_dir = repo / "data" / "tablas" / "precios"
    pqs = sorted(precios_dir.glob("dt=*.parquet")) if precios_dir.exists() else []
    if not pqs:
        return {
            "has_precios_data": False,
            "sku_stats": {},
            "ti_group_type": ti_group_type,
            "inei_weights": inei_weights,
            "cg_rules": cg_rules,
        }

    recent_pqs = pqs[-max(1, int(ventana_dias)) :]
    rec_sql = ", ".join(f"'{p.as_posix()}'" for p in recent_pqs)
    all_sql = ", ".join(f"'{p.as_posix()}'" for p in pqs)

    con = duckdb.connect()
    try:
        rows = con.sql(
            f"""
            WITH win AS (
                SELECT dt, retailer, sku_id, selling_price, list_price, card_price,
                       promociones, es_marketplace, departamento
                FROM read_parquet([{rec_sql}], union_by_name=true)
            ),
            ret_max AS (
                SELECT retailer, MAX(dt) AS max_dt, COUNT(DISTINCT dt) AS total_dts
                FROM win
                GROUP BY retailer
            ),
            ordered AS (
                SELECT *,
                       LAG(selling_price) OVER (PARTITION BY retailer, sku_id ORDER BY dt) AS prev_price
                FROM win
            ),
            agg AS (
                SELECT
                    o.retailer,
                    o.sku_id,
                    arg_max(o.es_marketplace, o.dt) AS es_marketplace,
                    arg_max(o.departamento, o.dt) AS departamento,
                    COUNT(DISTINCT o.dt) AS dias_obs,
                    MAX(o.dt) = MAX(rm.max_dt) AS activo_ult_dt,
                    MAX(rm.total_dts) AS total_dts,
                    SUM(CASE WHEN o.prev_price IS NOT NULL AND ABS(o.selling_price - o.prev_price) > 0.005 THEN 1 ELSE 0 END) AS n_cambios,
                    SUM(
                        CASE WHEN (o.list_price IS NOT NULL AND o.selling_price IS NOT NULL AND o.selling_price < o.list_price - 0.005)
                               OR o.card_price IS NOT NULL
                               OR (o.promociones IS NOT NULL AND len(o.promociones) > 0)
                        THEN 1 ELSE 0 END
                    ) AS n_promos,
                    MEDIAN(o.selling_price) AS precio_med
                FROM ordered o
                JOIN ret_max rm USING (retailer)
                GROUP BY o.retailer, o.sku_id
            ),
            hist_mkt AS (
                SELECT retailer, sku_id, arg_max(es_marketplace, dt) AS es_mkt_hist
                FROM read_parquet([{all_sql}], union_by_name=true)
                GROUP BY retailer, sku_id
            )
            SELECT
                COALESCE(a.retailer, h.retailer) AS retailer,
                COALESCE(a.sku_id, h.sku_id) AS sku_id,
                COALESCE(a.es_marketplace, h.es_mkt_hist, false) AS es_marketplace,
                a.departamento,
                COALESCE(a.dias_obs, 0) AS dias_obs,
                COALESCE(a.activo_ult_dt, false) AS activo_ult_dt,
                COALESCE(a.total_dts, 1) AS total_dts,
                COALESCE(a.n_cambios, 0) AS n_cambios,
                COALESCE(a.n_promos, 0) AS n_promos,
                a.precio_med
            FROM hist_mkt h
            LEFT JOIN agg a USING (retailer, sku_id)
            """
        ).fetchall()
    finally:
        con.close()

    sku_stats: dict[tuple[str, str], dict[str, Any]] = {}
    for r in rows:
        dias_obs = int(r[4] or 0)
        total_dts = max(1, int(r[6] or 1))
        n_cambios = int(r[7] or 0)
        n_promos = int(r[8] or 0)
        sku_stats[(str(r[0]), str(r[1]))] = {
            "es_marketplace": bool(r[2]),
            "departamento": r[3],
            "dias_obs": dias_obs,
            "activo_ult_dt": bool(r[5]),
            "tasa_presencia": dias_obs / total_dts,
            "tasa_cambio_precio": (n_cambios / max(dias_obs - 1, 1)) if dias_obs > 1 else 0.0,
            "tasa_promo": (n_promos / dias_obs) if dias_obs > 0 else 0.0,
            "precio_med": float(r[9]) if r[9] is not None else None,
        }

    return {
        "has_precios_data": True,
        "sku_stats": sku_stats,
        "ti_group_type": ti_group_type,
        "inei_weights": inei_weights,
        "cg_rules": cg_rules,
    }


def _match_lexical_type(text: str, cg_rules: ComparisonRules | None) -> str | None:
    if not text or cg_rules is None:
        return None
    norm = norm_text(text)
    for tr in cg_rules.tipos:
        inc = tr.get("_include_re") or []
        exc = tr.get("_exclude_re") or []
        if any(p.search(norm) for p in inc) and not any(p.search(norm) for p in exc):
            return str(tr["type_id"])
    return None


def score_queue_item(
    item: dict[str, Any],
    sku_info: dict[str, Any],
    signals: dict[str, Any],
    cand_own_retailers: set[str],
) -> dict[str, Any]:
    """Calcula el score compuesto (0-100) y banderas de filtrado para un ítem de cola."""
    ret = str(item["retailer"])
    sid = str(item["sku_id"])
    st = signals.get("sku_stats", {}).get((ret, sid))
    has_precios = bool(signals.get("has_precios_data", False))

    es_mkt_sku = bool(st["es_marketplace"]) if st is not None else (item.get("own_channel") == "marketplace")
    es_mkt_cand = bool(item.get("cand_is_marketplace") in ("t", "true", True))
    es_marketplace_any = es_mkt_sku or es_mkt_cand
    activo_reciente = (st["dias_obs"] > 0) if (has_precios and st is not None) else (not has_precios)

    ev = item.get("evidence") or {}
    guards = ev.get("guards") or {}
    hard_conflict = any(
        guards.get(k) == "c"
        for k in ("g_marca", "g_contenido", "g_pack", "g_envase", "g_combo", "g_al_peso")
    )
    solo_residuo_conflict = (
        item.get("reason") == "codigo_con_conflicto"
        and guards.get("g_residuo") == "c"
        and not hard_conflict
    )

    n_tiendas_propias_cand = len(set(cand_own_retailers) - {ret})

    # Canasta INEI / equivalentes
    ti_group_type = signals.get("ti_group_type", {})
    inei_weights = signals.get("inei_weights", {})
    cg_rules = signals.get("cg_rules")

    cand_ti = item.get("candidate_trade_item_id")
    own_ti = item.get("own_trade_item_id")
    type_id = ti_group_type.get(str(cand_ti or "")) or ti_group_type.get(str(own_ti or ""))
    inei_tier = "none"
    if type_id:
        inei_tier = "exacto" if type_id in inei_weights else "equivalente_no_inei"
    else:
        raw_text = f"{sku_info.get('raw_name') or ''} {item.get('cand_description') or ''}"
        lex_tid = _match_lexical_type(raw_text, cg_rules)
        if lex_tid:
            type_id = lex_tid
            inei_tier = "probable" if lex_tid in inei_weights else "equivalente_no_inei"

    peso_inei = float(inei_weights.get(type_id or "", 0.0))
    if inei_tier == "exacto":
        s_inei = 20.0 + 15.0 * min(1.0, peso_inei / 0.105)
    elif inei_tier == "probable":
        s_inei = 0.75 * (20.0 + 15.0 * min(1.0, peso_inei / 0.105))
    elif inei_tier == "equivalente_no_inei":
        s_inei = 12.0
    else:
        s_inei = 0.0

    if n_tiendas_propias_cand >= 3:
        s_multitienda = 25.0
    elif n_tiendas_propias_cand == 2:
        s_multitienda = 18.0
    elif n_tiendas_propias_cand == 1:
        s_multitienda = 10.0
    else:
        s_multitienda = 0.0

    dias_obs = int(st["dias_obs"]) if st else 0
    tasa_pres = float(st["tasa_presencia"]) if st else 0.0
    activo_ult = bool(st["activo_ult_dt"]) if st else False
    tasa_cambio = float(st["tasa_cambio_precio"]) if st else 0.0
    tasa_promo = float(st["tasa_promo"]) if st else 0.0
    precio_med = st["precio_med"] if st else None

    s_disp = 10.0 * tasa_pres * (1.0 if activo_ult else 0.4)
    s_din = 6.0 * min(1.0, tasa_cambio / 0.25) + 4.0 * tasa_promo
    if precio_med is not None and precio_med <= 80.0:
        s_ticket = 5.0
    elif precio_med is not None and precio_med <= 200.0:
        s_ticket = 2.5
    else:
        s_ticket = 0.0
    s_rotacion = s_disp + s_din + s_ticket

    raw_prio = float(item.get("priority") or 0.0)
    clamped_prio = max(0.0, min(1.0, raw_prio))
    s_matching = 12.0 * clamped_prio + (3.0 if (item.get("reason") == "abstencion_n3" or solo_residuo_conflict) else 0.0)

    impact_score = round(s_inei + s_multitienda + s_rotacion + s_matching, 2)
    return {
        "impact_score": impact_score,
        "s_inei": round(s_inei, 2),
        "s_multitienda": round(s_multitienda, 2),
        "s_rotacion": round(s_rotacion, 2),
        "s_matching": round(s_matching, 2),
        "es_marketplace_any": es_marketplace_any,
        "activo_reciente": activo_reciente,
        "dias_obs": dias_obs,
        "tasa_cambio_precio": round(tasa_cambio, 3),
        "precio_med": precio_med,
        "departamento": (st["departamento"] if st else None) or sku_info.get("category_path") or "",
        "inei_tier": inei_tier,
        "inei_type_id": type_id,
        "peso_inei": peso_inei,
        "n_tiendas_propias_cand": n_tiendas_propias_cand,
        "solo_residuo_conflict": solo_residuo_conflict,
    }


def filter_and_rank_queue(
    queue: list[dict[str, Any]],
    prod_map: dict[tuple[str, str], dict[str, Any]],
    signals: dict[str, Any],
    *,
    exclude_marketplace: bool = True,
    solo_activos: bool = True,
    solo_inei: bool = False,
    solo_equivalentes: bool = False,
    solo_residuo: bool = False,
    min_tiendas_cand: int = 0,
    min_dias_obs: int = 0,
    departamento: str | None = None,
    orden: str = "impacto",
    limit: int | None = 50,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Enriquece, filtra, ordena y luego recorta a `limit`."""
    enriched: list[dict[str, Any]] = []
    before_mkt = 0
    before_inact = 0
    for item in queue:
        sku_key = (str(item["retailer"]), str(item["sku_id"]))
        sku_info = prod_map.get(sku_key, {"retailer": item["retailer"], "sku_id": item["sku_id"]})
        raw_cand_rets = str(item.get("cand_own_retailers") or "")
        cand_own_rets = {r.strip() for r in raw_cand_rets.split(",") if r.strip()}
        imp = score_queue_item(item, sku_info, signals, cand_own_rets)
        if imp["es_marketplace_any"]:
            before_mkt += 1
        if not imp["activo_reciente"]:
            before_inact += 1
        row = dict(item)
        row["impact"] = imp
        enriched.append(row)

    dept_sub = departamento.strip().lower() if departamento else None
    filtered: list[dict[str, Any]] = []
    for row in enriched:
        imp = row["impact"]
        if exclude_marketplace and imp["es_marketplace_any"]:
            continue
        if solo_activos and not imp["activo_reciente"]:
            continue
        if solo_inei and imp["inei_tier"] not in ("exacto", "probable"):
            continue
        if solo_equivalentes and imp["inei_tier"] == "none":
            continue
        if solo_residuo and not imp["solo_residuo_conflict"]:
            continue
        if min_tiendas_cand > 0 and imp["n_tiendas_propias_cand"] < min_tiendas_cand:
            continue
        if min_dias_obs > 0 and imp["dias_obs"] < min_dias_obs:
            continue
        if dept_sub and dept_sub not in str(imp["departamento"]).lower():
            continue
        filtered.append(row)

    if orden == "inei":
        filtered.sort(key=lambda r: (-r["impact"]["s_inei"], -r["impact"]["impact_score"], int(r["queue_id"])))
    elif orden == "b4":
        filtered.sort(key=lambda r: (-r["impact"]["n_tiendas_propias_cand"], -r["impact"]["impact_score"], int(r["queue_id"])))
    elif orden == "rotacion":
        filtered.sort(key=lambda r: (-r["impact"]["s_rotacion"], -r["impact"]["impact_score"], int(r["queue_id"])))
    elif orden == "impacto":
        filtered.sort(key=lambda r: (-r["impact"]["impact_score"], -float(r.get("priority") or 0.0), int(r["queue_id"])))

    by_reason_ret: Counter[tuple[str, str]] = Counter(
        (str(r["reason"]), str(r["retailer"])) for r in filtered
    )
    stats = {
        "total_pending": len(queue),
        "excluded_marketplace": before_mkt,
        "excluded_inactive": before_inact,
        "filtered_total": len(filtered),
        "inei_count": sum(1 for r in filtered if r["impact"]["inei_tier"] in ("exacto", "probable")),
        "equivalentes_count": sum(1 for r in filtered if r["impact"]["inei_tier"] != "none"),
        "b4_potential": sum(1 for r in filtered if r["impact"]["n_tiendas_propias_cand"] >= 3),
        "b3_potential": sum(1 for r in filtered if r["impact"]["n_tiendas_propias_cand"] == 2),
        "solo_residuo_count": sum(1 for r in filtered if r["impact"]["solo_residuo_conflict"]),
        "by_reason_retailer": [
            {"reason": k[0], "retailer": k[1], "count": v}
            for k, v in sorted(by_reason_ret.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
    }

    if limit is not None:
        filtered = filtered[: max(1, int(limit))]
    return filtered, stats


def format_queue_summary(stats: dict[str, Any]) -> str:
    """Formatea resumen tabular de la cola para `--resumen`."""
    lines = [
        f"Cola pendiente total: {stats['total_pending']}  |  Marketplace: {stats['excluded_marketplace']}  |  Inactivos: {stats['excluded_inactive']}",
        f"Elegibles tras filtros: {stats['filtered_total']}  |  Canasta INEI: {stats['inei_count']}  |  Equivalentes: {stats['equivalentes_count']}",
        f"Potencial B4 (3->4 tiendas): {stats['b4_potential']}  |  Potencial B3: {stats['b3_potential']}  |  Solo g_residuo: {stats['solo_residuo_count']}",
        "Desglose por motivo × retailer:",
    ]
    for row in stats.get("by_reason_retailer", []):
        lines.append(f"  - {row['reason']:<24} {row['retailer']:<10} {row['count']}")
    return "\n".join(lines)
