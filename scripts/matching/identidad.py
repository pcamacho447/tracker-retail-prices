"""Motor determinístico e incremental de identidades (N1, N1b, N2, provisional, SCD2 y Postgres)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from scripts.matching import RULES_SEMVER, RulesBundle, load_rules
from scripts.matching.comparador import compare_extracted_v1
from scripts.matching.db import (
    PostgresError,
    apply_migrations,
    backup_db,
    check_connection,
    execute_transaction_with_csv,
    has_columns,
    query_csv,
    run_sql,
)
from scripts.matching.extractor import CompiledRules, extract_record_v1, norm_text
from scripts.matching.fichas import build_fichas, compute_fingerprint

LIMA_TZ = timezone(timedelta(hours=-5))
NAMESPACE_RETAIL = uuid.UUID("a3419c7e-5b20-4f7c-9e42-1b8a42e09d11")
DEFAULT_MARKET_ID = "PE-LIM"


def det_uuid(seed: str) -> str:
    """UUID5 determinístico para garantizar D2 (misma entrada -> mismos IDs)."""
    return str(uuid.uuid5(NAMESPACE_RETAIL, seed))


def build_exact_key(ext: dict[str, Any]) -> str | None:
    """Llave exacta determinística para N2 (peso/volumen o conteo 'u' con atributos críticos 'ok')."""
    if ext.get("combo") or ext.get("al_peso"):
        return None
    if ext.get("marca_estado") != "ok" or ext.get("unidades_estado") != "ok":
        return None
    marca = ext.get("marca_madre") or ext.get("marca_norm")
    unid = ext.get("unidades")
    ck = (ext.get("core_key") or "").strip()
    if not marca or unid is None or not ck:
        return None
    if ext.get("contenido_estado") == "ok":
        tot = ext.get("contenido_total")
        ub = ext.get("contenido_unidad_base")
        if tot is None or not ub:
            return None
        return f"{marca}|{round(float(tot), 2):.2f}|{ub}|{int(unid)}|{ck}"
    if (
        ext.get("contenido_estado") == "desconocido"
        and ext.get("medida_base") == "u"
        and int(unid) >= 1
        and len(ext.get("core_tokens") or []) >= 2
    ):
        return f"{marca}|COUNT|u|{int(unid)}|{ck}"
    return None


def critical_signature(rec: dict[str, Any], ext: dict[str, Any]) -> str:
    """Hash de atributos críticos + GTIN para distinguir cambios inocuos de cambios críticos (§ 7.5)."""
    payload = [
        ext.get("marca_norm"),
        bool(ext.get("combo", False)),
        bool(ext.get("al_peso", False)),
        ext.get("unidades"),
        ext.get("unidades_estado"),
        round(float(ext["contenido_total"]), 3) if ext.get("contenido_total") is not None else None,
        ext.get("contenido_unidad_base"),
        ext.get("contenido_estado"),
        ext.get("envase"),
        ext.get("core_key"),
        rec.get("gtin"),
        bool(rec.get("gtin_interno", False)),
    ]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def _recover_spaced_brand(name_norm: str, marca_compact: str | None) -> str:
    """Reconstruye los tokens con espacio de una marca multipalabra desde name_norm (ej. 'donvittorio' -> 'don vittorio')."""
    if not marca_compact:
        return ""
    toks = name_norm.split()
    n = len(toks)
    for i in range(n):
        acc = ""
        for j in range(i, min(i + 4, n)):
            acc += toks[j]
            if acc == marca_compact:
                return " ".join(toks[i : j + 1])
            if len(acc) >= len(marca_compact):
                break
    return marca_compact


def _trade_item_to_ext(ti: dict[str, Any]) -> dict[str, Any]:
    """Reconstruye un diccionario compatible con compare_extracted_v1 desde un Trade Item existente."""
    nn = norm_text(ti.get("commercial_description") or "")
    nn_toks = nn.split()
    core_key = ti.get("core_key") or ""
    core_tokens = [t for t in core_key.split() if t]
    marca = ti.get("brand")
    brand_spaced = _recover_spaced_brand(nn, marca)
    cont_tot = float(ti["contenido_total"]) if ti.get("contenido_total") not in (None, "") else None
    cont_ub = ti.get("contenido_unidad_base") or None
    pack_u = int(ti["pack_units"]) if ti.get("pack_units") not in (None, "") else None
    env = ti.get("presentation") or None

    # Inferir si el contenido de origen fue 'total' o 'unidad' en multipacks
    contenido_es = "unidad"
    net_q_raw = ti.get("net_quantity")
    net_u = (ti.get("net_quantity_unit") or "").lower()
    if pack_u is not None and pack_u > 1 and cont_tot is not None and net_q_raw not in (None, ""):
        try:
            nq = float(str(net_q_raw))
            fac = 1000.0 if net_u in ("kg", "k", "kilo", "kilos", "l", "lt", "lts", "litro", "litros") else 1.0
            if nq > 0 and abs(nq * fac - cont_tot) <= 0.02 * max(cont_tot, 1.0):
                contenido_es = "total"
        except (TypeError, ValueError):
            pass

    return {
        "name_norm": nn,
        "brand_norm": brand_spaced,
        "marca_norm": marca,
        "marca_madre": ti.get("marca_madre") or marca,
        "marca_estado": "ok" if marca else "desconocido",
        "combo": bool(ti.get("combo", False)),
        "al_peso": bool(ti.get("al_peso", False)),
        "unidades": pack_u,
        "unidades_estado": "ok" if pack_u is not None else "desconocido",
        "contenido_total": cont_tot,
        "contenido_unidad_base": cont_ub,
        "contenido_es": contenido_es,
        "contenido_estado": "ok" if (cont_tot is not None and cont_ub is not None) else "desconocido",
        "envase": env,
        "envase_estado": "ok" if env else "desconocido",
        "core_tokens": core_tokens,
        "core_key": core_key,
        "head": nn_toks[0] if nn_toks else None,
    }


def _has_critical_conflict(g: dict[str, Any], require_exact_residuo: bool = False) -> bool:
    hard = (
        g.get("g_marca"),
        g.get("g_contenido"),
        g.get("g_pack"),
        g.get("g_envase"),
        g.get("g_combo"),
        g.get("g_al_peso"),
    )
    if "c" in hard:
        return True
    if g.get("g_residuo") == "c":
        return True
    if bool(g.get("solo_a")) and bool(g.get("solo_b")):
        return True
    if require_exact_residuo and g.get("g_residuo") != "e":
        return True
    return False


def classify_provisional_reason(
    rec: dict[str, Any],
    ext: dict[str, Any],
    *,
    conflict_reason: str | None = None,
) -> str:
    """Clasifica determinísticamente la causa raíz de un SKU en estado PROVISIONAL."""
    if bool(rec.get("mkt", False)):
        return "marketplace_isolated"
    if conflict_reason == "codigo_con_conflicto":
        return "n1_conflict"
    if conflict_reason == "colision_gtin_distinto":
        return "gtin_collision"
    if conflict_reason == "multiples_trade_items":
        return "n2_ambiguous"
    if bool(ext.get("es_marca_propia", False)):
        return "private_label_exclusive"
    if bool(ext.get("combo", False)) or bool(ext.get("al_peso", False)):
        return "combo_or_al_peso"
    if ext.get("marca_estado") != "ok":
        return "missing_brand"
    if ext.get("contenido_estado") == "ambiguo":
        return "ambiguous_content"
    if ext.get("contenido_estado") != "ok":
        return "missing_content"
    return "no_cross_store_match"


@dataclass
class IdentityPlan:
    run_id: str
    rule_version: str
    rules_semver: str
    rules_hash: str
    now_iso: str
    skus_total: int = 0
    skus_skipped: int = 0
    skus_processed: int = 0
    decisions_n1: int = 0
    decisions_n1b: int = 0
    decisions_n2: int = 0
    decisions_provisional: int = 0
    decisions_keep_human: int = 0
    decisions_fingerprint_refresh: int = 0
    queued_review: int = 0
    new_trade_items: list[dict[str, Any]] = field(default_factory=list)
    updated_trade_items: list[dict[str, Any]] = field(default_factory=list)
    refreshed_trade_items: list[dict[str, Any]] = field(default_factory=list)
    new_gtins: list[dict[str, Any]] = field(default_factory=list)
    close_bridge_ids: list[int] = field(default_factory=list)
    refresh_bridges: list[dict[str, Any]] = field(default_factory=list)
    promote_bridges: list[dict[str, Any]] = field(default_factory=list)
    new_bridges: list[dict[str, Any]] = field(default_factory=list)
    new_decisions: list[dict[str, Any]] = field(default_factory=list)
    new_review_items: list[dict[str, Any]] = field(default_factory=list)


def plan_identity_updates(
    sku_records: list[dict[str, Any]],
    *,
    active_bridges: dict[tuple[str, str], dict[str, Any]],
    existing_trade_items: dict[str, dict[str, Any]],
    existing_gtins: dict[tuple[str, bool, str], str],
    rules: RulesBundle | None = None,
    run_id: str | None = None,
    now_iso: str | None = None,
) -> IdentityPlan:
    """Planificador determinístico puro (en memoria) para N1, N1b, N2, provisional y SCD2."""
    bundle = rules if rules is not None else load_rules()
    compiled = CompiledRules(bundle)
    ts_iso = now_iso or datetime.now(LIMA_TZ).isoformat()
    rid = run_id or det_uuid(f"run:{bundle.version}:{ts_iso}:{len(sku_records)}")

    plan = IdentityPlan(
        run_id=rid,
        rule_version=bundle.version,
        rules_semver=RULES_SEMVER,
        rules_hash=bundle.rules_hash,
        now_iso=ts_iso,
        skus_total=len(sku_records),
    )

    # Copias mutables del estado de memoria durante el lote
    ti_map: dict[str, dict[str, Any]] = {k: dict(v) for k, v in existing_trade_items.items()}
    gtin_map: dict[tuple[str, bool, str], str] = dict(existing_gtins)
    br_map: dict[tuple[str, str], dict[str, Any]] = {k: dict(v) for k, v in active_bridges.items()}

    # Índices auxiliares: exact_key -> lista de trade_item_id; trade_item_id -> set de gtins globales; trade_item_id -> set de (retailer, sku_id) activos
    exact_index: dict[str, list[str]] = {}
    ti_global_gtins: dict[str, set[str]] = {}
    ti_active_skus: dict[str, set[tuple[str, str]]] = {}

    for ti_id, ti in ti_map.items():
        ek = ti.get("exact_key")
        if ek:
            exact_index.setdefault(ek, []).append(ti_id)
    for (g_code, g_int, g_scope), ti_id in gtin_map.items():
        if not g_int and g_scope == "global":
            ti_global_gtins.setdefault(ti_id, set()).add(g_code)
    for (ret, sid), br in br_map.items():
        ti_active_skus.setdefault(br["trade_item_id"], set()).add((ret, sid))

    human_tis: set[str] = {
        br["trade_item_id"] for br in br_map.values() if br.get("match_method") == "H"
    }
    stale_ti_ids: set[str] = {
        ti_id
        for ti_id, ti in ti_map.items()
        if ti.get("rule_version") != bundle.version and ti_id not in human_tis
    }

    # Orden estable (D2): primero propios con GTIN global, luego interno Metro/Wong, luego propios sin GTIN, luego marketplace
    def _sort_key(rec: dict[str, Any]) -> tuple[int, str, str]:
        g = rec.get("gtin")
        gi = bool(rec.get("gtin_interno", False))
        ret = str(rec["retailer"])
        mkt = bool(rec.get("mkt", False))
        if mkt:
            grp = 3
        elif g and not gi:
            grp = 0
        elif g and gi and ret in ("metro", "wong"):
            grp = 1
        else:
            grp = 2
        return (grp, ret, str(rec["sku_id"]))

    ordered = sorted(sku_records, key=_sort_key)

    def _register_ti(ti_dict: dict[str, Any]) -> None:
        ti_id = ti_dict["trade_item_id"]
        ti_map[ti_id] = ti_dict
        stale_ti_ids.discard(ti_id)
        plan.new_trade_items.append(ti_dict)
        if ti_dict.get("exact_key"):
            lst = exact_index.setdefault(ti_dict["exact_key"], [])
            if ti_id not in lst:
                lst.append(ti_id)

    def _refresh_ti(ti_dict: dict[str, Any]) -> None:
        ti_id = ti_dict["trade_item_id"]
        old_ti = ti_map.get(ti_id)
        old_ek = old_ti.get("exact_key") if old_ti else None
        new_ek = ti_dict.get("exact_key")
        if old_ek and old_ek != new_ek and old_ek in exact_index:
            exact_index[old_ek] = [x for x in exact_index[old_ek] if x != ti_id]
        ti_map[ti_id] = ti_dict
        stale_ti_ids.discard(ti_id)
        plan.refreshed_trade_items.append(ti_dict)
        if new_ek:
            lst = exact_index.setdefault(new_ek, [])
            if ti_id not in lst:
                lst.append(ti_id)

    def _ensure_provisional_ti(
        prov_id: str,
        rec: dict[str, Any],
        ext: dict[str, Any],
        exact_key: str | None,
        *,
        is_marketplace_only: bool = False,
    ) -> None:
        ti_dict = _make_ti_dict(
            prov_id, rec, ext, "provisional", exact_key, is_marketplace_only=is_marketplace_only
        )
        if prov_id not in ti_map:
            _register_ti(ti_dict)
        elif prov_id in stale_ti_ids or len(ti_active_skus.get(prov_id, set())) == 0:
            _refresh_ti(ti_dict)

    def _make_ti_dict(
        ti_id: str,
        rec: dict[str, Any],
        ext: dict[str, Any],
        estado: str,
        exact_key: str | None,
        *,
        is_marketplace_only: bool = False,
    ) -> dict[str, Any]:
        raw_nq = ext.get("contenido_valor")
        safe_nq = float(raw_nq) if (raw_nq is not None and 0 < float(raw_nq) < 10_000_000) else None
        raw_ct = ext.get("contenido_total")
        safe_ct = float(raw_ct) if (raw_ct is not None and 0 < float(raw_ct) < 1_000_000_000) else None
        raw_pu = ext.get("unidades")
        safe_pu = min(max(1, int(raw_pu)), 100_000) if raw_pu is not None else 1
        return {
            "trade_item_id": ti_id,
            "gtin": rec.get("gtin"),
            "brand": (ext.get("marca_norm") or "")[:128] or None,
            "marca_madre": (ext.get("marca_madre") or "")[:128] or None,
            "commercial_description": (rec.get("raw_name") or "")[:500],
            "net_quantity": safe_nq,
            "net_quantity_unit": (ext.get("contenido_unidad") or "")[:32] or None,
            "pack_units": safe_pu,
            "presentation": (ext.get("envase") or "")[:64] or None,
            "product_type": (rec.get("orig_tipo_producto") or "")[:128] or None,
            "variant": " ".join(ext.get("tokens_variante") or []) or None,
            "estado": estado,
            "rule_version": bundle.version,
            "exact_key": exact_key,
            "combo": bool(ext.get("combo", False)),
            "al_peso": bool(ext.get("al_peso", False)),
            "contenido_total": safe_ct,
            "contenido_unidad_base": (ext.get("contenido_unidad_base") or "")[:16] or None,
            "core_key": ext.get("core_key") or None,
            "is_marketplace_only": bool(is_marketplace_only),
            "es_marca_propia": bool(ext.get("es_marca_propia", False)),
        }

    def _make_decision(
        ret: str,
        sid: str,
        ti_id: str | None,
        level: str,
        outcome: str,
        score: float | None,
        evidence: dict[str, Any],
    ) -> str:
        did = det_uuid(f"dec:{rid}:{ret}:{sid}:{level}:{outcome}:{ti_id}")
        plan.new_decisions.append({
            "decision_id": did,
            "run_id": rid,
            "retailer": ret,
            "sku_id": sid,
            "trade_item_id": ti_id,
            "level": level,
            "outcome": outcome,
            "score": score,
            "evidence": evidence,
            "rule_version": bundle.version,
            "model_version": None,
            "decided_at": ts_iso,
        })
        return did

    def _enqueue(ret: str, sid: str, cand_ti: str | None, reason: str, priority: float, evidence: dict[str, Any]) -> None:
        plan.queued_review += 1
        plan.new_review_items.append({
            "retailer": ret,
            "sku_id": sid,
            "candidate_trade_item_id": cand_ti,
            "reason": reason,
            "priority": priority,
            "evidence": evidence,
            "run_id": rid,
            "created_at": ts_iso,
        })

    for rec in ordered:
        ret = str(rec["retailer"])
        sid = str(rec["sku_id"])
        mkt = bool(rec.get("mkt", False))
        gtin = rec.get("gtin") or None
        gtin_int = bool(rec.get("gtin_interno", False))
        huella = rec.get("huella") or compute_fingerprint(
            rec.get("raw_name"),
            rec.get("brand"),
            rec.get("category_path"),
            gtin,
            gtin_int,
            rec.get("orig_tipo_producto"),
            rec.get("orig_contenido_neto"),
            rec.get("orig_presentacion"),
            rec.get("orig_unidades_pack"),
        )

        prev_br = br_map.get((ret, sid))
        channel = "marketplace" if mkt else "own"

        # Paso 0: huella igual + (misma versión o vínculo humano H) -> 0 trabajo, 0 escrituras (§ 7.5 / C2 / D3 / A5)
        if (
            prev_br is not None
            and prev_br.get("sku_fingerprint") == huella
            and (prev_br.get("channel") or "own") == channel
            and not (prev_br.get("match_method") == "PROVISIONAL" and prev_br.get("provisional_reason") is None)
            and (
                prev_br.get("rule_version") == bundle.version
                or prev_br.get("match_method") == "H"
            )
        ):
            plan.skus_skipped += 1
            continue

        # Extraer atributos v1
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
        crit_sig = critical_signature(rec, ext)
        ek = build_exact_key(ext) if not mkt else None

        prev_crit_sig = prev_br.get("critical_sig") if prev_br is not None else None
        # Verificar si el SKU ya existía y si sus atributos críticos realmente cambiaron (§ 7.5)
        if prev_br is not None:
            # Si conocemos la firma crítica previa (guardada en evidence) y no cambió -> solo refrescar huella sin cerrar vínculo
            if (
                prev_crit_sig
                and prev_crit_sig == crit_sig
                and (prev_br.get("channel") or "own") == channel
                and (
                    prev_br.get("rule_version") == bundle.version
                    or prev_br.get("match_method") == "H"
                )
            ):
                plan.skus_processed += 1
                plan.decisions_fingerprint_refresh += 1
                did = _make_decision(
                    ret,
                    sid,
                    prev_br["trade_item_id"],
                    prev_br["match_method"],
                    "fingerprint_refresh",
                    float(prev_br.get("confidence_score") or 1.0),
                    {"sku_fingerprint": huella, "critical_sig": crit_sig, "reason": "non_critical_text_change"},
                )
                plan.refresh_bridges.append({
                    "bridge_id": int(prev_br["bridge_id"]),
                    "sku_fingerprint": huella,
                    "rule_version": bundle.version,
                    "decision_id": did,
                    "channel": "marketplace" if mkt else "own",
                    "provisional_reason": prev_br.get("provisional_reason"),
                })
                continue

            # Regla A5: decisión humana ('H') JAMÁS se reasigna automáticamente
            if prev_br.get("match_method") == "H":
                plan.skus_processed += 1
                plan.decisions_keep_human += 1
                ev = {
                    "sku_fingerprint": huella,
                    "critical_sig": crit_sig,
                    "prev_trade_item_id": prev_br["trade_item_id"],
                    "raw_name": (rec.get("raw_name") or "")[:200],
                }
                _make_decision(ret, sid, prev_br["trade_item_id"], "H", "keep_human", 1.0, ev)
                _enqueue(ret, sid, prev_br["trade_item_id"], "cambio_sku_humano", 0.95, ev)
                continue

            # Remover temporalmente de ti_active_skus mientras se re-evalúa; solo se cerrará SCD2 si cambia la asignación o critical_sig
            if prev_br["trade_item_id"] in ti_active_skus:
                ti_active_skus[prev_br["trade_item_id"]].discard((ret, sid))

        plan.skus_processed += 1

        chosen_ti_id: str | None = None
        level = "PROVISIONAL"
        outcome = "provisional"
        score = 0.0
        conflict_reason: str | None = None
        evidence: dict[str, Any] = {
            "sku_fingerprint": huella,
            "critical_sig": crit_sig,
            "gtin": gtin,
            "gtin_interno": gtin_int,
            "exact_key": ek,
        }

        side_a = {
            "retailer": ret,
            "sku_id": sid,
            "mkt": mkt,
            "gtin": gtin,
            "gtin_interno": gtin_int,
        }

        # 0. Aislamiento estricto de marketplace: nunca entra a N1/N2 ni contamina trade_item_gtin
        if mkt:
            prov_id = det_uuid(f"prov:{ret}:{sid}")
            _ensure_provisional_ti(prov_id, rec, ext, None, is_marketplace_only=True)
            chosen_ti_id = prov_id
            level = "PROVISIONAL"
            outcome = "provisional"
            score = 0.0
        else:
            # 1. N1 (GTIN global) o N1b (GTIN interno solo Metro/Wong)
            code_scope: tuple[str, bool, str, str] | None = None
            if gtin and not gtin_int:
                code_scope = (gtin, False, "global", "N1")
            elif gtin and gtin_int and ret in ("metro", "wong"):
                code_scope = (gtin, True, "cencosud", "N1b")

            if code_scope is not None:
                g_val, g_is_int, scope, lvl_name = code_scope
                g_key = (g_val, g_is_int, scope)
                existing_ti_id = gtin_map.get(g_key)
                if existing_ti_id is not None:
                    # Si el Trade Item quedó sin otros SKUs activos o con versión de reglas obsoleta, refrescar en lugar de chocar contra sí mismo
                    if existing_ti_id in stale_ti_ids or len(ti_active_skus.get(existing_ti_id, set())) == 0:
                        _refresh_ti(_make_ti_dict(existing_ti_id, rec, ext, "confirmado", ek))
                        chosen_ti_id = existing_ti_id
                        level = lvl_name
                        outcome = "match"
                        score = 1.0
                    else:
                        cand_ti = ti_map[existing_ti_id]
                        cand_ext = _trade_item_to_ext(cand_ti)
                        side_b = {
                            "retailer": "_canonical_",
                            "sku_id": existing_ti_id,
                            "mkt": False,
                            "gtin": g_val,
                            "gtin_interno": g_is_int,
                        }
                        g_cmp = compare_extracted_v1(side_a, ext, side_b, cand_ext, compiled)
                        evidence["guards"] = {
                            k: g_cmp[k]
                            for k in ("g_marca", "g_contenido", "g_pack", "g_envase", "g_combo", "g_al_peso", "g_residuo")
                        }
                        if _has_critical_conflict(g_cmp, require_exact_residuo=False):
                            # A3: código y atributos se contradicen -> provisional + cola de revisión
                            prov_id = det_uuid(f"prov:{ret}:{sid}")
                            _ensure_provisional_ti(prov_id, rec, ext, None)
                            chosen_ti_id = prov_id
                            level = "PROVISIONAL"
                            outcome = "abstencion"
                            score = 0.0
                            conflict_reason = "codigo_con_conflicto"
                            evidence["conflict_candidate_ti"] = existing_ti_id
                            _enqueue(ret, sid, existing_ti_id, "codigo_con_conflicto", 0.90, evidence)
                        else:
                            chosen_ti_id = existing_ti_id
                            level = lvl_name
                            outcome = "match"
                            score = 1.0
                            # Promover a confirmado si era provisional
                            if cand_ti.get("estado") != "confirmado":
                                cand_ti["estado"] = "confirmado"
                                plan.updated_trade_items.append({"trade_item_id": existing_ti_id, "estado": "confirmado"})
                else:
                    # Detectar colisión multi-GTIN global o TI N2 existente sin GTIN global al cual adjuntar este GTIN
                    collision_cid: str | None = None
                    unlinked_n2_cands: list[str] = []
                    if not g_is_int and scope == "global" and ek is not None:
                        for cid in exact_index.get(ek, []):
                            if ti_map[cid].get("is_marketplace_only"):
                                continue
                            cand_gtins = ti_global_gtins.get(cid, set())
                            if g_val in cand_gtins:
                                continue
                            cand_ext = _trade_item_to_ext(ti_map[cid])
                            side_b = {"retailer": "_canonical_", "sku_id": cid, "mkt": False, "gtin": None, "gtin_interno": False}
                            g_cmp = compare_extracted_v1(side_a, ext, side_b, cand_ext, compiled)
                            if not _has_critical_conflict(g_cmp, require_exact_residuo=True):
                                if cand_gtins:
                                    if collision_cid is None:
                                        collision_cid = cid
                                else:
                                    unlinked_n2_cands.append(cid)

                    if collision_cid is None and len(unlinked_n2_cands) == 1:
                        target_ti_id = unlinked_n2_cands[0]
                        if ti_map[target_ti_id].get("estado") != "confirmado":
                            ti_map[target_ti_id]["estado"] = "confirmado"
                            plan.updated_trade_items.append({"trade_item_id": target_ti_id, "estado": "confirmado"})
                    else:
                        # Primer SKU con este código: crear Trade Item confirmado y registrar en trade_item_gtin
                        target_ti_id = det_uuid(f"gtin:{scope}:{g_val}")
                        if target_ti_id not in ti_map:
                            _register_ti(_make_ti_dict(target_ti_id, rec, ext, "confirmado", ek))
                        elif target_ti_id in stale_ti_ids or len(ti_active_skus.get(target_ti_id, set())) == 0:
                            _refresh_ti(_make_ti_dict(target_ti_id, rec, ext, "confirmado", ek))
                    gtin_map[g_key] = target_ti_id
                    if not g_is_int and scope == "global":
                        ti_global_gtins.setdefault(target_ti_id, set()).add(g_val)
                    plan.new_gtins.append({
                        "gtin": g_val,
                        "gtin_interno": g_is_int,
                        "retailer_scope": scope,
                        "trade_item_id": target_ti_id,
                        "first_seen_at": ts_iso,
                    })
                    chosen_ti_id = target_ti_id
                    level = lvl_name
                    outcome = "match"
                    score = 1.0
                    if collision_cid is not None:
                        _enqueue(ret, sid, collision_cid, "colision_gtin_distinto", 0.85, evidence)

            # 2. N2 (llave exacta determinística, sin código común, solo productos propios)
            elif ek is not None:
                cands = exact_index.get(ek, [])
                compatible_cands: list[str] = []
                gtin_collision_cand: str | None = None
                for cid in cands:
                    cand_ti = ti_map[cid]
                    if cand_ti.get("is_marketplace_only"):
                        continue
                    # § 7.4: unir dos Trade Items con códigos globales distintos siempre va a revisión
                    cand_gtins = ti_global_gtins.get(cid, set())
                    if gtin and not gtin_int and cand_gtins and gtin not in cand_gtins:
                        gtin_collision_cand = cid
                        continue
                    cand_ext = _trade_item_to_ext(cand_ti)
                    side_b = {"retailer": "_canonical_", "sku_id": cid, "mkt": False, "gtin": None, "gtin_interno": False}
                    g_cmp = compare_extracted_v1(side_a, ext, side_b, cand_ext, compiled)
                    if not _has_critical_conflict(g_cmp, require_exact_residuo=True):
                        compatible_cands.append(cid)

                if gtin_collision_cand is not None:
                    prov_id = det_uuid(f"prov:{ret}:{sid}")
                    _ensure_provisional_ti(prov_id, rec, ext, None)
                    chosen_ti_id = prov_id
                    level = "PROVISIONAL"
                    outcome = "abstencion"
                    conflict_reason = "colision_gtin_distinto"
                    _enqueue(ret, sid, gtin_collision_cand, "colision_gtin_distinto", 0.85, evidence)
                elif len(compatible_cands) == 1:
                    chosen_ti_id = compatible_cands[0]
                    level = "N2"
                    outcome = "match"
                    score = 0.99
                    if ti_map[chosen_ti_id].get("estado") != "confirmado":
                        ti_map[chosen_ti_id]["estado"] = "confirmado"
                        plan.updated_trade_items.append({"trade_item_id": chosen_ti_id, "estado": "confirmado"})
                    # Promover SKU semilla PROVISIONAL -> N2 si estaba vinculado a este TI
                    for nb in plan.new_bridges:
                        if nb["trade_item_id"] == chosen_ti_id and nb["match_method"] == "PROVISIONAL":
                            nb["match_method"] = "N2"
                            nb["match_status"] = "confirmed"
                            nb["confidence_score"] = 0.99
                            nb["provisional_reason"] = None
                            for nd in plan.new_decisions:
                                if nd["decision_id"] == nb["decision_id"]:
                                    nd["level"] = "N2"
                                    nd["match_method"] = "N2"
                                    nd["confidence_score"] = 0.99
                                    if isinstance(nd.get("evidence"), dict):
                                        nd["evidence"]["provisional_reason"] = None
                            plan.decisions_provisional = max(0, plan.decisions_provisional - 1)
                            plan.decisions_n2 += 1
                    closed_set = set(plan.close_bridge_ids)
                    for (s_ret, s_sid), s_br in br_map.items():
                        if (
                            s_br["trade_item_id"] == chosen_ti_id
                            and s_br["match_method"] == "PROVISIONAL"
                            and int(s_br["bridge_id"]) not in closed_set
                            and (s_ret, s_sid) != (ret, sid)
                        ):
                            ev_prom: dict[str, Any] = {
                                "promoted_from": "PROVISIONAL",
                                "paired_with": f"{ret}:{sid}",
                                "provisional_reason": None,
                            }
                            if s_br.get("sku_fingerprint"):
                                ev_prom["sku_fingerprint"] = s_br["sku_fingerprint"]
                            if s_br.get("critical_sig"):
                                ev_prom["critical_sig"] = s_br["critical_sig"]
                            p_did = _make_decision(
                                s_ret,
                                s_sid,
                                chosen_ti_id,
                                "N2",
                                "match",
                                0.99,
                                ev_prom,
                            )
                            plan.promote_bridges.append({
                                "bridge_id": int(s_br["bridge_id"]),
                                "decision_id": p_did,
                            })
                            s_br["match_method"] = "N2"
                            s_br["match_status"] = "confirmed"
                            s_br["confidence_score"] = 0.99
                            s_br["provisional_reason"] = None
                elif len(compatible_cands) > 1:
                    # § 7.1.2: si coincide con más de un Trade Item, va a revisión
                    prov_id = det_uuid(f"prov:{ret}:{sid}")
                    _ensure_provisional_ti(prov_id, rec, ext, None)
                    chosen_ti_id = prov_id
                    level = "PROVISIONAL"
                    outcome = "abstencion"
                    conflict_reason = "multiples_trade_items"
                    evidence["candidate_trade_items"] = compatible_cands[:5]
                    _enqueue(ret, sid, compatible_cands[0], "multiples_trade_items", 0.80, evidence)
                else:
                    # Primer producto propio sin código con esta exact_key: nace provisional indexado por exact_key
                    prov_id = det_uuid(f"n2:{ek}:{ret}:{sid}")
                    _ensure_provisional_ti(prov_id, rec, ext, ek)
                    chosen_ti_id = prov_id
                    level = "PROVISIONAL"
                    outcome = "provisional"
                    score = 0.0

            # 3. Resto: Trade Item provisional propio
            else:
                prov_id = det_uuid(f"prov:{ret}:{sid}")
                _ensure_provisional_ti(prov_id, rec, ext, None)
                chosen_ti_id = prov_id
                level = "PROVISIONAL"
                outcome = "provisional"
                score = 0.0

        assert chosen_ti_id is not None

        # Detectar duplicado dentro de la misma tienda (§ 7.1.4)
        peers = ti_active_skus.setdefault(chosen_ti_id, set())
        is_store_dup = any(p_ret == ret and p_sid != sid for p_ret, p_sid in peers)
        peers.add((ret, sid))

        channel = "marketplace" if mkt else "own"
        prov_reason = (
            classify_provisional_reason(rec, ext, conflict_reason=conflict_reason)
            if level == "PROVISIONAL"
            else None
        )
        if prov_reason is not None:
            evidence["provisional_reason"] = prov_reason

        # Anti-tormenta SCD2: si los atributos críticos no cambiaron (ej. bump de rule_version) y la asignación es idéntica, refrescar sin cerrar
        if (
            prev_br is not None
            and prev_crit_sig
            and prev_crit_sig == crit_sig
            and prev_br["trade_item_id"] == chosen_ti_id
            and prev_br["match_method"] == level
            and prev_br["match_status"] == ("confirmed" if level in ("N1", "N1b", "N2") else "provisional")
            and bool(prev_br.get("is_store_duplicate", False)) == is_store_dup
            and (prev_br.get("channel") or "own") == channel
            and prev_br.get("provisional_reason") == prov_reason
        ):
            plan.decisions_fingerprint_refresh += 1
            did = _make_decision(
                ret,
                sid,
                chosen_ti_id,
                level,
                "fingerprint_refresh",
                score,
                {"sku_fingerprint": huella, "critical_sig": crit_sig, "reason": "rule_version_bump_same_assignment"},
            )
            plan.refresh_bridges.append({
                "bridge_id": int(prev_br["bridge_id"]),
                "sku_fingerprint": huella,
                "rule_version": bundle.version,
                "decision_id": did,
                "channel": channel,
                "provisional_reason": prov_reason,
            })
            continue

        if prev_br is not None:
            plan.close_bridge_ids.append(int(prev_br["bridge_id"]))

        if level == "N1":
            plan.decisions_n1 += 1
        elif level == "N1b":
            plan.decisions_n1b += 1
        elif level == "N2":
            plan.decisions_n2 += 1
        else:
            plan.decisions_provisional += 1

        did = _make_decision(ret, sid, chosen_ti_id, level, outcome, score, evidence)
        match_status = "confirmed" if level in ("N1", "N1b", "N2") else "provisional"
        plan.new_bridges.append({
            "retailer": ret,
            "market_id": DEFAULT_MARKET_ID,
            "sku_id": sid,
            "trade_item_id": chosen_ti_id,
            "match_method": level,
            "confidence_score": score,
            "match_status": match_status,
            "model_version": None,
            "rule_version": bundle.version,
            "valid_from": ts_iso,
            "decision_id": did,
            "sku_fingerprint": huella,
            "is_store_duplicate": is_store_dup,
            "channel": channel,
            "provisional_reason": prov_reason,
        })

    return plan


def load_pg_state(*, database: str | None = None, env: dict[str, str] | None = None) -> tuple[dict, dict, dict]:
    """Lee el estado vigente de PostgreSQL vía COPY TO STDOUT (rápido, sin psycopg)."""
    has_br_004 = has_columns(
        "bridge_sku_trade_item",
        ["channel", "provisional_reason"],
        database=database,
        env=env,
    )
    br_extra = (
        "b.channel, b.provisional_reason"
        if has_br_004
        else "'own'::text AS channel, NULL::text AS provisional_reason"
    )
    br_rows = query_csv(
        f"""
        SELECT b.bridge_id, b.retailer, b.sku_id, b.trade_item_id, b.match_method,
               b.confidence_score, b.match_status, b.rule_version, b.sku_fingerprint,
               b.is_store_duplicate, {br_extra},
               d.evidence->>'critical_sig' AS critical_sig
        FROM bridge_sku_trade_item b
        LEFT JOIN match_decision d ON d.decision_id = b.decision_id
        WHERE b.valid_to IS NULL
        """,
        database=database,
        env=env,
    )
    active_bridges: dict[tuple[str, str], dict[str, Any]] = {}
    for r in br_rows:
        parsed_br: dict[str, Any] = dict(r)
        parsed_br["is_store_duplicate"] = r.get("is_store_duplicate") in ("t", "true", True)
        active_bridges[(r["retailer"], r["sku_id"])] = parsed_br

    has_ti_004 = has_columns(
        "dim_trade_item",
        ["is_marketplace_only", "es_marca_propia"],
        database=database,
        env=env,
    )
    ti_extra = (
        "is_marketplace_only, es_marca_propia"
        if has_ti_004
        else "false AS is_marketplace_only, false AS es_marca_propia"
    )
    ti_rows = query_csv(
        f"""
        SELECT trade_item_id, gtin, brand, marca_madre, commercial_description,
               net_quantity, net_quantity_unit, pack_units, presentation,
               product_type, variant, estado, rule_version, exact_key,
               combo, al_peso, contenido_total, contenido_unidad_base, core_key,
               {ti_extra}
        FROM dim_trade_item
        """,
        database=database,
        env=env,
    )
    existing_tis: dict[str, dict[str, Any]] = {}
    for raw_ti in ti_rows:
        parsed: dict[str, Any] = dict(raw_ti)
        parsed["combo"] = raw_ti["combo"] == "t" or raw_ti["combo"] == "true"
        parsed["al_peso"] = raw_ti["al_peso"] == "t" or raw_ti["al_peso"] == "true"
        parsed["is_marketplace_only"] = raw_ti.get("is_marketplace_only") in ("t", "true", True)
        parsed["es_marca_propia"] = raw_ti.get("es_marca_propia") in ("t", "true", True)
        parsed["pack_units"] = int(raw_ti["pack_units"]) if raw_ti["pack_units"] is not None else 1
        parsed["contenido_total"] = float(raw_ti["contenido_total"]) if raw_ti["contenido_total"] is not None else None
        existing_tis[raw_ti["trade_item_id"]] = parsed

    gtin_rows = query_csv(
        "SELECT gtin, gtin_interno, retailer_scope, trade_item_id FROM trade_item_gtin",
        database=database,
        env=env,
    )
    existing_gtins: dict[tuple[str, bool, str], str] = {}
    for r in gtin_rows:
        is_int = r["gtin_interno"] in ("t", "true", True)
        existing_gtins[(r["gtin"], is_int, r["retailer_scope"])] = r["trade_item_id"]

    return active_bridges, existing_tis, existing_gtins


def apply_identity_plan(
    plan: IdentityPlan,
    *,
    database: str | None = None,
    env: dict[str, str] | None = None,
    fail_before_commit: bool = False,
) -> None:
    """Aplica todo el IdentityPlan en UNA ÚNICA transacción atómica vía tablas TEMP + \\copy."""
    # Si no hubo ningún cambio ni procesamiento y no se fuerza fallo, evitar escrituras (C2/D3: 0 filas escritas)
    if (
        plan.skus_processed == 0
        and not plan.new_trade_items
        and not plan.updated_trade_items
        and not plan.refreshed_trade_items
        and not plan.new_gtins
        and not plan.close_bridge_ids
        and not plan.refresh_bridges
        and not plan.promote_bridges
        and not plan.new_bridges
        and not plan.new_decisions
        and not plan.new_review_items
        and not fail_before_commit
    ):
        return

    csv_payloads: dict[str, list[list[Any]]] = {
        "versions": [[
            plan.rule_version,
            "rules",
            plan.rules_semver,
            plan.rules_hash,
            json.dumps({"engine": "v1"}, ensure_ascii=False),
        ]],
        "runs": [[
            plan.run_id,
            plan.now_iso,
            plan.now_iso,
            "ok",
            plan.rule_version,
            None,
            plan.skus_total,
            plan.skus_skipped,
            plan.skus_processed,
            plan.decisions_n1,
            plan.decisions_n1b,
            plan.decisions_n2,
            plan.decisions_provisional,
            plan.queued_review,
            "deterministic_e183",
        ]],
        "trade_items": [
            [
                t["trade_item_id"], t["gtin"], t["brand"], t["marca_madre"],
                t["commercial_description"], t["net_quantity"], t["net_quantity_unit"],
                t["pack_units"], t["presentation"], t["product_type"], t["variant"],
                t["estado"], t["rule_version"], t["exact_key"], t["combo"], t["al_peso"],
                t["contenido_total"], t["contenido_unidad_base"], t["core_key"],
                bool(t.get("is_marketplace_only", False)),
                bool(t.get("es_marca_propia", False)),
            ]
            for t in plan.new_trade_items
        ],
        "ti_updates": [[u["trade_item_id"], u["estado"]] for u in plan.updated_trade_items],
        "ti_refresh": [
            [
                t["trade_item_id"], t["gtin"], t["brand"], t["marca_madre"],
                t["commercial_description"], t["net_quantity"], t["net_quantity_unit"],
                t["pack_units"], t["presentation"], t["product_type"], t["variant"],
                t["estado"], t["rule_version"], t["exact_key"], t["combo"], t["al_peso"],
                t["contenido_total"], t["contenido_unidad_base"], t["core_key"],
                bool(t.get("is_marketplace_only", False)),
                bool(t.get("es_marca_propia", False)),
            ]
            for t in plan.refreshed_trade_items
        ],
        "gtins": [
            [g["gtin"], g["gtin_interno"], g["retailer_scope"], g["trade_item_id"], g["first_seen_at"]]
            for g in plan.new_gtins
        ],
        "decisions": [
            [
                d["decision_id"], d["run_id"], d["retailer"], d["sku_id"], d["trade_item_id"],
                d["level"], d["outcome"], d["score"],
                json.dumps(d["evidence"], ensure_ascii=False),
                d["rule_version"], d["model_version"], d["decided_at"],
            ]
            for d in plan.new_decisions
        ],
        "close_bridges": [[bid, plan.now_iso] for bid in plan.close_bridge_ids],
        "refresh_bridges": [
            [
                rb["bridge_id"], rb["sku_fingerprint"], rb["rule_version"], rb["decision_id"],
                rb.get("channel") or "own", rb.get("provisional_reason"),
            ]
            for rb in plan.refresh_bridges
        ],
        "promote_bridges": [
            [pb["bridge_id"], pb["decision_id"]]
            for pb in plan.promote_bridges
        ],
        "new_bridges": [
            [
                b["retailer"], b["market_id"], b["sku_id"], b["trade_item_id"],
                b["match_method"], b["confidence_score"], b["match_status"],
                b["model_version"], b["rule_version"], b["valid_from"],
                b["decision_id"], b["sku_fingerprint"], b["is_store_duplicate"],
                b.get("channel") or "own", b.get("provisional_reason"),
            ]
            for b in plan.new_bridges
        ],
        "review_queue": [
            [
                q["retailer"], q["sku_id"], q["candidate_trade_item_id"],
                q["reason"], q["priority"], json.dumps(q["evidence"], ensure_ascii=False),
                "pending", q["run_id"], q["created_at"],
            ]
            for q in plan.new_review_items
        ],
    }

    fail_stmt = "\nSELECT 1 / 0; -- fallo simulado antes de COMMIT para prueba de rollback\n" if fail_before_commit else ""

    sql_template = """
