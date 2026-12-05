"""Generador incremental de candidatos probabilísticos (Fellegi-Sunter v1) hacia match_review_queue.

N3 (aprobación automática por puntaje) permanece APAGADO (§ 7.4): este módulo solo ordena
candidatos sin conflicto crítico (A3) y encola los mejores para revisión humana (H).
"""

from __future__ import annotations

import argparse
import json
import math
import random
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

from scripts.matching import RULES_SEMVER, RulesBundle, load_rules
from scripts.matching.comparador import compare_extracted_v1
from scripts.matching.db import execute_transaction_with_csv, query_csv
from scripts.matching.extractor import CompiledRules, extract_record_v1
from scripts.matching.fs_model import FSModel, FS_MODEL_SEMVER, _tfidf_cos, load_fs_model
from scripts.matching.identidad import _trade_item_to_ext, critical_signature, det_uuid, load_catalog_with_fichas, load_pg_state

LIMA_TZ = timezone(timedelta(hours=-5))
ML_MODEL_SEMVER = "ml-v2.0.0"
EXPLORE_BANDS = ("b1_ge_85", "b2_70_85", "b3_50_70", "b4_lt_50")
_EXPLORE_REMAINDER_ORDER = ("b3_50_70", "b2_70_85", "b4_lt_50", "b1_ge_85")


def _candidate_norm_score(cand: dict[str, Any]) -> float:
    """Normaliza el puntaje de un candidato a [0.0, 1.0] para estratificación."""
    if cand.get("ml_score") is not None:
        return max(0.0, min(1.0, float(cand["ml_score"])))
    val = float(cand.get("fs_score", 0.0))
    if 0.0 <= val <= 1.0:
        return val
    return 1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, val))))


def _assign_score_band(norm_score: float) -> str:
    """Asigna una banda de puntaje para muestreo de exploración."""
    if norm_score >= 0.85:
        return "b1_ge_85"
    if norm_score >= 0.70:
        return "b2_70_85"
    if norm_score >= 0.50:
        return "b3_50_70"
    return "b4_lt_50"


def _annotate_sampling(cand: dict[str, Any], stratum: str, prob: float) -> dict[str, Any]:
    ev = cand.setdefault("evidence", {})
    ev["sampling_stratum"] = stratum
    ev["sampling_prob"] = round(float(prob), 6)
    return cand


def _select_candidates_with_exploration(
    candidates: list[dict[str, Any]],
    limit: int,
    explore_frac: float = 0.0,
    explore_seed: int = 42,
) -> list[dict[str, Any]]:
    """Selecciona hasta `limit` candidatos combinando explotación top-N y exploración estratificada."""
    if not (0.0 <= explore_frac <= 1.0):
        raise ValueError(f"explore_frac debe estar en [0.0, 1.0], recibido: {explore_frac}")

    ordered = sorted(
        candidates,
        key=lambda x: (
            x.get("priority", 0.0),
            x.get("fs_score", 0.0),
            x.get("retailer", ""),
            x.get("sku_id", ""),
            x.get("candidate_trade_item_id", ""),
        ),
        reverse=True,
    )

    if limit <= 0 or len(ordered) <= limit:
        return [
            _annotate_sampling(c, f"census_{_assign_score_band(_candidate_norm_score(c))}", 1.0)
            for c in ordered
        ]

    if explore_frac == 0.0:
        return [_annotate_sampling(c, "exploit_top", 1.0) for c in ordered[:limit]]

    n_explore = max(0, min(limit, int(round(limit * explore_frac))))
    n_exploit = limit - n_explore
    exploit_selected = [_annotate_sampling(c, "exploit_top", 1.0) for c in ordered[:n_exploit]]
    remaining_pool = ordered[n_exploit:]

    pools: dict[str, list[dict[str, Any]]] = {b: [] for b in EXPLORE_BANDS}
    for cand in remaining_pool:
        band = _assign_score_band(_candidate_norm_score(cand))
        pools[band].append(cand)

    quotas: dict[str, int] = {b: 0 for b in EXPLORE_BANDS}
    rem = n_explore
    while rem > 0:
        eligible = [b for b in EXPLORE_BANDS if quotas[b] < len(pools[b])]
        if not eligible:
            break
        base = rem // len(eligible)
        if base > 0:
            for b in eligible:
                add = min(base, len(pools[b]) - quotas[b])
                quotas[b] += add
                rem -= add
        else:
            for b in _EXPLORE_REMAINDER_ORDER:
                if rem <= 0:
                    break
                if quotas[b] < len(pools[b]):
                    quotas[b] += 1
                    rem -= 1
            break

    rng = random.Random(explore_seed)
    explore_selected: list[dict[str, Any]] = []
    for b in EXPLORE_BANDS:
        q_b = quotas[b]
        if q_b <= 0:
            continue
        pool_b = pools[b]
        sampled = rng.sample(pool_b, q_b)
        prob = round(q_b / len(pool_b), 6)
        for cand in sampled:
            explore_selected.append(_annotate_sampling(cand, f"explore_{b}", prob))

    return exploit_selected + explore_selected


