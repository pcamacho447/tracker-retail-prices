"""Ingeniería de features y guardas anti-leakage (sin dependencias ML)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from scripts.matching import RulesBundle, load_rules
from scripts.matching.comparador import compare_extracted_v1
from scripts.matching.extractor import CompiledRules, extract_record_v1
from scripts.referencia.consolidar import etiquetas_vigentes
from scripts.referencia.evaluar import pair_weight, rasgos_de_pares
from scripts.referencia.baseline_v0 import macro_categoria

CATEGORICAL_FEATURES: tuple[str, ...] = (
    "g_marca",
    "g_contenido",
    "g_pack",
    "g_nucleo",
    "g_envase",
    "g_cabeza",
    "g_residuo",
    "categoria",
    "pareja_tiendas",
)

NUMERIC_FEATURES: tuple[str, ...] = (
    "tfidf",
    "jaccard",
    "jaro_winkler",
    "ratio_longitud_nombre",
    "overlap_tokens",
    "ratio_contenido_num",
    "contenido_disponible",
    "cosine_sim_siamese",
)

ALL_FEATURES: tuple[str, ...] = CATEGORICAL_FEATURES + NUMERIC_FEATURES

FORBIDDEN_FEATURES: frozenset[str] = frozenset(
    {
        "gtin",
        "gtin_interno",
        "comparte_codigo",
        "codigos_distintos",
        "rep_of",
        "item_id",
        "etiqueta",
        "y",
        "zona",
        "pi",
        "division",
        "selling_price",
        "list_price",
        "price_ratio",
        "sku_id",
        "trade_item_id",
        "candidate_trade_item_id",
        "own_trade_item_id",
        "sku_fingerprint",
        "critical_sig",
        "priority",
        "ml_score",
        "fs_score",
        "queue_id",
        "review_id",
        "decision_id",
        "product_url",
        "final_decision",
        "outcome",
        "model_version",
        "rule_version",
    }
)

CRITICAL_A3_GUARDS: tuple[str, ...] = (
    "g_marca",
    "g_contenido",
    "g_pack",
    "g_envase",
    "g_combo",
    "g_al_peso",
)


def has_critical_a3_conflict(row: dict[str, Any]) -> bool:
    """True si algún candado crítico A3 está en conflicto ('c')."""
    return any(row.get(g) == "c" for g in CRITICAL_A3_GUARDS)


def canonical_pair_key(
    side_a: dict[str, Any], side_b: dict[str, Any]
) -> tuple[tuple[str, str], tuple[str, str]]:
    """Clave canónica simétrica (orden-invariante) para un par de SKUs."""
    ka = (str(side_a.get("retailer") or "").strip().lower(), str(side_a.get("sku_id") or "").strip())
    kb = (str(side_b.get("retailer") or "").strip().lower(), str(side_b.get("sku_id") or "").strip())
    return (ka, kb) if ka <= kb else (kb, ka)


def jaro_winkler_similarity(s1: str, s2: str, prefix_weight: float = 0.1) -> float:
    """Similitud Jaro-Winkler en [0.0, 1.0] implementada en Python puro."""
    if not s1 and not s2:
        return 1.0
    if not s1 or not s2:
        return 0.0
    if s1 == s2:
        return 1.0

    len1, len2 = len(s1), len(s2)
    match_dist = max(0, max(len1, len2) // 2 - 1)
    s1_matches = [False] * len1
    s2_matches = [False] * len2

    matches = 0
    for i in range(len1):
        start = max(0, i - match_dist)
        end = min(i + match_dist + 1, len2)
        for j in range(start, end):
            if s2_matches[j] or s1[i] != s2[j]:
                continue
            s1_matches[i] = True
            s2_matches[j] = True
            matches += 1
            break

    if matches == 0:
        return 0.0

    t = 0
    k = 0
    for i in range(len1):
        if not s1_matches[i]:
            continue
        while not s2_matches[k]:
            k += 1
        if s1[i] != s2[k]:
            t += 1
        k += 1
    transpositions = t / 2.0

    jaro = (matches / len1 + matches / len2 + (matches - transpositions) / matches) / 3.0
    prefix = 0
    for c1, c2 in zip(s1, s2, strict=False):
        if c1 == c2 and prefix < 4:
            prefix += 1
        else:
            break
    return float(min(1.0, jaro + prefix * prefix_weight * (1.0 - jaro)))


def build_pair_text(raw_name: str | None, brand: str | None, ext: dict[str, Any]) -> str:
    """Texto canónico normalizado para el Siamese Text Encoder (sin skew train/serve)."""
    canon = str(ext.get("canon") or "").strip()
    if canon:
        return canon
    parts: list[str] = []
    marca = str(ext.get("marca_norm") or ext.get("brand_norm") or brand or "").strip().lower()
    if marca:
        parts.append(marca)
    core_tokens = ext.get("core_tokens") or []
    if core_tokens:
        parts.extend(str(t).strip().lower() for t in core_tokens if str(t).strip())
    elif ext.get("name_norm"):
        parts.append(str(ext["name_norm"]).strip().lower())
    elif raw_name:
        parts.append(str(raw_name).strip().lower())
    return " ".join(parts).strip() or "desconocido"


def _compute_content_ratio(ext_a: dict[str, Any], ext_b: dict[str, Any]) -> tuple[float, int]:
    """Devuelve (ratio_contenido_num, contenido_disponible) en [0, 1] cuando ambos tienen misma unidad."""
    if (
        ext_a.get("contenido_estado") == "ok"
        and ext_b.get("contenido_estado") == "ok"
        and ext_a.get("contenido_total") is not None
        and ext_b.get("contenido_total") is not None
        and ext_a.get("contenido_unidad_base") is not None
        and ext_a.get("contenido_unidad_base") == ext_b.get("contenido_unidad_base")
    ):
        va = abs(float(ext_a["contenido_total"]))
        vb = abs(float(ext_b["contenido_total"]))
        denom = max(va, vb)
        if denom > 0.0:
            return round(min(va, vb) / denom, 6), 1
    return 0.0, 0


def _infer_pareja_tiendas(ret_a: str, other_retailers: set[str]) -> str:
    """Mapea (retailer_a, other_retailers) al mismo vocabulario de pareja_tiendas de fixtures."""
    ra = ret_a.strip().lower()
    others = {r.strip().lower() for r in other_retailers if r}
    if not others:
        return "desconocida"
    if ra == "tottus" or "tottus" in others:
        return "tottus-otras"
    cencosud = {"metro", "wong"}
    if ra in cencosud and others.issubset(cencosud):
        return "metro-wong"
    if (ra == "plazavea" and (others & cencosud)) or (ra in cencosud and "plazavea" in others):
        return "plazavea-cencosud"
    return "otras"


def extract_pair_features(
    side_a: dict[str, Any],
    ext_a: dict[str, Any],
    side_b: dict[str, Any],
    ext_b: dict[str, Any],
    guards: dict[str, Any],
    tfidf: float,
    jw: float,
    categoria: str,
    pareja_tiendas: str,
) -> dict[str, Any]:
    """Construye el diccionario de features tabulares (sin cosine_sim_siamese inicializada)."""
    name_a = str(ext_a.get("name_norm") or side_a.get("raw_name") or "").strip()
    name_b = str(ext_b.get("name_norm") or side_b.get("raw_name") or "").strip()
    la, lb = len(name_a), len(name_b)
    ratio_len = (min(la, lb) / max(la, lb)) if max(la, lb) > 0 else 0.0

    toks_a = set(ext_a.get("core_tokens") or [])
    toks_b = set(ext_b.get("core_tokens") or [])
    min_toks = min(len(toks_a), len(toks_b))
    overlap_tokens = (len(toks_a & toks_b) / min_toks) if min_toks > 0 else 0.0

    ratio_cont, cont_disp = _compute_content_ratio(ext_a, ext_b)

    return {
        "g_marca": str(guards.get("g_marca") or "u"),
        "g_contenido": str(guards.get("g_contenido") or "u"),
        "g_pack": str(guards.get("g_pack") or "u"),
        "g_nucleo": str(guards.get("g_nucleo") or "difiere"),
        "g_envase": str(guards.get("g_envase") or "u"),
        "g_cabeza": str(guards.get("g_cabeza") or "c"),
        "g_residuo": str(guards.get("g_residuo") or "u"),
        "categoria": str(categoria or "otros").strip().lower() or "otros",
        "pareja_tiendas": str(pareja_tiendas or "otras").strip().lower() or "otras",
        "tfidf": round(float(tfidf), 6),
        "jaccard": round(float(guards.get("jac", 0.0)), 6),
        "jaro_winkler": round(float(jw), 6),
        "ratio_longitud_nombre": round(float(ratio_len), 6),
        "overlap_tokens": round(float(overlap_tokens), 6),
        "ratio_contenido_num": float(ratio_cont),
        "contenido_disponible": int(cont_disp),
        "cosine_sim_siamese": 0.0,
    }


def extract_pair_features_for_inference(
    rec: dict[str, Any],
    ext_a: dict[str, Any],
    ti_ext_b: dict[str, Any],
    other_retailers: set[str],
    guards: dict[str, Any],
    tfidf: float,
    jw: float | None = None,
) -> dict[str, Any]:
    """Extrae el mismo contrato de features en producción (SKU vs Trade Item canónico)."""
    text_a = build_pair_text(rec.get("raw_name"), rec.get("brand"), ext_a)
    text_b = build_pair_text(ti_ext_b.get("name_norm"), ti_ext_b.get("brand_norm"), ti_ext_b)
    jw_val = float(jw) if jw is not None else jaro_winkler_similarity(text_a, text_b)
    cat = macro_categoria(rec.get("departamento")) or "otros"
    pareja = _infer_pareja_tiendas(str(rec.get("retailer") or ""), other_retailers)
    side_b = {"raw_name": ti_ext_b.get("name_norm") or ti_ext_b.get("canon") or ""}
    return extract_pair_features(
        side_a=rec,
        ext_a=ext_a,
        side_b=side_b,
        ext_b=ti_ext_b,
        guards=guards,
        tfidf=tfidf,
        jw=jw_val,
        categoria=cat,
        pareja_tiendas=pareja,
    )


def assert_no_split_leakage(
    splits: dict[str, list[dict[str, Any]]],
    feature_columns: list[str] | None = None,
) -> None:
    """Verifica 0 solapamiento de pares entre splits, ausencia de rep_of y columnas prohibidas."""
    if feature_columns is not None:
        bad_cols = sorted(set(feature_columns) & FORBIDDEN_FEATURES)
        if bad_cols:
            raise ValueError(f"Columnas prohibidas detectadas en features: {bad_cols}")

    seen_keys: dict[tuple[tuple[str, str], tuple[str, str]], str] = {}
    for split_name, rows in splits.items():
        for r in rows:
            if r.get("rep_of"):
                raise ValueError(
                    f"Fila con rep_of detectada en split '{split_name}': item_id={r.get('item_id')}"
                )
            key = canonical_pair_key(r["a"], r["b"])
            if key in seen_keys and seen_keys[key] != split_name:
                raise ValueError(
                    f"Data leakage detectado: solapamiento de par {key} entre '{seen_keys[key]}' y '{split_name}'"
                )
            seen_keys[key] = split_name


def _row_entity_tokens(row: dict[str, Any]) -> set[str]:
    tokens: set[str] = set()
    for side_key in ("a", "b"):
        side = row.get(side_key)
        if isinstance(side, dict):
            ret = str(side.get("retailer") or "").strip().lower()
            sid = str(side.get("sku_id") or "").strip()
            if ret and sid:
                tokens.add(f"sku:{ret}:{sid}")
            gtin = str(side.get("gtin") or "").strip()
            if gtin:
                tokens.add(f"gtin:{gtin}")
            ti_id = str(side.get("trade_item_id") or "").strip()
            if ti_id:
                tokens.add(f"ti:{ti_id}")
    for direct_ti in ("trade_item_id", "candidate_trade_item_id", "own_trade_item_id"):
        val = str(row.get(direct_ti) or "").strip()
        if val:
            tokens.add(f"ti:{val}")
    return tokens


def build_entity_groups(rows: list[dict[str, Any]]) -> list[str]:
    """Agrupa filas por componente conexa (Union-Find) sobre SKU, GTIN y trade_item_id."""
    if not rows:
        return []
    parent = list(range(len(rows)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    token_owner: dict[str, int] = {}
    for idx, row in enumerate(rows):
        for tok in _row_entity_tokens(row):
            prev = token_owner.get(tok)
            if prev is None:
                token_owner[tok] = idx
            else:
                union(prev, idx)

    return [f"grp_{find(i)}" for i in range(len(rows))]


def assert_no_entity_leakage(
    splits: dict[str, list[dict[str, Any]]],
    forbidden_entities: set[str] | None = None,
) -> None:
    """Verifica 0 solapamiento de entidades (SKU, GTIN, trade_item_id) entre splits."""
    seen_entities: dict[str, str] = {}
    for split_name, rows in splits.items():
        for row in rows:
            toks = _row_entity_tokens(row)
            if forbidden_entities:
                overlap = sorted(toks & forbidden_entities)
                if overlap:
                    raise ValueError(
                        f"Entity leakage contra conjunto prohibido en '{split_name}': {overlap[0]}"
                    )
            for tok in toks:
                prev_split = seen_entities.get(tok)
                if prev_split is not None and prev_split != split_name:
                    raise ValueError(
                        f"Entity leakage detectado: {tok} aparece en '{prev_split}' y '{split_name}'"
                    )
                seen_entities[tok] = split_name


def assert_oof_fold_integrity(fold_assignments: list[int], n_samples: int, n_splits: int) -> None:
    """Verifica que los folds OOF cubran exactamente todas las filas con todos los folds activos."""
    if len(fold_assignments) != n_samples:
        raise ValueError(
            f"Cantidad de asignaciones OOF ({len(fold_assignments)}) != n_samples ({n_samples})"
        )
    unique_folds = set(fold_assignments)
    expected_folds = set(range(n_splits))
    if unique_folds != expected_folds:
        raise ValueError(
            f"Folds OOF incompletos: observados={sorted(unique_folds)}, esperados={sorted(expected_folds)}"
        )


def normalized_train_weights(rows: list[dict[str, Any]]) -> list[float]:
    """Pesos de entrenamiento basados en pair_weight winsorizado (20x mediana) y media 1 por clase."""
    if not rows:
        return []
    weights = [1.0] * len(rows)
    for cls in ("MATCH", "NON_MATCH"):
        idxs = [i for i, r in enumerate(rows) if r.get("etiqueta") == cls]
        if not idxs:
            continue
        raw_w = [
            pair_weight(rows[i], division="entrenamiento", adjust_division=True)
            for i in idxs
        ]
        sorted_w = sorted(raw_w)
        med_w = sorted_w[len(sorted_w) // 2]
        cap_w = max(med_w * 20.0, 1e-9)
        capped = [min(w, cap_w) for w in raw_w]
        mean_c = sum(capped) / len(capped)
        for idx, w in zip(idxs, capped, strict=False):
            val = w / mean_c if mean_c > 0 else 1.0
            weights[idx] = float(val if math.isfinite(val) and val > 0 else 1.0)
    return weights


def load_split_datasets(
    fixtures_dir: Path,
    rules: RulesBundle | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Carga entrenamiento, calibracion y test con features tabulares y textos canónicos."""
    bundle = rules if rules is not None else load_rules()
    compiled = CompiledRules(bundle)
    vig = etiquetas_vigentes(fixtures_dir)

    splits: dict[str, list[dict[str, Any]]] = {}
    for div in ("entrenamiento", "calibracion", "test"):
        raw_path = fixtures_dir / f"pares_{div}.jsonl"
        raw_items = [
            json.loads(line)
            for line in raw_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        orig_items = [it for it in raw_items if not it.get("rep_of")]
        r_v0 = rasgos_de_pares(fixtures_dir, orig_items)

        out_rows: list[dict[str, Any]] = []
        for it in orig_items:
            v = vig.get(it["item_id"], {})
            etq = v.get("etiqueta")
            if etq not in ("MATCH", "NON_MATCH"):
                continue

            side_a = it["a"]
            side_b = it["b"]
            ext_a = extract_record_v1(
                side_a.get("raw_name"), side_a.get("brand"), side_a.get("measurement_unit"), compiled
            )
            ext_b = extract_record_v1(
                side_b.get("raw_name"), side_b.get("brand"), side_b.get("measurement_unit"), compiled
            )
            guards = compare_extracted_v1(side_a, ext_a, side_b, ext_b, compiled)
            rasgo = r_v0[it["item_id"]]
            tfidf_v = float(rasgo["tfidf"])
            text_a = build_pair_text(side_a.get("raw_name"), side_a.get("brand"), ext_a)
            text_b = build_pair_text(side_b.get("raw_name"), side_b.get("brand"), ext_b)
            jw_v = jaro_winkler_similarity(text_a, text_b)

            feats = extract_pair_features(
                side_a=side_a,
                ext_a=ext_a,
                side_b=side_b,
                ext_b=ext_b,
                guards=guards,
                tfidf=tfidf_v,
                jw=jw_v,
                categoria=str(it.get("categoria") or "otros"),
                pareja_tiendas=str(it.get("pareja") or "otras"),
            )
            out_rows.append(
                {
                    "item_id": it["item_id"],
                    "division": div,
                    "zona": str(it.get("zona") or ""),
                    "pi": float(it.get("pi") or 1.0),
                    "rep_of": None,
                    "etiqueta": etq,
                    "y": 1 if etq == "MATCH" else 0,
                    "a": side_a,
                    "b": side_b,
                    "g_combo": guards["g_combo"],
                    "g_al_peso": guards["g_al_peso"],
                    "has_a3_conflict": has_critical_a3_conflict(guards),
                    "text_a": build_pair_text(side_a.get("raw_name"), side_a.get("brand"), ext_a),
                    "text_b": build_pair_text(side_b.get("raw_name"), side_b.get("brand"), ext_b),
                    **feats,
                }
            )
        splits[div] = out_rows

    assert_no_split_leakage(splits, feature_columns=list(ALL_FEATURES))
    return splits