BEGIN;
SELECT pg_advisory_xact_lock(918273645);

CREATE TEMP TABLE tmp_versions (
    version_id VARCHAR(80), kind VARCHAR(16), semver VARCHAR(32), content_hash VARCHAR(64), metadata JSONB
) ON COMMIT DROP;
\\copy tmp_versions FROM '{versions}' WITH (FORMAT csv, NULL '__PG_NULL__')
INSERT INTO matching_version (version_id, kind, semver, content_hash, metadata)
SELECT version_id, kind, semver, content_hash, metadata FROM tmp_versions
ON CONFLICT (version_id) DO NOTHING;

CREATE TEMP TABLE tmp_runs (
    run_id UUID, started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ, status VARCHAR(24),
    rule_version VARCHAR(80), model_version VARCHAR(80),
    skus_total INTEGER, skus_skipped INTEGER, skus_processed INTEGER,
    decisions_n1 INTEGER, decisions_n1b INTEGER, decisions_n2 INTEGER,
    decisions_provisional INTEGER, queued_review INTEGER, notes TEXT
) ON COMMIT DROP;
\\copy tmp_runs FROM '{runs}' WITH (FORMAT csv, NULL '__PG_NULL__')
INSERT INTO matching_run (
    run_id, started_at, finished_at, status, rule_version, model_version,
    skus_total, skus_skipped, skus_processed, decisions_n1, decisions_n1b,
    decisions_n2, decisions_provisional, queued_review, notes
)
SELECT * FROM tmp_runs;