def _load_ml_scorer_lazy(scorer: str, model_path: Path | None, repo: Path) -> Any:
    """Carga perezosa de scorer ML (`catboost` o `xgboost`) sin requerir librerías ML en modo `fs`."""
    if scorer not in ("catboost", "xgboost"):
        raise ValueError(f"Scorer no soportado: {scorer}")
    try:
        from scripts.ml.scorer import load_ml_scorer
    except (ImportError, ModuleNotFoundError) as exc:
        raise RuntimeError(
            f"Dependencias ML no instaladas para --scorer {scorer}. "
            "Ejecuta `make ml-setup` y corre con $(VENV_ML)/bin/python."
        ) from exc

    resolved_path = Path(model_path) if model_path is not None else (Path(repo) / "models" / f"{scorer}_v2")
    if not resolved_path.exists():
        raise RuntimeError(
            f"Modelo ML no encontrado en {resolved_path}. Ejecuta `make ml-train` primero."
        )
    return load_ml_scorer(resolved_path)


def _load_human_rejected_pairs(*, database: str | None = None, env: dict[str, str] | None = None) -> set[tuple[str, str, str]]:
    """Lee pares (retailer, sku_id, candidate_trade_item_id) que un humano ya descartó como NON_MATCH."""
    rows = query_csv(
        """
        SELECT candidate_a->>'retailer' AS retailer,
               candidate_a->>'sku_id' AS sku_id,
               candidate_b->>'trade_item_id' AS ti_id
        FROM match_review_log
        WHERE final_decision IN ('NON_MATCH', 'UNCERTAIN')
          AND candidate_a->>'retailer' IS NOT NULL
          AND candidate_a->>'sku_id' IS NOT NULL
          AND candidate_b->>'trade_item_id' IS NOT NULL
        """,
        database=database,
        env=env,
    )
    return {(str(r["retailer"]), str(r["sku_id"]), str(r["ti_id"])) for r in rows}


def _load_pending_probabilistic_pairs(*, database: str | None = None, env: dict[str, str] | None = None) -> set[tuple[str, str, str]]:
    """Lee pares (retailer, sku_id, candidate_trade_item_id) ya pendientes en match_review_queue."""
    rows = query_csv(
        """
        SELECT retailer, sku_id, candidate_trade_item_id::text AS ti_id
        FROM match_review_queue
        WHERE status = 'pending'
          AND reason IN ('abstencion_n3', 'colision_gtin_distinto')
          AND candidate_trade_item_id IS NOT NULL
        """,
        database=database,
        env=env,
    )
    return {(str(r["retailer"]), str(r["sku_id"]), str(r["ti_id"])) for r in rows}


