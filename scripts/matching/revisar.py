"""Herramienta interactiva de revisión humana en terminal (`make revisar-cola`, § 7.8).

Muestra cada caso pendiente de `match_review_queue` lado a lado (SKU vs Trade Item candidato)
con nombres, atributos, candados, puntaje y motivo. Las decisiones quedan permanentes en
`match_review_log`, `match_decision` (`level='H'`) y `bridge_sku_trade_item` (SCD2 atómico, A5).
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any
from collections.abc import Callable

import duckdb

from scripts.matching import load_rules
from scripts.matching.db import execute_transaction_with_csv, has_columns, query_csv
from scripts.matching.extractor import CompiledRules, extract_record_v1
from scripts.matching.identidad import DEFAULT_MARKET_ID, critical_signature, det_uuid, export_identity_parquet
from scripts.matching.prioridad_cola import filter_and_rank_queue, format_queue_summary, load_queue_signals

LIMA_TZ = timezone(timedelta(hours=-5))


def _load_product_info_map(repo: Path) -> dict[tuple[str, str], dict[str, Any]]:
    """Carga raw_name, brand, category_path, gtin, gtin_interno y product_url desde productos/*.parquet."""
    prod_dir = Path(repo) / "data" / "tablas" / "productos"
    pqs = sorted(prod_dir.glob("*.parquet")) if prod_dir.exists() else []
    if not pqs:
        return {}
    p_sql = ", ".join(f"'{p.as_posix()}'" for p in pqs)
    con = duckdb.connect()
    try:
        rows = con.sql(
            f"""
            SELECT retailer, sku_id, raw_name, brand, category_path, gtin, coalesce(gtin_interno, false) AS gtin_interno, product_url
            FROM (
                SELECT *, ROW_NUMBER() OVER (PARTITION BY retailer, sku_id ORDER BY last_seen DESC) AS rn
                FROM read_parquet([{p_sql}], union_by_name=true)
            )
            WHERE rn = 1
            """
        ).fetchall()
    finally:
        con.close()
    return {
        (str(r[0]), str(r[1])): {
            "retailer": str(r[0]),
            "sku_id": str(r[1]),
            "raw_name": r[2] or "",
            "brand": r[3] or "",
            "category_path": r[4] or "",
            "gtin": r[5],
            "gtin_interno": bool(r[6]),
            "product_url": r[7] or "",
        }
        for r in rows
    }


def fetch_pending_queue(
    *,
    motivo: str | None = None,
    reason: str | None = None,
    retailer: str | None = None,
    limit: int | None = 50,
    database: str | None = None,
    env: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Obtiene los ítems pendientes de match_review_queue con datos del Trade Item candidato."""
    clauses = ["q.status = 'pending'"]
    # Validar filtros contra whitelist simple para cero riesgo SQL
    valid_motivos = {"codigo_con_conflicto", "abstencion_n3", "multiples_trade_items", "colision_gtin_distinto", "cambio_sku_humano"}
    valid_rets = {"plazavea", "metro", "wong", "tottus"}
    eff_motivo = reason or motivo
    if eff_motivo:
        if eff_motivo not in valid_motivos:
            raise ValueError(f"Motivo inválido: {eff_motivo}")
        clauses.append(f"q.reason = '{eff_motivo}'")
    if retailer:
        r_low = retailer.lower()
        if r_low not in valid_rets:
            raise ValueError(f"Retailer inválido: {retailer}")
        clauses.append(f"q.retailer = '{r_low}'")

    where_sql = " AND ".join(clauses)
    limit_sql = f"LIMIT {max(1, min(int(limit), 5000))}" if limit is not None else ""

    # Detectar si migración 004 ya está aplicada en la BD destino
    has_004 = has_columns("bridge_sku_trade_item", ["channel"], database=database, env=env)
    own_ch_expr = "b_own.channel" if has_004 else "'own'"
    cand_mkt_expr = "COALESCE(ti.is_marketplace_only, false)" if has_004 else "false"
    cand_own_filter = "AND b3.channel = 'own'" if has_004 else ""

    sql = f"""
    SELECT
        q.queue_id,
        q.retailer,
        q.sku_id,
        q.candidate_trade_item_id::text AS candidate_trade_item_id,
        q.reason,
        q.priority::double precision AS priority,
        q.evidence::text AS evidence_json,
        b_own.bridge_id AS own_bridge_id,
        b_own.trade_item_id::text AS own_trade_item_id,
        b_own.sku_fingerprint AS own_fingerprint,
        {own_ch_expr} AS own_channel,
        {cand_mkt_expr} AS cand_is_marketplace,
        (
            SELECT COALESCE(string_agg(DISTINCT b3.retailer, ',' ORDER BY b3.retailer), '')
            FROM bridge_sku_trade_item b3
            WHERE b3.trade_item_id = q.candidate_trade_item_id
              AND b3.valid_to IS NULL
              {cand_own_filter}
        ) AS cand_own_retailers,
        ti.commercial_description AS cand_description,
        ti.brand AS cand_brand,
        ti.pack_units AS cand_pack_units,
        ti.contenido_total::double precision AS cand_contenido_total,
        ti.contenido_unidad_base AS cand_contenido_unit,
        ti.presentation AS cand_envase,
        ti.estado AS cand_estado,
        rep.retailer AS cand_rep_retailer,
        rep.sku_id AS cand_rep_sku_id
    FROM match_review_queue q
    LEFT JOIN bridge_sku_trade_item b_own
        ON b_own.retailer = q.retailer AND b_own.sku_id = q.sku_id AND b_own.valid_to IS NULL
    LEFT JOIN dim_trade_item ti
        ON ti.trade_item_id = q.candidate_trade_item_id
    LEFT JOIN LATERAL (
        SELECT retailer, sku_id
        FROM bridge_sku_trade_item b2
        WHERE b2.trade_item_id = q.candidate_trade_item_id AND b2.valid_to IS NULL
        ORDER BY CASE WHEN b2.retailer <> q.retailer THEN 0 ELSE 1 END, b2.bridge_id ASC
        LIMIT 1
    ) rep ON TRUE
    WHERE {where_sql}
    ORDER BY q.priority DESC, q.created_at ASC, q.queue_id ASC
    {limit_sql}
    """
    raw_rows = query_csv(sql, database=database, env=env)
    rows: list[dict[str, Any]] = []
    for raw in raw_rows:
        item: dict[str, Any] = dict(raw)
        try:
            item["evidence"] = json.loads(raw["evidence_json"]) if raw.get("evidence_json") else {}
        except Exception:
            item["evidence"] = {}
        rows.append(item)
    return rows


def render_review_card(
    item: dict[str, Any],
    sku_info: dict[str, Any],
    cand_info: dict[str, Any] | None,
    index: int,
    total: int,
    show_links: bool = False,
) -> str:
    """Formatea la pantalla lado a lado para la revisión humana."""
    ev = item.get("evidence") or {}
    guards = ev.get("guards") or {}
    ml_score = ev.get("ml_score")
    fs_score = ev.get("fs_score")
    if isinstance(ml_score, int | float):
        score_label = f"ML={ml_score:.3f}"
    elif isinstance(fs_score, int | float):
        score_label = f"FS={fs_score:.2f}"
    else:
        score_label = "FS=—"

    lines = [
        "=" * 92,
        f"Revisión humana {index}/{total}  |  queue_id={item['queue_id']}  |  motivo={item['reason']}  |  prioridad={item.get('priority')}  |  {score_label}",
        "-" * 92,
        f"[A · SKU pendiente]  {item['retailer']} ({item['sku_id']})",
        f"  Nombre : {sku_info.get('raw_name') or '(sin nombre)'}",
        f"  Marca  : {sku_info.get('brand') or '—'}   |  GTIN: {sku_info.get('gtin') or '—'}",
        f"  Cat    : {sku_info.get('category_path') or '—'}",
    ]
    if show_links and sku_info.get("product_url"):
        lines.append(f"  URL    : {sku_info['product_url']}")
    imp = item.get("impact")
    if isinstance(imp, dict):
        canal_lbl = "mkt" if imp.get("es_marketplace_any") else "propio"
        inei_lbl = imp.get("inei_type_id") or imp.get("inei_tier") or "—"
        n_ti = int(imp.get("n_tiendas_propias_cand") or 0)
        p_med = imp.get("precio_med")
        p_str = f"S/{p_med:.2f}" if isinstance(p_med, int | float) else "S/—"
        lines.append(
            f"  Impacto: Score={imp.get('impact_score', 0):.1f} | Canal={canal_lbl} | INEI={inei_lbl} | "
            f"Tiendas={n_ti}->{n_ti + 1} | Rot={imp.get('dias_obs', 0)}d · {int(round(float(imp.get('tasa_cambio_precio', 0)) * 100))}% cambios · {p_str}"
        )

    lines.append("-" * 92)
    cand_ret = item.get("cand_rep_retailer") or "trade_item"
    cand_sku = item.get("cand_rep_sku_id") or (item.get("candidate_trade_item_id") or "")[:12]
    cand_name = (cand_info.get("raw_name") if cand_info else None) or item.get("cand_description") or "(sin descripción)"
    cand_brand = (cand_info.get("brand") if cand_info else None) or item.get("cand_brand") or "—"
    cand_gtin = cand_info.get("gtin") if cand_info else None
    cand_cat = cand_info.get("category_path") if cand_info else None
    lines.extend([
        f"[B · Trade Item candidato]  {cand_ret} ({cand_sku})  [{item.get('cand_estado') or '—'}]",
        f"  Nombre : {cand_name}",
        f"  Marca  : {cand_brand}   |  GTIN: {cand_gtin or '—'}",
        f"  Cat    : {cand_cat or '—'}",
        f"  Ficha B: pack={item.get('cand_pack_units') or '—'} · cont={item.get('cand_contenido_total') or '—'}{item.get('cand_contenido_unit') or ''} · envase={item.get('cand_envase') or '—'}",
    ])
    if show_links and cand_info and cand_info.get("product_url"):
        lines.append(f"  URL    : {cand_info['product_url']}")

    lines.append("-" * 92)
    if guards:
        g_str = "  ".join(f"{k}={v}" for k, v in guards.items())
        lines.append(f"Candados: {g_str}")
    solo_a = ev.get("solo_a") or []
    solo_b = ev.get("solo_b") or []
    if solo_a or solo_b:
        lines.append(f"Solo en A: {' · '.join(solo_a) if solo_a else '(ninguna)'}")
        lines.append(f"Solo en B: {' · '.join(solo_b) if solo_b else '(ninguna)'}")
    lines.append("=" * 92)
    return "\n".join(lines)


def apply_human_decision(
    item: dict[str, Any],
    decision: str,
    *,
    sku_info: dict[str, Any],
    cand_info: dict[str, Any] | None,
    note: str = "",
    rule_version: str,
    reviewer: str = "propietario",
    database: str | None = None,
    env: dict[str, str] | None = None,
) -> str:
    """Persiste la decisión humana en una sola transacción atómica (match_review_log + match_decision + SCD2 + queue)."""
    if decision not in ("MATCH", "NON_MATCH", "UNCERTAIN"):
        raise ValueError(f"Decisión inválida: {decision}")

    now_iso = datetime.now(LIMA_TZ).isoformat()
    ret = str(item["retailer"])
    sid = str(item["sku_id"])
    reason = str(item.get("reason") or "abstencion")
    cand_ti = item.get("candidate_trade_item_id")
    own_ti = item.get("own_trade_item_id")
    own_fp = item.get("own_fingerprint") or ""
    ev = item.get("evidence") or {}
    model_ver = ev.get("model_version")
    effective_fp = str(ev.get("sku_fingerprint") or own_fp or "")
    effective_crit_sig = ev.get("critical_sig")

    compiled = CompiledRules(load_rules())
    ext_sku = extract_record_v1(
        sku_info.get("raw_name"),
        sku_info.get("brand"),
        sku_info.get("measurement_unit"),
        compiled,
    )
    if not effective_crit_sig:
        effective_crit_sig = critical_signature(sku_info, ext_sku)

    cand_a_json = json.dumps({
        "retailer": ret,
        "sku_id": sid,
        "raw_name": sku_info.get("raw_name"),
        "brand": sku_info.get("brand"),
        "gtin": sku_info.get("gtin"),
    }, ensure_ascii=False)
    cand_b_json = json.dumps({
        "trade_item_id": cand_ti,
        "retailer": item.get("cand_rep_retailer"),
        "sku_id": item.get("cand_rep_sku_id"),
        "raw_name": (cand_info.get("raw_name") if cand_info else None) or item.get("cand_description"),
        "brand": (cand_info.get("brand") if cand_info else None) or item.get("cand_brand"),
    }, ensure_ascii=False)

    outcome = {"MATCH": "match", "NON_MATCH": "no_match", "UNCERTAIN": "abstencion"}[decision]
    is_human_change_detach = (reason == "cambio_sku_humano" and decision == "NON_MATCH")
    prov_detach_ti = det_uuid(f"prov:{ret}:{sid}") if is_human_change_detach else None
    if decision == "MATCH" and cand_ti:
        target_ti = cand_ti
    elif is_human_change_detach:
        target_ti = prov_detach_ti
    else:
        target_ti = own_ti

    did = det_uuid(f"human:{item['queue_id']}:{ret}:{sid}:{decision}:{now_iso}")
    q_status = "dismissed" if decision == "UNCERTAIN" else "resolved"

    dec_ev = json.dumps({
        "queue_id": int(item["queue_id"]),
        "reason": reason,
        "note": note,
        "candidate_trade_item_id": cand_ti,
        "prev_trade_item_id": own_ti,
        "sku_fingerprint": effective_fp,
        "critical_sig": effective_crit_sig,
        "reviewer": reviewer,
    }, ensure_ascii=False)

    close_sku_rows: list[list[Any]] = []
    new_ti_rows: list[list[Any]] = []
    new_bridge_rows: list[list[Any]] = []
    new_gtin_rows: list[list[Any]] = []
    ti_confirm_rows: list[list[Any]] = []
    dismiss_siblings_rows: list[list[Any]] = []

    if decision == "MATCH" and cand_ti:
        close_sku_rows.append([ret, sid, now_iso])
        new_bridge_rows.append([
            ret, DEFAULT_MARKET_ID, sid, cand_ti, "H", 1.0, "confirmed",
            model_ver, rule_version, now_iso, now_iso, did, effective_fp, False,
        ])
        ti_confirm_rows.append([cand_ti, "confirmado"])
        if sku_info.get("gtin") and not sku_info.get("gtin_interno"):
            new_gtin_rows.append([str(sku_info["gtin"]), False, "global", cand_ti, now_iso])
        dismiss_siblings_rows.append([ret, sid, int(item["queue_id"]), now_iso])
    elif is_human_change_detach and prov_detach_ti is not None:
        # El SKU cambió de producto en la tienda: desligar del Trade Item previo 'H' y mover a provisional propio
        raw_nq = ext_sku.get("contenido_valor")
        safe_nq = float(raw_nq) if (raw_nq is not None and 0 < float(raw_nq) < 10_000_000) else None
        raw_ct = ext_sku.get("contenido_total")
        safe_ct = float(raw_ct) if (raw_ct is not None and 0 < float(raw_ct) < 1_000_000_000) else None
        raw_pu = ext_sku.get("unidades")
        safe_pu = min(max(1, int(raw_pu)), 100_000) if raw_pu is not None else 1
        new_ti_rows.append([
            prov_detach_ti, sku_info.get("gtin"), (ext_sku.get("marca_norm") or "")[:128] or None,
            (ext_sku.get("marca_madre") or "")[:128] or None, (sku_info.get("raw_name") or "")[:500],
            safe_nq, (ext_sku.get("contenido_unidad") or "")[:32] or None, safe_pu,
            (ext_sku.get("envase") or "")[:64] or None, None,
            " ".join(ext_sku.get("tokens_variante") or []) or None, "provisional", rule_version,
            None, bool(ext_sku.get("combo", False)), bool(ext_sku.get("al_peso", False)),
            safe_ct, (ext_sku.get("contenido_unidad_base") or "")[:16] or None, ext_sku.get("core_key") or None,
        ])
        close_sku_rows.append([ret, sid, now_iso])
        new_bridge_rows.append([
            ret, DEFAULT_MARKET_ID, sid, prov_detach_ti, "PROVISIONAL", 0.0, "provisional",
            model_ver, rule_version, now_iso, now_iso, did, effective_fp, False,
        ])
        dismiss_siblings_rows.append([ret, sid, int(item["queue_id"]), now_iso])

    payloads = {
        "review_log": [[cand_a_json, cand_b_json, reason[:48], decision, reviewer, note or None, model_ver, now_iso]],
        "decision": [[did, None, ret, sid, target_ti, "H", outcome, 1.0 if decision == "MATCH" else 0.0, dec_ev, rule_version, model_ver, now_iso]],
        "new_ti": new_ti_rows,
        "close_sku": close_sku_rows,
        "new_b": new_bridge_rows,
        "confirm_ti": ti_confirm_rows,
        "new_gtin": new_gtin_rows,
        "queue_upd": [[int(item["queue_id"]), q_status, now_iso]],
        "dismiss_sib": dismiss_siblings_rows,
    }

    sql = """
BEGIN;
SELECT pg_advisory_xact_lock(918273645);

CREATE TEMP TABLE tmp_rlog (
    candidate_a JSONB, candidate_b JSONB, suggested_match VARCHAR(48), final_decision VARCHAR(32),
    reviewer VARCHAR(128), decision_reason TEXT, model_version VARCHAR(64), reviewed_at TIMESTAMPTZ
) ON COMMIT DROP;
\\copy tmp_rlog FROM '{review_log}' WITH (FORMAT csv, NULL '__PG_NULL__')
INSERT INTO match_review_log (
    candidate_a, candidate_b, suggested_match, final_decision, reviewer, decision_reason, model_version, reviewed_at
) SELECT * FROM tmp_rlog;

CREATE TEMP TABLE tmp_nti (
    trade_item_id UUID, gtin VARCHAR(14), brand VARCHAR(128), marca_madre VARCHAR(128),
    commercial_description TEXT, net_quantity NUMERIC(12,4), net_quantity_unit VARCHAR(32),
    pack_units INTEGER, presentation VARCHAR(64), product_type VARCHAR(128), variant TEXT,
    estado VARCHAR(24), rule_version VARCHAR(80), exact_key TEXT, combo BOOLEAN, al_peso BOOLEAN,
    contenido_total NUMERIC(14,4), contenido_unidad_base VARCHAR(16), core_key TEXT
) ON COMMIT DROP;
\\copy tmp_nti FROM '{new_ti}' WITH (FORMAT csv, NULL '__PG_NULL__')
INSERT INTO dim_trade_item (
    trade_item_id, gtin, brand, marca_madre, commercial_description, net_quantity,
    net_quantity_unit, pack_units, presentation, product_type, variant, estado,
    rule_version, exact_key, combo, al_peso, contenido_total, contenido_unidad_base, core_key
) SELECT * FROM tmp_nti
ON CONFLICT (trade_item_id) DO UPDATE SET
    brand = EXCLUDED.brand,
    marca_madre = EXCLUDED.marca_madre,
    commercial_description = EXCLUDED.commercial_description,
    net_quantity = EXCLUDED.net_quantity,
    net_quantity_unit = EXCLUDED.net_quantity_unit,
    pack_units = EXCLUDED.pack_units,
    presentation = EXCLUDED.presentation,
    variant = EXCLUDED.variant,
    rule_version = EXCLUDED.rule_version,
    combo = EXCLUDED.combo,
    al_peso = EXCLUDED.al_peso,
    contenido_total = EXCLUDED.contenido_total,
    contenido_unidad_base = EXCLUDED.contenido_unidad_base,
    core_key = EXCLUDED.core_key,
    updated_at = NOW();

CREATE TEMP TABLE tmp_dec (
    decision_id UUID, run_id UUID, retailer VARCHAR(32), sku_id VARCHAR(64),
    trade_item_id UUID, level VARCHAR(16), outcome VARCHAR(24), score NUMERIC(8,4),
    evidence JSONB, rule_version VARCHAR(80), model_version VARCHAR(80), decided_at TIMESTAMPTZ
) ON COMMIT DROP;
\\copy tmp_dec FROM '{decision}' WITH (FORMAT csv, NULL '__PG_NULL__')
INSERT INTO match_decision (
    decision_id, run_id, retailer, sku_id, trade_item_id, level, outcome,
    score, evidence, rule_version, model_version, decided_at
) SELECT * FROM tmp_dec;

CREATE TEMP TABLE tmp_csku (retailer VARCHAR(32), sku_id VARCHAR(64), valid_to TIMESTAMPTZ) ON COMMIT DROP;
\\copy tmp_csku FROM '{close_sku}' WITH (FORMAT csv, NULL '__PG_NULL__')
UPDATE bridge_sku_trade_item b SET valid_to = c.valid_to FROM tmp_csku c
WHERE b.retailer = c.retailer AND b.sku_id = c.sku_id AND b.valid_to IS NULL;

CREATE TEMP TABLE tmp_nb (
    retailer VARCHAR(32), market_id VARCHAR(32), sku_id VARCHAR(64), trade_item_id UUID,
    match_method VARCHAR(32), confidence_score NUMERIC(5,4), match_status VARCHAR(32),
    model_version VARCHAR(80), rule_version VARCHAR(80), valid_from TIMESTAMPTZ,
    verified_at TIMESTAMPTZ, decision_id UUID, sku_fingerprint VARCHAR(64), is_store_duplicate BOOLEAN
) ON COMMIT DROP;
\\copy tmp_nb FROM '{new_b}' WITH (FORMAT csv, NULL '__PG_NULL__')
INSERT INTO bridge_sku_trade_item (
    retailer, market_id, sku_id, trade_item_id, match_method, confidence_score, match_status,
    model_version, rule_version, valid_from, verified_at, decision_id, sku_fingerprint, is_store_duplicate
)
SELECT
    nb.retailer, nb.market_id, nb.sku_id, nb.trade_item_id, nb.match_method, nb.confidence_score, nb.match_status,
    nb.model_version, nb.rule_version, nb.valid_from, nb.verified_at, nb.decision_id, nb.sku_fingerprint,
    CASE
        WHEN nb.match_method = 'H' THEN EXISTS (
            SELECT 1 FROM bridge_sku_trade_item x
            WHERE x.trade_item_id = nb.trade_item_id
              AND x.retailer = nb.retailer
              AND x.sku_id <> nb.sku_id
              AND x.valid_to IS NULL
        )
        ELSE nb.is_store_duplicate
    END
FROM tmp_nb nb;

CREATE TEMP TABLE tmp_cti (trade_item_id UUID, estado VARCHAR(24)) ON COMMIT DROP;
\\copy tmp_cti FROM '{confirm_ti}' WITH (FORMAT csv, NULL '__PG_NULL__')
UPDATE dim_trade_item d SET estado = u.estado, updated_at = NOW()
FROM tmp_cti u WHERE d.trade_item_id = u.trade_item_id AND d.estado <> u.estado;

CREATE TEMP TABLE tmp_ng (
    gtin VARCHAR(14), gtin_interno BOOLEAN, retailer_scope VARCHAR(32),
    trade_item_id UUID, first_seen_at TIMESTAMPTZ
) ON COMMIT DROP;
\\copy tmp_ng FROM '{new_gtin}' WITH (FORMAT csv, NULL '__PG_NULL__')
INSERT INTO trade_item_gtin (gtin, gtin_interno, retailer_scope, trade_item_id, first_seen_at)
SELECT * FROM tmp_ng
ON CONFLICT (gtin, gtin_interno, retailer_scope) DO UPDATE SET
    trade_item_id = EXCLUDED.trade_item_id;

CREATE TEMP TABLE tmp_qu (queue_id BIGINT, status VARCHAR(24), resolved_at TIMESTAMPTZ) ON COMMIT DROP;
\\copy tmp_qu FROM '{queue_upd}' WITH (FORMAT csv, NULL '__PG_NULL__')
UPDATE match_review_queue q SET status = u.status, resolved_at = u.resolved_at
FROM tmp_qu u WHERE q.queue_id = u.queue_id;

CREATE TEMP TABLE tmp_dsib (retailer VARCHAR(32), sku_id VARCHAR(64), keep_queue_id BIGINT, resolved_at TIMESTAMPTZ) ON COMMIT DROP;
\\copy tmp_dsib FROM '{dismiss_sib}' WITH (FORMAT csv, NULL '__PG_NULL__')
UPDATE match_review_queue q SET status = 'dismissed', resolved_at = s.resolved_at
FROM tmp_dsib s
WHERE q.retailer = s.retailer AND q.sku_id = s.sku_id AND q.status = 'pending' AND q.queue_id <> s.keep_queue_id;

COMMIT;
"""
    execute_transaction_with_csv(sql, payloads, database=database, env=env)
    return did


def run_review_session(
    repo: Path,
    *,
    motivo: str | None = None,
    reason: str | None = None,
    retailer: str | None = None,
    limit: int = 50,
    exclude_marketplace: bool = True,
    solo_activos: bool = True,
    solo_inei: bool = False,
    solo_equivalentes: bool = False,
    solo_residuo: bool = False,
    min_tiendas_cand: int = 0,
    min_dias_obs: int = 0,
    departamento: str | None = None,
    ventana_dias: int = 14,
    orden: str = "impacto",
    resumen: bool = False,
    input_fn: Callable[[str], str] = input,
    database: str | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Ejecuta la sesión interactiva de revisión humana en terminal."""
    repo = Path(repo).resolve()
    rules = load_rules()
    eff_motivo = reason or motivo
    raw_queue = fetch_pending_queue(motivo=eff_motivo, retailer=retailer, limit=None, database=database, env=env)
    prod_map = _load_product_info_map(repo)
    signals = load_queue_signals(repo, ventana_dias=ventana_dias)
    queue, stats = filter_and_rank_queue(
        raw_queue,
        prod_map,
        signals,
        exclude_marketplace=exclude_marketplace,
        solo_activos=solo_activos,
        solo_inei=solo_inei,
        solo_equivalentes=solo_equivalentes,
        solo_residuo=solo_residuo,
        min_tiendas_cand=min_tiendas_cand,
        min_dias_obs=min_dias_obs,
        departamento=departamento,
        orden=orden,
        limit=limit,
    )
    if resumen:
        print(format_queue_summary(stats))
        return {"reviewed": 0, "MATCH": 0, "NON_MATCH": 0, "UNCERTAIN": 0, "skipped": 0, "summary": stats}
    if not queue:
        print("No hay casos pendientes en match_review_queue con esos filtros.")
        return {"reviewed": 0, "MATCH": 0, "NON_MATCH": 0, "UNCERTAIN": 0, "skipped": 0}
    counts = {"reviewed": 0, "MATCH": 0, "NON_MATCH": 0, "UNCERTAIN": 0, "skipped": 0}
    total = len(queue)
    resolved_skus: set[tuple[str, str]] = set()
    vacated_tis: set[str] = set()
    bridges_changed = False

    for idx, item in enumerate(queue, 1):
        sku_key = (str(item["retailer"]), str(item["sku_id"]))
        cand_ti = item.get("candidate_trade_item_id")
        # Saltar automáticamente ítems que quedaron obsoletos por una decisión previa en la misma sesión
        if sku_key in resolved_skus:
            continue
        if cand_ti and cand_ti in vacated_tis:
            continue
        if item.get("reason") != "cambio_sku_humano" and cand_ti and not item.get("cand_rep_sku_id"):
            continue

        sku_info = prod_map.get(sku_key, {"retailer": item["retailer"], "sku_id": item["sku_id"]})
        cand_key = (str(item.get("cand_rep_retailer") or ""), str(item.get("cand_rep_sku_id") or ""))
        cand_info = prod_map.get(cand_key)
        show_links = False
        note = ""

        while True:
            print()
            print(render_review_card(item, sku_info, cand_info, idx, total, show_links=show_links))
            try:
                ans = input_fn(
                    "¿Es el mismo producto?  s sí (MATCH) · n no (NON_MATCH) · ? duda (UNCERTAIN) · l ver enlaces · a nota · k saltar · q salir\n> "
                ).strip().lower()
            except (EOFError, KeyboardInterrupt):
                ans = "q"

            if ans == "q":
                print("Saliendo de revisión humana (todo lo decidido quedó guardado).")
                break
            if ans == "l":
                show_links = True
                continue
            if ans == "a":
                note = input_fn("Nota: ").strip()
                continue
            if ans == "k":
                counts["skipped"] += 1
                break
            if ans in ("s", "n", "?"):
                dec = {"s": "MATCH", "n": "NON_MATCH", "?": "UNCERTAIN"}[ans]
                apply_human_decision(
                    item,
                    dec,
                    sku_info=sku_info,
                    cand_info=cand_info,
                    note=note,
                    rule_version=rules.version,
                    database=database,
                    env=env,
                )
                counts["reviewed"] += 1
                counts[dec] += 1
                if dec == "MATCH":
                    resolved_skus.add(sku_key)
                    bridges_changed = True
                    if item.get("own_trade_item_id") and item.get("own_trade_item_id") != cand_ti:
                        vacated_tis.add(str(item["own_trade_item_id"]))
                elif dec == "NON_MATCH" and item.get("reason") == "cambio_sku_humano":
                    resolved_skus.add(sku_key)
                    bridges_changed = True
                print(f"Guardado: {dec} (nivel H permanente).")
                break
            print("Opción no válida. Usa s, n, ?, l, a, k o q.")

        if ans == "q":
            break

    if bridges_changed:
        export_identity_parquet(repo / "data" / "tablas" / "identidad", database=database, env=env)
        from scripts.historial import open_history
        open_history(repo)
        print("Parquet de identidad y vistas Gold de historial.duckdb actualizados.")

    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Revisión humana interactiva de la cola de identidades (E1.8.4).")
    parser.add_argument("--repo", default=".", help="Raíz del repositorio")
    parser.add_argument("--motivo", "--reason", dest="motivo", default=None, help="Filtrar por motivo (abstencion_n3, codigo_con_conflicto, multiples_trade_items, cambio_sku_humano)")
    parser.add_argument("--retailer", default=None, help="Filtrar por tienda (tottus, plazavea, metro, wong)")
    parser.add_argument("--limite", type=int, default=50, help="Máximo de casos a mostrar en la sesión")
    parser.add_argument("--incluir-marketplace", action="store_true", help="Incluir SKUs marketplace (excluidos por defecto)")
    parser.add_argument("--incluir-inactivos", action="store_true", help="Incluir SKUs sin observaciones recientes en precios")
    parser.add_argument("--solo-inei", action="store_true", help="Restringir a productos de Canasta INEI")
    parser.add_argument("--solo-equivalentes", action="store_true", help="Restringir a productos cubiertos por comparacion.json")
    parser.add_argument("--solo-residuo", action="store_true", help="Restringir a codigo_con_conflicto con solo g_residuo='c'")
    parser.add_argument("--min-tiendas-cand", type=int, default=0, help="Mínimo de tiendas propias ya presentes en el Trade Item candidato")
    parser.add_argument("--min-dias-obs", type=int, default=0, help="Mínimo de días observados en ventana reciente")
    parser.add_argument("--departamento", default=None, help="Filtrar por departamento (subcadena case-insensitive)")
    parser.add_argument("--ventana-dias", type=int, default=14, help="Ventana de días para métricas de rotación")
    parser.add_argument("--orden", choices=["impacto", "inei", "b4", "rotacion", "original"], default="impacto", help="Criterio de ordenamiento")
    parser.add_argument("--resumen", action="store_true", help="Imprimir resumen agregado de la cola sin iniciar sesión interactiva")
    args = parser.parse_args(argv)

    run_review_session(
        Path(args.repo),
        motivo=args.motivo,
        retailer=args.retailer,
        limit=args.limite,
        exclude_marketplace=not args.incluir_marketplace,
        solo_activos=not args.incluir_inactivos,
        solo_inei=args.solo_inei,
        solo_equivalentes=args.solo_equivalentes,
        solo_residuo=args.solo_residuo,
        min_tiendas_cand=args.min_tiendas_cand,
        min_dias_obs=args.min_dias_obs,
        departamento=args.departamento,
        ventana_dias=args.ventana_dias,
        orden=args.orden,
        resumen=args.resumen,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