CREATE TEMP TABLE tmp_trade_items (
    trade_item_id UUID, gtin VARCHAR(14), brand VARCHAR(128), marca_madre VARCHAR(128),
    commercial_description TEXT, net_quantity NUMERIC(12,4), net_quantity_unit VARCHAR(32),
    pack_units INTEGER, presentation VARCHAR(64), product_type VARCHAR(128), variant TEXT,
    estado VARCHAR(24), rule_version VARCHAR(80), exact_key TEXT, combo BOOLEAN, al_peso BOOLEAN,
    contenido_total NUMERIC(14,4), contenido_unidad_base VARCHAR(16), core_key TEXT,
    is_marketplace_only BOOLEAN, es_marca_propia BOOLEAN
) ON COMMIT DROP;
\\copy tmp_trade_items FROM '{trade_items}' WITH (FORMAT csv, NULL '__PG_NULL__')
INSERT INTO dim_trade_item (
    trade_item_id, gtin, brand, marca_madre, commercial_description, net_quantity,
    net_quantity_unit, pack_units, presentation, product_type, variant, estado,
    rule_version, exact_key, combo, al_peso, contenido_total, contenido_unidad_base, core_key,
    is_marketplace_only, es_marca_propia
)
SELECT * FROM tmp_trade_items
ON CONFLICT (trade_item_id) DO NOTHING;