def generate_probabilistic_candidates(
    sku_records: list[dict[str, Any]],
    *,
    active_bridges: dict[tuple[str, str], dict[str, Any]],
    existing_trade_items: dict[str, dict[str, Any]],
    existing_gtins: dict[tuple[str, bool, str], str],
    rejected_pairs: set[tuple[str, str, str]],
    idf: dict[str, float],
    rules: RulesBundle | None = None,
    model: FSModel | None = None,
    retailer_filter: str | None = None,
    departamento_filter: str | None = None,
    top_k_per_sku: int = 1,
    limit: int = 500,
    min_score: float | None = None,
    pending_pairs: set[tuple[str, str, str]] | None = None,
    scorer: str = "fs",
    ml_scorer: Any | None = None,
    explore_frac: float = 0.0,
    explore_seed: int = 42,
) -> list[dict[str, Any]]:
    """Genera candidatos probabilísticos ordenados por prioridad, sin conflictos críticos (A3)
    y excluyendo marketplace y pares ya descartados por humanos.
    """
    if scorer not in ("fs", "catboost", "xgboost"):
        raise ValueError(f"Scorer no soportado: {scorer}")

    bundle = rules if rules is not None else load_rules()
    compiled = CompiledRules(bundle)
    if scorer == "fs":
        fs = model if model is not None else load_fs_model()
        score_floor = fs.umbral_abstencion_bajo if min_score is None else float(min_score)
    else:
        if ml_scorer is None:
            raise RuntimeError(
                f"Se requiere `ml_scorer` cargado para scorer='{scorer}'. Usa `enqueue_probabilistic_candidates` o `_load_ml_scorer_lazy`."
            )
        fs = None
        score_floor = float(ml_scorer.umbral_abstencion_bajo) if min_score is None else float(min_score)
        from scripts.ml.features import build_pair_text, extract_pair_features_for_inference

    # Mapear trade_item_id -> retailers propios (no marketplace), SKUs activos y GTINs globales
    mkt_by_sku = {(str(r["retailer"]), str(r["sku_id"])): bool(r.get("mkt", False)) for r in sku_records}
    ti_retailers: dict[str, set[str]] = defaultdict(set)
    ti_skus_active: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for (ret, sid), br in active_bridges.items():
        if not mkt_by_sku.get((ret, sid), False):
            ti_retailers[br["trade_item_id"]].add(ret)
            ti_skus_active[br["trade_item_id"]].append((ret, sid))

    ti_global_gtins: dict[str, set[str]] = defaultdict(set)
    for (g_code, g_int, scope), ti_id in existing_gtins.items():
        if not g_int and scope == "global":
            ti_global_gtins[ti_id].add(g_code)

    # Construir índices de blocking sobre Trade Items existentes (solo con al menos 1 SKU propio no-marketplace)
    ti_ext_map: dict[str, dict[str, Any]] = {}
    by_brand: dict[str, list[str]] = defaultdict(list)
    by_brand_unit: dict[tuple[str, str], list[str]] = defaultdict(list)
    by_tok: dict[str, list[str]] = defaultdict(list)

    for ti_id, ti in existing_trade_items.items():
        if not ti_retailers.get(ti_id):
            continue
        if ti.get("combo") or ti.get("al_peso"):
            continue
        ext_ti = _trade_item_to_ext(ti)
        ext_ti["canon"] = f"{ext_ti.get('marca_norm') or ''} {ext_ti.get('core_key') or ''}".strip()
        ti_ext_map[ti_id] = ext_ti
        ti_unit_key = ext_ti.get("contenido_unidad_base") or (
            "u" if ext_ti.get("contenido_estado") == "desconocido" and (ext_ti.get("unidades") or 0) >= 1 else ""
        )
        brands_for_ti: set[str] = set()
        if ext_ti.get("marca_norm"):
            brands_for_ti.add(str(ext_ti["marca_norm"]))
        if ext_ti.get("marca_madre"):
            brands_for_ti.add(str(ext_ti["marca_madre"]))
        for b_key in brands_for_ti:
            by_brand[b_key].append(ti_id)
            if ti_unit_key:
                by_brand_unit[(b_key, ti_unit_key)].append(ti_id)
        for tok in ext_ti.get("core_tokens") or []:
            by_tok[tok].append(ti_id)

    all_candidates: list[dict[str, Any]] = []
    dep_f_norm = (departamento_filter or "").strip().lower()

    for rec in sku_records:
        ret = str(rec["retailer"])
        sid = str(rec["sku_id"])
        if retailer_filter and ret != retailer_filter:
            continue
        if bool(rec.get("mkt", False)):
            # § 7.9: marketplace fuera del matching probabilístico
            continue
        cat_path = str(rec.get("category_path") or "")
        if dep_f_norm and dep_f_norm not in cat_path.lower():
            continue

        bridge = active_bridges.get((ret, sid))
        if bridge is None or bridge.get("match_method") != "PROVISIONAL":
            continue
        own_ti = bridge["trade_item_id"]

        ext = extract_record_v1(
            rec.get("raw_name"),
            rec.get("brand"),
            rec.get("measurement_unit"),
            compiled,
            orig_attrs={
                k: rec.get(k)
                for k in ("orig_tipo_producto", "orig_contenido_neto", "orig_presentacion", "orig_unidades_pack")
            },
        )
        if ext.get("combo") or ext.get("al_peso"):
            continue
        if ext.get("es_marca_propia") and ret not in ("metro", "wong"):
            continue

        # Blocking léxico
        cand_tis: set[str] = set()
        sku_unit_key = ext.get("contenido_unidad_base") or (
            "u" if ext.get("contenido_estado") == "desconocido" and (ext.get("unidades") or 0) >= 1 else ""
        )
        sku_brands = {b for b in (ext.get("marca_norm"), ext.get("marca_madre")) if b}
        for b_key in sku_brands:
            if sku_unit_key:
                cand_tis.update(by_brand_unit.get((b_key, sku_unit_key), ()))
            else:
                cand_tis.update(by_brand.get(b_key, ()))
        tok_hits: Counter[str] = Counter()
        for tok in ext.get("core_tokens") or []:
            for tid in by_tok.get(tok, ()):
                tok_hits[tid] += 1
        for tid, cnt in tok_hits.items():
            if cnt >= 2:
                cand_tis.add(tid)
            elif cnt == 1:
                ec = ti_ext_map[tid]
                if (
                    ext.get("contenido_estado") == "ok"
                    and ec.get("contenido_estado") == "ok"
                    and ec.get("contenido_unidad_base") == ext.get("contenido_unidad_base")
                    and abs(float(ec["contenido_total"]) - float(ext["contenido_total"]))
                    <= 0.01 * max(float(ec["contenido_total"]), float(ext["contenido_total"]), 1.0)
                ):
                    cand_tis.add(tid)
                elif (
                    ext.get("contenido_estado") == "desconocido"
                    and ec.get("contenido_estado") == "desconocido"
                    and ext.get("unidades") == ec.get("unidades")
                    and int(ext.get("unidades") or 0) >= 2
                ):
                    cand_tis.add(tid)

        cand_tis.discard(own_ti)
        if not cand_tis:
            continue

        side_a = {
            "retailer": ret,
            "sku_id": sid,
            "mkt": False,
            "gtin": rec.get("gtin"),
            "gtin_interno": bool(rec.get("gtin_interno", False)),
        }

        sku_scored: list[dict[str, Any]] = []
        sku_crit_sig = critical_signature(rec, ext)
        pending_ml: list[dict[str, Any]] = []
        for tid in cand_tis:
            # Solo cruzar contra Trade Items presentes en otra tienda
            other_rets = ti_retailers.get(tid, set()) - {ret}
            if not other_rets:
                continue
            # Romper simetría entre dos Trade Items provisionales en modo --retailer all
            if retailer_filter is None:
                cand_meta = existing_trade_items.get(tid, {})
                cand_active = ti_skus_active.get(tid, [])
                if cand_meta.get("estado") == "provisional" and len(cand_active) == 1:
                    if (ret, sid) <= cand_active[0]:
                        continue
            if (ret, sid, tid) in rejected_pairs:
                continue
            if pending_pairs and (ret, sid, tid) in pending_pairs:
                continue

            ec = ti_ext_map[tid]
            side_b = {"retailer": "_canonical_", "sku_id": tid, "mkt": False, "gtin": None, "gtin_interno": False}
            g = compare_extracted_v1(side_a, ext, side_b, ec, compiled)

            # Regla A3: jamás proponer en abstención un par con conflicto crítico
            if "c" in (g["g_marca"], g["g_contenido"], g["g_pack"], g["g_envase"], g["g_combo"], g["g_al_peso"]):
                continue

            tf = _tfidf_cos(ext["canon"], ec["canon"], idf)
            sku_gtin = rec.get("gtin")
            diff_gtin = bool(
                sku_gtin and not rec.get("gtin_interno")
                and ti_global_gtins.get(tid)
                and str(sku_gtin) not in ti_global_gtins[tid]
            )
            reason = "colision_gtin_distinto" if diff_gtin else "abstencion_n3"

            if scorer == "fs":
                assert fs is not None
                sc = fs.score(g, tfidf=tf)
                if sc < score_floor:
                    continue

                # Prioridad en [0, 1] con sigmoide sobre fs_score + pequeño bono por cobertura de tiendas
                base_p = 1.0 / (1.0 + math.exp(-0.4 * (sc - 3.0)))
                multi_store_bonus = min(0.08, 0.03 * len(other_rets))
                priority = round(min(0.9999, base_p + multi_store_bonus), 4)

                sku_scored.append({
                    "retailer": ret,
                    "sku_id": sid,
                    "candidate_trade_item_id": tid,
                    "reason": reason,
                    "priority": priority,
                    "fs_score": sc,
                    "tfidf": round(tf, 4),
                    "evidence": {
                        "fs_score": sc,
                        "tfidf": round(tf, 4),
                        "jac": round(float(g["jac"]), 4),
                        "guards": {
                            k: g[k]
                            for k in ("g_marca", "g_contenido", "g_pack", "g_envase", "g_residuo")
                        },
                        "solo_a": g["solo_a"],
                        "solo_b": g["solo_b"],
                        "other_retailers": sorted(other_rets),
                        "sku_fingerprint": rec.get("huella") or bridge.get("sku_fingerprint"),
                        "critical_sig": sku_crit_sig,
                        "model_version": fs.model_version,
                        "rule_version": bundle.version,
                    },
                })
            else:
                feat_row = extract_pair_features_for_inference(
                    rec, ext, ec, other_rets, g, tfidf=tf
                )
                pending_ml.append({
                    "tid": tid,
                    "other_rets": other_rets,
                    "g": g,
                    "tf": tf,
                    "reason": reason,
                    "feat_row": feat_row,
                    "text_a": build_pair_text(rec.get("raw_name"), rec.get("brand"), ext),
                    "text_b": build_pair_text(ec.get("name_norm"), ec.get("brand_norm"), ec),
                })

        if scorer != "fs" and pending_ml:
            assert ml_scorer is not None
            probs = ml_scorer.score_features(
                [p["feat_row"] for p in pending_ml],
                texts_a=[p["text_a"] for p in pending_ml],
                texts_b=[p["text_b"] for p in pending_ml],
            )
            for item, p_cal in zip(pending_ml, probs, strict=False):
                p_val = float(p_cal)
                if p_val < score_floor:
                    continue
                multi_store_bonus = min(0.08, 0.03 * len(item["other_rets"]))
                priority = round(min(0.9999, p_val + multi_store_bonus), 4)
                g = item["g"]
                tf = item["tf"]
                sku_scored.append({
                    "retailer": ret,
                    "sku_id": sid,
                    "candidate_trade_item_id": item["tid"],
                    "reason": item["reason"],
                    "priority": priority,
                    "fs_score": round(p_val, 6),
                    "ml_score": round(p_val, 6),
                    "tfidf": round(tf, 4),
                    "evidence": {
                        "scorer": scorer,
                        "ml_score": round(p_val, 6),
                        "tfidf": round(tf, 4),
                        "jac": round(float(g["jac"]), 4),
                        "guards": {
                            k: g[k]
                            for k in ("g_marca", "g_contenido", "g_pack", "g_envase", "g_residuo")
                        },
                        "solo_a": g["solo_a"],
                        "solo_b": g["solo_b"],
                        "other_retailers": sorted(item["other_rets"]),
                        "sku_fingerprint": rec.get("huella") or bridge.get("sku_fingerprint"),
                        "critical_sig": sku_crit_sig,
                        "model_version": ml_scorer.model_version,
                        "rule_version": bundle.version,
                    },
                })

        sku_scored.sort(key=lambda x: (x["fs_score"], x["tfidf"]), reverse=True)
        all_candidates.extend(sku_scored[:top_k_per_sku])

    return _select_candidates_with_exploration(
        all_candidates,
        limit=limit,
        explore_frac=explore_frac,
        explore_seed=explore_seed,
    )