CREATE TEMP TABLE tmp_ti_refresh (
    trade_item_id UUID, gtin VARCHAR(14), brand VARCHAR(128), marca_madre VARCHAR(128),
    commercial_description TEXT, net_quantity NUMERIC(12,4), net_quantity_unit VARCHAR(32),
    pack_units INTEGER, presentation VARCHAR(64), product_type VARCHAR(128), variant TEXT,
    estado VARCHAR(24), rule_version VARCHAR(80), exact_key TEXT, combo BOOLEAN, al_peso BOOLEAN,
    contenido_total NUMERIC(14,4), contenido_unidad_base VARCHAR(16), core_key TEXT,
    is_marketplace_only BOOLEAN, es_marca_propia BOOLEAN
) ON COMMIT DROP;
\\copy tmp_ti_refresh FROM '{ti_refresh}' WITH (FORMAT csv, NULL '__PG_NULL__')
UPDATE dim_trade_item d
SET gtin = COALESCE(r.gtin, d.gtin),
    brand = r.brand,
    marca_madre = r.marca_madre,
    commercial_description = r.commercial_description,
    net_quantity = r.net_quantity,
    net_quantity_unit = r.net_quantity_unit,
    pack_units = r.pack_units,
    presentation = r.presentation,
    product_type = r.product_type,
    variant = r.variant,
    estado = CASE WHEN d.estado = 'confirmado' THEN 'confirmado' ELSE r.estado END,
    rule_version = r.rule_version,
    exact_key = r.exact_key,
    combo = r.combo,
    al_peso = r.al_peso,
    contenido_total = r.contenido_total,
    contenido_unidad_base = r.contenido_unidad_base,
    core_key = r.core_key,
    is_marketplace_only = r.is_marketplace_only,
    es_marca_propia = r.es_marca_propia,
    updated_at = NOW()
FROM tmp_ti_refresh r
WHERE d.trade_item_id = r.trade_item_id;

CREATE TEMP TABLE tmp_ti_updates (trade_item_id UUID, estado VARCHAR(24)) ON COMMIT DROP;
\\copy tmp_ti_updates FROM '{ti_updates}' WITH (FORMAT csv, NULL '__PG_NULL__')
UPDATE dim_trade_item d
SET estado = u.estado, updated_at = NOW()
FROM tmp_ti_updates u
WHERE d.trade_item_id = u.trade_item_id AND d.estado <> u.estado;

CREATE TEMP TABLE tmp_gtins (
    gtin VARCHAR(14), gtin_interno BOOLEAN, retailer_scope VARCHAR(32),
    trade_item_id UUID, first_seen_at TIMESTAMPTZ
) ON COMMIT DROP;
\\copy tmp_gtins FROM '{gtins}' WITH (FORMAT csv, NULL '__PG_NULL__')
INSERT INTO trade_item_gtin (gtin, gtin_interno, retailer_scope, trade_item_id, first_seen_at)
SELECT * FROM tmp_gtins
ON CONFLICT (gtin, gtin_interno, retailer_scope) DO NOTHING;

CREATE TEMP TABLE tmp_decisions (
    decision_id UUID, run_id UUID, retailer VARCHAR(32), sku_id VARCHAR(64),
    trade_item_id UUID, level VARCHAR(16), outcome VARCHAR(24), score NUMERIC(8,4),
    evidence JSONB, rule_version VARCHAR(80), model_version VARCHAR(80), decided_at TIMESTAMPTZ
) ON COMMIT DROP;
\\copy tmp_decisions FROM '{decisions}' WITH (FORMAT csv, NULL '__PG_NULL__')
INSERT INTO match_decision (
    decision_id, run_id, retailer, sku_id, trade_item_id, level, outcome,
    score, evidence, rule_version, model_version, decided_at
)
SELECT * FROM tmp_decisions
ON CONFLICT (decision_id) DO NOTHING;