def enqueue_probabilistic_candidates(
    repo: Path,
    *,
    retailer: str | None = None,
    departamento: str | None = None,
    limit: int = 500,
    max_pending: int | None = 500,
    min_score: float | None = None,
    dry_run: bool = False,
    database: str | None = None,
    env: dict[str, str] | None = None,
    scorer: str = "fs",
    model_path: Path | None = None,
    explore_frac: float = 0.0,
    explore_seed: int = 42,
) -> dict[str, Any]:
    """Corre el blocking + scorer (`fs`, `catboost` o `xgboost`) y encola candidatos en match_review_queue."""
    repo = Path(repo).resolve()
    rules = load_rules()
    if scorer == "fs":
        fs_model = load_fs_model()
        ml_scorer = None
        active_version = fs_model.model_version
        active_semver = FS_MODEL_SEMVER
        active_hash = fs_model.content_hash
    else:
        fs_model = None
        ml_scorer = _load_ml_scorer_lazy(scorer, model_path, repo)
        active_version = ml_scorer.model_version
        active_semver = ML_MODEL_SEMVER
        active_hash = ml_scorer.content_hash

    pending_pairs = _load_pending_probabilistic_pairs(database=database, env=env)
    pending_before = len(pending_pairs)

    if max_pending is not None and max_pending > 0:
        remaining_slots = max(0, max_pending - pending_before)
        if remaining_slots == 0:
            return {
                "dry_run": dry_run,
                "scorer": scorer,
                "model_version": active_version,
                "rule_version": rules.version,
                "retailer_filter": retailer or "all",
                "departamento_filter": departamento or "all",
                "candidates_generated": 0,
                "pending_before": pending_before,
                "pending_after": pending_before,
                "max_pending": max_pending,
                "skipped_at_cap": True,
                "top5_scores": [],
                "reasons": {},
            }
        effective_limit = min(limit, remaining_slots) if limit else remaining_slots
    else:
        effective_limit = limit
    idf_cfg = repo / "config" / "matching" / "idf_v0.json"
    idf_fix = repo / "tests" / "fixtures" / "matching" / "idf_v0.json"
    idf_path = idf_cfg if idf_cfg.exists() else idf_fix
    idf: dict[str, float] = json.loads(idf_path.read_text(encoding="utf-8")) if idf_path.exists() else {}

    sku_records = load_catalog_with_fichas(repo)
    active_bridges, existing_tis, existing_gtins = load_pg_state(database=database, env=env)
    rejected = _load_human_rejected_pairs(database=database, env=env)

    cands = generate_probabilistic_candidates(
        sku_records,
        active_bridges=active_bridges,
        existing_trade_items=existing_tis,
        existing_gtins=existing_gtins,
        rejected_pairs=rejected,
        pending_pairs=pending_pairs,
        idf=idf,
        rules=rules,
        model=fs_model,
        retailer_filter=retailer,
        departamento_filter=departamento,
        limit=effective_limit,
        min_score=min_score,
        scorer=scorer,
        ml_scorer=ml_scorer,
        explore_frac=explore_frac,
        explore_seed=explore_seed,
    )

    now_iso = datetime.now(LIMA_TZ).isoformat()
    run_id = det_uuid(f"prob:{active_version}:{now_iso}:{len(cands)}")

    if not dry_run and cands:
        payloads: dict[str, list[list[Any]]] = {
            "versions": [
                [rules.version, "rules", RULES_SEMVER, rules.rules_hash, json.dumps({"engine": "v1"})],
                [active_version, "model", active_semver, active_hash, json.dumps({"n3_auto_enabled": False, "scorer": scorer})],
            ],
            "runs": [[
                run_id, now_iso, now_iso, "ok", rules.version, active_version,
                len(sku_records), len(sku_records) - len(cands), len(cands),
                0, 0, 0, 0, len(cands), f"probabilistic_queue:retailer={retailer or 'all'}:scorer={scorer}",
            ]],
            "queue": [
                [
                    c["retailer"], c["sku_id"], c["candidate_trade_item_id"],
                    c["reason"], c["priority"], json.dumps(c["evidence"], ensure_ascii=False),
                    "pending", run_id, now_iso,
                ]
                for c in cands
            ],
        }
        sql = """
BEGIN;
SELECT pg_advisory_xact_lock(918273645);
CREATE TEMP TABLE tmp_v (
    version_id VARCHAR(80), kind VARCHAR(16), semver VARCHAR(32), content_hash VARCHAR(64), metadata JSONB
) ON COMMIT DROP;
\\copy tmp_v FROM '{versions}' WITH (FORMAT csv, NULL '__PG_NULL__')
INSERT INTO matching_version (version_id, kind, semver, content_hash, metadata)
SELECT * FROM tmp_v ON CONFLICT (version_id) DO NOTHING;

CREATE TEMP TABLE tmp_r (
    run_id UUID, started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ, status VARCHAR(24),
    rule_version VARCHAR(80), model_version VARCHAR(80),
    skus_total INTEGER, skus_skipped INTEGER, skus_processed INTEGER,
    decisions_n1 INTEGER, decisions_n1b INTEGER, decisions_n2 INTEGER,
    decisions_provisional INTEGER, queued_review INTEGER, notes TEXT
) ON COMMIT DROP;
\\copy tmp_r FROM '{runs}' WITH (FORMAT csv, NULL '__PG_NULL__')
INSERT INTO matching_run (
    run_id, started_at, finished_at, status, rule_version, model_version,
    skus_total, skus_skipped, skus_processed, decisions_n1, decisions_n1b,
    decisions_n2, decisions_provisional, queued_review, notes
) SELECT * FROM tmp_r;

CREATE TEMP TABLE tmp_q (
    retailer VARCHAR(32), sku_id VARCHAR(64), candidate_trade_item_id UUID,
    reason VARCHAR(48), priority NUMERIC(8,4), evidence JSONB,
    status VARCHAR(24), run_id UUID, created_at TIMESTAMPTZ
) ON COMMIT DROP;
\\copy tmp_q FROM '{queue}' WITH (FORMAT csv, NULL '__PG_NULL__')
INSERT INTO match_review_queue (
    retailer, sku_id, candidate_trade_item_id, reason, priority, evidence, status, run_id, created_at
) SELECT * FROM tmp_q ON CONFLICT DO NOTHING;
COMMIT;
"""
        execute_transaction_with_csv(sql, payloads, database=database, env=env)

    pending_after = pending_before + (len(cands) if not dry_run else 0)
    top_scores = [c["fs_score"] for c in cands[:5]]
    return {
        "dry_run": dry_run,
        "scorer": scorer,
        "model_version": active_version,
        "rule_version": rules.version,
        "retailer_filter": retailer or "all",
        "departamento_filter": departamento or "all",
        "candidates_generated": len(cands),
        "pending_before": pending_before,
        "pending_after": pending_after,
        "max_pending": max_pending,
        "skipped_at_cap": False,
        "top5_scores": top_scores,
        "reasons": dict(Counter(c["reason"] for c in cands)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Genera candidatos probabilísticos FS v1 en match_review_queue (N3 apagado).")
    parser.add_argument("--repo", default=".", help="Raíz del repositorio")
    parser.add_argument("--retailer", default="all", help="Tienda origen a priorizar ('all' para todas)")
    parser.add_argument("--departamento", default=None, help="Filtro opcional de departamento/categoría")
    parser.add_argument("--limite", type=int, default=500, help="Tope de candidatos a encolar")
    parser.add_argument("--max-pending", type=int, default=500, help="Tope total de pendientes probabilísticos en cola (0 = sin tope)")
    parser.add_argument("--min-score", type=float, default=None, help="Umbral mínimo FS (default: umbral del modelo)")
    parser.add_argument("--dry-run", action="store_true", help="Mostrar conteos sin escribir a Postgres")
    parser.add_argument("--scorer", choices=("fs", "catboost", "xgboost"), default="fs", help="Motor de scoring (default: fs)")
    parser.add_argument("--model-path", default=None, help="Ruta opcional al bundle ML (default: models/{scorer}_v2)")
    parser.add_argument("--explore-frac", type=float, default=0.0, help="Fracción de exploración estratificada en [0.0, 1.0]")
    parser.add_argument("--explore-seed", type=int, default=42, help="Semilla determinista para muestreo de exploración")
    args = parser.parse_args(argv)

    ret = None if args.retailer.lower() == "all" else args.retailer.lower()
    res = enqueue_probabilistic_candidates(
        Path(args.repo),
        retailer=ret,
        departamento=args.departamento,
        limit=args.limite,
        max_pending=(args.max_pending if args.max_pending > 0 else None),
        min_score=args.min_score,
        dry_run=args.dry_run,
        scorer=args.scorer,
        model_path=Path(args.model_path) if args.model_path else None,
        explore_frac=args.explore_frac,
        explore_seed=args.explore_seed,
    )
    prefix = "[DRY-RUN] " if res["dry_run"] else ""
    cap_msg = " [EN TOPE, OMITIDO]" if res.get("skipped_at_cap") else ""
    print(
        f"{prefix}Candidatos FS ({res['model_version']}): encolados={res['candidates_generated']} "
        f"pendientes={res['pending_before']}->{res['pending_after']} (max={res['max_pending']}{cap_msg}, "
        f"retailer={res['retailer_filter']}, depto={res['departamento_filter']}, motivos={res['reasons']})"
    )
    if res["top5_scores"]:
        print(f"  Top-5 puntajes FS: {res['top5_scores']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