CREATE TEMP TABLE tmp_close_bridges (bridge_id BIGINT, valid_to TIMESTAMPTZ) ON COMMIT DROP;
\\copy tmp_close_bridges FROM '{close_bridges}' WITH (FORMAT csv, NULL '__PG_NULL__')
UPDATE bridge_sku_trade_item b
SET valid_to = c.valid_to
FROM tmp_close_bridges c
WHERE b.bridge_id = c.bridge_id AND b.valid_to IS NULL AND b.match_method <> 'H';

CREATE TEMP TABLE tmp_refresh_bridges (
    bridge_id BIGINT, sku_fingerprint VARCHAR(64), rule_version VARCHAR(80), decision_id UUID,
    channel VARCHAR(16), provisional_reason VARCHAR(40)
) ON COMMIT DROP;
\\copy tmp_refresh_bridges FROM '{refresh_bridges}' WITH (FORMAT csv, NULL '__PG_NULL__')
UPDATE bridge_sku_trade_item b
SET sku_fingerprint = r.sku_fingerprint,
    rule_version = r.rule_version,
    decision_id = r.decision_id,
    channel = r.channel,
    provisional_reason = CASE WHEN b.match_method = 'H' THEN b.provisional_reason ELSE r.provisional_reason END
FROM tmp_refresh_bridges r
WHERE b.bridge_id = r.bridge_id AND b.valid_to IS NULL;

CREATE TEMP TABLE tmp_promote_bridges (bridge_id BIGINT, decision_id UUID) ON COMMIT DROP;
\\copy tmp_promote_bridges FROM '{promote_bridges}' WITH (FORMAT csv, NULL '__PG_NULL__')
UPDATE bridge_sku_trade_item b
SET match_method = 'N2',
    match_status = 'confirmed',
    confidence_score = 0.99,
    provisional_reason = NULL,
    decision_id = p.decision_id
FROM tmp_promote_bridges p
WHERE b.bridge_id = p.bridge_id AND b.valid_to IS NULL AND b.match_method = 'PROVISIONAL';

CREATE TEMP TABLE tmp_new_bridges (
    retailer VARCHAR(32), market_id VARCHAR(32), sku_id VARCHAR(64), trade_item_id UUID,
    match_method VARCHAR(32), confidence_score NUMERIC(5,4), match_status VARCHAR(32),
    model_version VARCHAR(64), rule_version VARCHAR(80), valid_from TIMESTAMPTZ,
    decision_id UUID, sku_fingerprint VARCHAR(64), is_store_duplicate BOOLEAN,
    channel VARCHAR(16), provisional_reason VARCHAR(40)
) ON COMMIT DROP;
\\copy tmp_new_bridges FROM '{new_bridges}' WITH (FORMAT csv, NULL '__PG_NULL__')
INSERT INTO bridge_sku_trade_item (
    retailer, market_id, sku_id, trade_item_id, match_method, confidence_score,
    match_status, model_version, rule_version, valid_from, decision_id,
    sku_fingerprint, is_store_duplicate, channel, provisional_reason
)
SELECT n.*
FROM tmp_new_bridges n
WHERE NOT EXISTS (
    SELECT 1 FROM bridge_sku_trade_item x
    WHERE x.retailer = n.retailer
      AND x.market_id = n.market_id
      AND x.sku_id = n.sku_id
      AND x.valid_to IS NULL
);

CREATE TEMP TABLE tmp_review_queue (
    retailer VARCHAR(32), sku_id VARCHAR(64), candidate_trade_item_id UUID,
    reason VARCHAR(48), priority NUMERIC(8,4), evidence JSONB,
    status VARCHAR(24), run_id UUID, created_at TIMESTAMPTZ
) ON COMMIT DROP;
\\copy tmp_review_queue FROM '{review_queue}' WITH (FORMAT csv, NULL '__PG_NULL__')
INSERT INTO match_review_queue (
    retailer, sku_id, candidate_trade_item_id, reason, priority, evidence, status, run_id, created_at
)
SELECT * FROM tmp_review_queue
ON CONFLICT DO NOTHING;
""" + fail_stmt + "\nCOMMIT;\n"

    execute_transaction_with_csv(sql_template, csv_payloads, database=database, env=env)


def export_identity_parquet(
    out_dir: Path,
    *,
    database: str | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, int]:
    """Exporta tablas vigentes de identidad desde PostgreSQL a Parquet para DuckDB (§ 7.7)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    has_ti_004 = has_columns(
        "dim_trade_item",
        ["is_marketplace_only", "es_marca_propia"],
        database=database,
        env=env,
    )
    ti_extra = (
        "is_marketplace_only, es_marca_propia"
        if has_ti_004
        else "false AS is_marketplace_only, false AS es_marca_propia"
    )
    has_br_004 = has_columns(
        "bridge_sku_trade_item",
        ["channel", "provisional_reason"],
        database=database,
        env=env,
    )
    br_extra = (
        "channel, provisional_reason"
        if has_br_004
        else "'own'::text AS channel, NULL::text AS provisional_reason"
    )

    exports = {
        "dim_trade_item.parquet": (
            f"""
            SELECT trade_item_id::text, brand, marca_madre, commercial_description,
                   pack_units, presentation, product_type, variant, estado,
                   rule_version, exact_key, combo, al_peso,
                   contenido_total::double precision AS contenido_total,
                   contenido_unidad_base, core_key,
                   {ti_extra}
            FROM dim_trade_item
            ORDER BY trade_item_id
            """,
            {
                "trade_item_id": pl.String, "brand": pl.String, "marca_madre": pl.String,
                "commercial_description": pl.String, "pack_units": pl.Int64, "presentation": pl.String,
                "product_type": pl.String, "variant": pl.String, "estado": pl.String,
                "rule_version": pl.String, "exact_key": pl.String, "combo": pl.Boolean, "al_peso": pl.Boolean,
                "contenido_total": pl.Float64, "contenido_unidad_base": pl.String, "core_key": pl.String,
                "is_marketplace_only": pl.Boolean, "es_marca_propia": pl.Boolean,
            },
        ),
        "trade_item_gtin.parquet": (
            """
            SELECT gtin, gtin_interno, retailer_scope, trade_item_id::text
            FROM trade_item_gtin
            ORDER BY gtin, gtin_interno, retailer_scope
            """,
            {
                "gtin": pl.String, "gtin_interno": pl.Boolean,
                "retailer_scope": pl.String, "trade_item_id": pl.String,
            },
        ),
        "bridge_sku_trade_item_vigente.parquet": (
            f"""
            SELECT bridge_id, retailer, market_id, sku_id, trade_item_id::text,
                   match_method, confidence_score::double precision AS confidence_score,
                   match_status, rule_version, decision_id::text, sku_fingerprint,
                   is_store_duplicate, {br_extra}, valid_from::text
            FROM bridge_sku_trade_item
            WHERE valid_to IS NULL
            ORDER BY retailer, sku_id
            """,
            {
                "bridge_id": pl.Int64, "retailer": pl.String, "market_id": pl.String,
                "sku_id": pl.String, "trade_item_id": pl.String, "match_method": pl.String,
                "confidence_score": pl.Float64, "match_status": pl.String, "rule_version": pl.String,
                "decision_id": pl.String, "sku_fingerprint": pl.String,
                "is_store_duplicate": pl.Boolean, "channel": pl.String,
                "provisional_reason": pl.String, "valid_from": pl.String,
            },
        ),
    }

    counts: dict[str, int] = {}
    for fname, (sql, schema) in exports.items():
        rows = query_csv(sql, database=database, env=env)
        typed_rows = []
        for r in rows:
            tr: dict[str, Any] = {}
            for col, dtype in schema.items():
                v = r.get(col)
                if v is None:
                    tr[col] = None
                elif dtype == pl.Boolean:
                    tr[col] = v in ("t", "true", "True", True)
                elif dtype == pl.Int64:
                    tr[col] = int(v)
                elif dtype == pl.Float64:
                    tr[col] = float(v)
                else:
                    tr[col] = str(v)
            typed_rows.append(tr)
        target = out_dir / fname
        tmp_t = target.with_suffix(".parquet.tmp")
        pl.DataFrame(typed_rows, schema=schema).write_parquet(tmp_t)
        tmp_t.replace(target)
        counts[fname] = len(typed_rows)

    return counts


def load_catalog_with_fichas(repo: Path) -> list[dict[str, Any]]:
    """Une el catálogo vigente (`productos`) con `fichas.parquet` y detecta marketplace/departamento."""
    repo = Path(repo).resolve()
    prod_dir = repo / "data" / "tablas" / "productos"
    precios_dir = repo / "data" / "tablas" / "precios"
    fichas_file = repo / "data" / "tablas" / "fichas" / "fichas.parquet"

    if not fichas_file.exists():
        build_fichas(repo)

    prod_pqs = sorted(prod_dir.glob("*.parquet"))
    if not prod_pqs:
        raise FileNotFoundError(f"No hay archivos Parquet en {prod_dir}")
    prod_sql = ", ".join(f"'{p.as_posix()}'" for p in prod_pqs)

    precios_pqs = sorted(precios_dir.glob("dt=*.parquet")) if precios_dir.exists() else []
    con = duckdb.connect()
    try:
        prod_cols = {
            r[0]
            for r in con.sql(f"DESCRIBE SELECT * FROM read_parquet([{prod_sql}], union_by_name=true)").fetchall()
        }
        has_prod_mkt = "es_marketplace" in prod_cols
        has_prod_dept = "departamento" in prod_cols
        p_mkt_select = "es_marketplace" if has_prod_mkt else "CAST(NULL AS BOOLEAN) AS es_marketplace"
        p_dept_select = "departamento" if has_prod_dept else "CAST(NULL AS VARCHAR) AS departamento"

        if precios_pqs:
            pr_sql = ", ".join(f"'{p.as_posix()}'" for p in precios_pqs)
            mkt_cte = f"""
            mkt_flags AS (
                SELECT retailer, sku_id,
                       arg_max(es_marketplace, dt) AS mkt,
                       arg_max(departamento, dt) AS departamento
                FROM read_parquet([{pr_sql}], union_by_name=true)
                GROUP BY retailer, sku_id
            ),
            """
            mkt_join = "LEFT JOIN mkt_flags m USING (retailer, sku_id)"
            mkt_col = "coalesce(p.es_marketplace, m.mkt, false) AS mkt"
            dept_col = "coalesce(p.departamento, m.departamento) AS departamento"
        else:
            mkt_cte = ""
            mkt_join = ""
            mkt_col = "coalesce(p.es_marketplace, false) AS mkt"
            dept_col = "p.departamento AS departamento"

        sql = f"""
        WITH {mkt_cte}
        prods AS (
            SELECT retailer, sku_id, raw_name, brand, category_path, gtin, gtin_interno, measurement_unit,
                   {p_mkt_select}, {p_dept_select}
            FROM (
                SELECT *, ROW_NUMBER() OVER (PARTITION BY retailer, sku_id ORDER BY last_seen DESC) AS rn
                FROM read_parquet([{prod_sql}], union_by_name=true)
            )
            WHERE rn = 1
        )
        SELECT p.retailer, p.sku_id, p.raw_name, p.brand, p.category_path,
               p.gtin, coalesce(p.gtin_interno, false) AS gtin_interno,
               p.measurement_unit, {mkt_col}, {dept_col},
               f.huella, f.orig_tipo_producto, f.orig_contenido_neto,
               f.orig_presentacion, f.orig_unidades_pack
        FROM prods p
        LEFT JOIN read_parquet('{fichas_file.as_posix()}') f USING (retailer, sku_id)
        {mkt_join}
        ORDER BY p.retailer, p.sku_id
        """
        df = con.sql(sql).pl()
    finally:
        con.close()
    return df.to_dicts()


def dismiss_unchanged_human_queue(
    *,
    database: str | None = None,
    env: dict[str, str] | None = None,
) -> int:
    """Descarta falsos 'cambio_sku_humano' pendientes cuya huella no cambió respecto al bridge 'H' vigente."""
    sql = """
BEGIN;
SELECT pg_advisory_xact_lock(918273645);
WITH updated AS (
    UPDATE match_review_queue q
    SET status = 'dismissed',
        resolved_at = now(),
        evidence = q.evidence || jsonb_build_object('dismissed_reason', 'unchanged_fingerprint_rule_bump')
    FROM bridge_sku_trade_item b
    WHERE q.status = 'pending'
      AND q.reason = 'cambio_sku_humano'
      AND b.valid_to IS NULL
      AND b.match_method = 'H'
      AND b.retailer = q.retailer
      AND b.sku_id = q.sku_id
      AND b.trade_item_id = q.candidate_trade_item_id
      AND b.sku_fingerprint IS NOT NULL
      AND b.sku_fingerprint = q.evidence->>'sku_fingerprint'
    RETURNING q.queue_id
)
SELECT COUNT(*) FROM updated;
COMMIT;
"""
    out = run_sql(sql, database=database, env=env, tuples_only=True)
    lines = [ln.strip() for ln in out.splitlines() if ln.strip().isdigit()]
    return int(lines[-1]) if lines else 0


def dismiss_marketplace_queue(
    *,
    database: str | None = None,
    env: dict[str, str] | None = None,
) -> int:
    """Descarta pendientes en match_review_queue que involucren marketplace en cualquiera de los lados."""
    if not (
        has_columns("bridge_sku_trade_item", ["channel"], database=database, env=env)
        and has_columns("dim_trade_item", ["is_marketplace_only"], database=database, env=env)
    ):
        raise PostgresError(
            "La base de datos no tiene las columnas de la migración 004 "
            "(bridge_sku_trade_item.channel / dim_trade_item.is_marketplace_only). "
            "Ejecute primero `make identidad-migrate` y luego `make identidad`."
        )
    sql = """
BEGIN;
SELECT pg_advisory_xact_lock(918273645);
WITH updated AS (
    UPDATE match_review_queue q
    SET status = 'dismissed',
        resolved_at = now(),
        evidence = q.evidence || jsonb_build_object('dismissed_reason', 'marketplace_excluded')
    WHERE q.status = 'pending'
      AND (
          EXISTS (
              SELECT 1 FROM bridge_sku_trade_item b
              WHERE b.valid_to IS NULL
                AND b.retailer = q.retailer
                AND b.sku_id = q.sku_id
                AND b.channel = 'marketplace'
          )
          OR EXISTS (
              SELECT 1 FROM dim_trade_item ti
              WHERE ti.trade_item_id = q.candidate_trade_item_id
                AND ti.is_marketplace_only = TRUE
          )
      )
    RETURNING q.queue_id
)
SELECT COUNT(*) FROM updated;
COMMIT;
"""
    out = run_sql(sql, database=database, env=env, tuples_only=True)
    lines = [ln.strip() for ln in out.splitlines() if ln.strip().isdigit()]
    return int(lines[-1]) if lines else 0


def run_identity_sync(
    repo: Path,
    *,
    dry_run: bool = False,
    database: str | None = None,
    env: dict[str, str] | None = None,
    export_parquet: bool = True,
) -> dict[str, Any]:
    """Ejecuta migraciones, planifica actualizaciones determinísticas, aplica en Postgres y exporta Parquet."""
    repo = Path(repo).resolve()
    if not dry_run:
        apply_migrations(database=database, env=env)

    rules = load_rules()
    sku_records = load_catalog_with_fichas(repo)
    active_bridges, existing_tis, existing_gtins = load_pg_state(database=database, env=env)

    plan = plan_identity_updates(
        sku_records,
        active_bridges=active_bridges,
        existing_trade_items=existing_tis,
        existing_gtins=existing_gtins,
        rules=rules,
    )

    exported: dict[str, int] = {}
    if not dry_run:
        apply_identity_plan(plan, database=database, env=env)
        id_dir = repo / "data" / "tablas" / "identidad"
        parquet_ready = (id_dir / "bridge_sku_trade_item_vigente.parquet").exists() and (id_dir / "dim_trade_item.parquet").exists()
        has_plan_writes = any([
            plan.skus_processed > 0,
            plan.new_trade_items,
            plan.updated_trade_items,
            plan.refreshed_trade_items,
            plan.new_gtins,
            plan.close_bridge_ids,
            plan.refresh_bridges,
            plan.promote_bridges,
            plan.new_bridges,
            plan.new_decisions,
            plan.new_review_items,
        ])
        if export_parquet and (has_plan_writes or not parquet_ready):
            exported = export_identity_parquet(
                id_dir,
                database=database,
                env=env,
            )

    return {
        "dry_run": dry_run,
        "run_id": plan.run_id,
        "rule_version": plan.rule_version,
        "skus_total": plan.skus_total,
        "skus_skipped": plan.skus_skipped,
        "skus_processed": plan.skus_processed,
        "decisions": {
            "N1": plan.decisions_n1,
            "N1b": plan.decisions_n1b,
            "N2": plan.decisions_n2,
            "provisional": plan.decisions_provisional,
            "keep_human": plan.decisions_keep_human,
            "fingerprint_refresh": plan.decisions_fingerprint_refresh,
        },
        "new_trade_items": len(plan.new_trade_items),
        "queued_review": plan.queued_review,
        "exported_parquet": exported,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Motor de identidades canónicas en PostgreSQL (E1.8.3).")
    parser.add_argument("--repo", default=".", help="Raíz del repositorio")
    parser.add_argument("--migrate-only", action="store_true", help="Solo aplicar migraciones pendientes")
    parser.add_argument("--dry-run", action="store_true", help="Planificar sin escribir en Postgres ni Parquet")
    parser.add_argument("--backup", action="store_true", help="Generar respaldo pg_dump en data/backups/")
    parser.add_argument("--if-configured", action="store_true", help="Con --backup, omitir sin error si PGDATABASE no está definido")
    parser.add_argument("--dismiss-stale-human-queue", action="store_true", help="Descartar falsos cambio_sku_humano con huella idéntica al bridge H")
    parser.add_argument("--dismiss-marketplace-queue", action="store_true", help="Descartar pendientes de match_review_queue que involucren marketplace")
    parser.add_argument("--database", default=None, help="Nombre de base PostgreSQL (opcional, usa PGDATABASE)")
    args = parser.parse_args(argv)

    repo = Path(args.repo).resolve()

    if args.migrate_only:
        info = check_connection(database=args.database)
        res = apply_migrations(database=args.database)
        print(f"PostgreSQL conectado: db={info['db']} user={info['usr']} ver={info['ver']}")
        print(f"Migraciones aplicadas={res['applied']} omitidas={res['skipped']}")
        return 0

    if args.backup:
        if args.if_configured and not args.database and not os.environ.get("PGDATABASE", "").strip():
            print("Respaldo pg_dump omitido (PGDATABASE no configurado).")
            return 0
        today = datetime.now(LIMA_TZ).strftime("%Y-%m-%d")
        out_path = repo / "data" / "backups" / f"retail_intel_{today}.dump"
        backup_res = backup_db(out_path, database=args.database)
        print(f"Respaldo generado: {backup_res['dump_path']} (sha256={backup_res['sha256'][:16]}...)")
        return 0

    if args.dismiss_stale_human_queue:
        n_dismissed = dismiss_unchanged_human_queue(database=args.database)
        print(f"Falsos cambio_sku_humano descartados: {n_dismissed}")
        return 0

    if args.dismiss_marketplace_queue:
        n_mkt = dismiss_marketplace_queue(database=args.database)
        print(f"Pendientes marketplace descartados: {n_mkt}")
        return 0

    st = run_identity_sync(repo, dry_run=args.dry_run, database=args.database)
    prefix = "[DRY-RUN] " if st["dry_run"] else ""
    print(
        f"{prefix}Identidad ({st['rule_version']}): total={st['skus_total']} "
        f"omitidos={st['skus_skipped']} procesados={st['skus_processed']} "
        f"nuevos_ti={st['new_trade_items']} cola_revision={st['queued_review']}"
    )
    print(f"  Decisiones: {st['decisions']}")
    if st["exported_parquet"]:
        print(f"  Parquet exportado: {st['exported_parquet']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
