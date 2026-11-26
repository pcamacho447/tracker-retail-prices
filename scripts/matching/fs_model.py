"""Modelo probabilístico Fellegi-Sunter v1 (entrenado solo en entrenamiento, sin dependencias externas)
y medición de criterios B4 (par verdadero en top-5) y B5 (recall sin código sobre F3).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from scripts.matching import RulesBundle, load_rules
from scripts.matching.comparador import compare_extracted_v1
from scripts.matching.extractor import CompiledRules, extract_record_v1
from scripts.referencia.consolidar import etiquetas_vigentes
from scripts.referencia.evaluar import pair_weight, rasgos_de_pares, tfidf_bin

FS_MODEL_SEMVER = "fs-v1.0.0"
FS_V1_ATTRS = (
    "g_marca",
    "g_contenido",
    "g_pack",
    "g_nucleo",
    "g_envase",
    "g_cabeza",
    "g_residuo",
    "tfidf_bin",
)
DEFAULT_FS_WEIGHTS_PATH = Path(__file__).resolve().parent.parent.parent / "config" / "matching" / "fs_weights_v1.json"


@dataclass(frozen=True)
class FSModel:
    model_version: str
    content_hash: str
    rules_version: str
    weights: dict[str, dict[str, float]]
    umbral_abstencion_bajo: float
    umbral_alto_informativo: float
    n_train_pairs: int

    def score(self, guards: dict[str, Any], tfidf: float = 0.0) -> float:
        total = 0.0
        tb = guards.get("tfidf_bin") or tfidf_bin(tfidf)
        for attr in FS_V1_ATTRS:
            val = tb if attr == "tfidf_bin" else guards.get(attr)
            if val is not None and attr in self.weights:
                total += float(self.weights[attr].get(str(val), 0.0))
        return round(total, 6)


def fit_fs_v1(rows: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Estima pesos Fellegi-Sunter v1 (incluyendo g_residuo) solo sobre originales de entrenamiento."""
    train_rows = [
        r for r in rows
        if not r.get("rep_of") and r.get("etiqueta") in ("MATCH", "NON_MATCH")
    ]
    if not train_rows:
        return {}

    annotated: list[tuple[dict[str, Any], float]] = []
    for cls in ("MATCH", "NON_MATCH"):
        cls_rows = [r for r in train_rows if r["etiqueta"] == cls]
        if not cls_rows:
            continue
        raw_w = [pair_weight(r, division="entrenamiento", adjust_division=True) for r in cls_rows]
        sorted_w = sorted(raw_w)
        med_w = sorted_w[len(sorted_w) // 2] if sorted_w else 1.0
        cap_w = max(med_w * 20.0, 1e-9)
        capped = [min(w, cap_w) for w in raw_w]
        mean_c = (sum(capped) / len(capped)) if capped else 1.0
        for r, w in zip(cls_rows, capped):
            rc = dict(r)
            rc["tfidf_bin"] = rc.get("tfidf_bin") or tfidf_bin(rc.get("tfidf"))
            annotated.append((rc, w / mean_c if mean_c > 0 else 1.0))

    w_m_tot = sum(w for rc, w in annotated if rc["etiqueta"] == "MATCH")
    w_u_tot = sum(w for rc, w in annotated if rc["etiqueta"] == "NON_MATCH")

    weights: dict[str, dict[str, float]] = {}
    for attr in FS_V1_ATTRS:
        levels = sorted(set(str(rc.get(attr)) for rc, _ in annotated if rc.get(attr) is not None))
        L = len(levels) or 1
        weights[attr] = {}
        for lvl in levels:
            wm = sum(w for rc, w in annotated if rc["etiqueta"] == "MATCH" and str(rc.get(attr)) == lvl)
            wu = sum(w for rc, w in annotated if rc["etiqueta"] == "NON_MATCH" and str(rc.get(attr)) == lvl)
            m_l = (wm + 0.5) / (w_m_tot + 0.5 * L) if w_m_tot > 0 else (1.0 / L)
            u_l = (wu + 0.5) / (w_u_tot + 0.5 * L) if w_u_tot > 0 else (1.0 / L)
            weights[attr][lvl] = round(math.log2(m_l / u_l), 6)
    return weights


def train_and_save_fs_model(
    fixtures_dir: Path,
    out_path: Path = DEFAULT_FS_WEIGHTS_PATH,
    rules: RulesBundle | None = None,
) -> FSModel:
    """Entrena pesos FS v1 solo en entrenamiento y elige umbral bajo mirando solo calibración."""
    bundle = rules if rules is not None else load_rules()
    compiled = CompiledRules(bundle)
    vig = etiquetas_vigentes(fixtures_dir)

    div_rows: dict[str, list[dict[str, Any]]] = {}
    for div in ("entrenamiento", "calibracion"):
        raw_items = [
            json.loads(line)
            for line in (fixtures_dir / f"pares_{div}.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        orig_items = [it for it in raw_items if not it.get("rep_of")]
        r_v0 = rasgos_de_pares(fixtures_dir, orig_items)
        annotated = []
        for it in orig_items:
            v = vig.get(it["item_id"], {})
            if v.get("etiqueta") not in ("MATCH", "NON_MATCH"):
                continue
            ea = extract_record_v1(it["a"].get("raw_name"), it["a"].get("brand"), it["a"].get("measurement_unit"), compiled)
            eb = extract_record_v1(it["b"].get("raw_name"), it["b"].get("brand"), it["b"].get("measurement_unit"), compiled)
            g = compare_extracted_v1(it["a"], ea, it["b"], eb, compiled)
            tfidf_v = float(r_v0[it["item_id"]]["tfidf"])
            annotated.append({
                **it,
                **g,
                "tfidf": tfidf_v,
                "tfidf_bin": tfidf_bin(tfidf_v),
                "etiqueta": v["etiqueta"],
            })
        div_rows[div] = annotated

    weights = fit_fs_v1(div_rows["entrenamiento"])

    # Fijar umbral bajo en calibración (pares sin conflicto crítico de Z3-Z6) para retener >= 95% de MATCH
    cal_no_veto = [
        r for r in div_rows["calibracion"]
        if r.get("zona") in ("Z3", "Z4", "Z5", "Z6")
        and "c" not in (r["g_marca"], r["g_contenido"], r["g_pack"], r["g_envase"], r["g_combo"], r["g_al_peso"])
    ]
    tmp_model = FSModel("tmp", "", bundle.version, weights, 0.0, 0.0, len(div_rows["entrenamiento"]))
    match_scores = sorted(tmp_model.score(r, r["tfidf"]) for r in cal_no_veto if r["etiqueta"] == "MATCH")
    non_match_scores = sorted(tmp_model.score(r, r["tfidf"]) for r in cal_no_veto if r["etiqueta"] == "NON_MATCH")

    if match_scores:
        # Percentil 5 de MATCH sin veto en calibración (retiene ~95% de MATCH en la cola)
        idx_low = max(0, int(0.05 * (len(match_scores) - 1)))
        umbral_bajo = round(max(0.0, match_scores[idx_low] - 0.25), 4)
    else:
        umbral_bajo = 0.0

    # Umbral alto informativo (donde precisión en calibración Z3-Z6 sin veto >= 98%, nunca activa N3 automáticamente)
    umbral_alto = umbral_bajo + 4.0
    all_cands = sorted({tmp_model.score(r, r["tfidf"]) for r in cal_no_veto})
    for t in all_cands:
        abv = [r for r in cal_no_veto if tmp_model.score(r, r["tfidf"]) >= t]
        if len(abv) >= 10:
            p = sum(1 for r in abv if r["etiqueta"] == "MATCH") / len(abv)
            if p >= 0.98:
                umbral_alto = round(t, 4)
                break

    payload = {
        "schema_version": 1,
        "semver": FS_MODEL_SEMVER,
        "rules_version": bundle.version,
        "trained_on": "entrenamiento",
        "calibrated_on": "calibracion",
        "n_train_pairs": len(div_rows["entrenamiento"]),
        "n_cal_no_veto": len(cal_no_veto),
        "umbral_abstencion_bajo": umbral_bajo,
        "umbral_alto_informativo": umbral_alto,
        "n3_auto_enabled": False,
        "weights": weights,
    }
    canon_bytes = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8")
    c_hash = hashlib.sha256(canon_bytes).hexdigest()
    payload["content_hash"] = c_hash
    payload["model_version"] = f"{FS_MODEL_SEMVER}+{c_hash[:12]}"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    return load_fs_model(out_path)


def load_fs_model(path: Path = DEFAULT_FS_WEIGHTS_PATH) -> FSModel:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return FSModel(
        model_version=str(data["model_version"]),
        content_hash=str(data["content_hash"]),
        rules_version=str(data["rules_version"]),
        weights=data["weights"],
        umbral_abstencion_bajo=float(data["umbral_abstencion_bajo"]),
        umbral_alto_informativo=float(data["umbral_alto_informativo"]),
        n_train_pairs=int(data["n_train_pairs"]),
    )


def _trigrams(text: str) -> Counter[str]:
    if not text:
        return Counter()
    if len(text) < 3:
        return Counter({text: 1})
    return Counter(text[i : i + 3] for i in range(len(text) - 2))


def _tfidf_cos(a_text: str, b_text: str, idf: dict[str, float]) -> float:
    ga = _trigrams(a_text)
    gb = _trigrams(b_text)
    if not ga or not gb:
        return 0.0
    common = set(ga.keys()) & set(gb.keys())
    if not common:
        return 0.0
    dot = sum((ga[g] * idf.get(g, 1.0)) * (gb[g] * idf.get(g, 1.0)) for g in common)
    na = math.sqrt(sum((c * idf.get(g, 1.0)) ** 2 for g, c in ga.items()))
    nb = math.sqrt(sum((c * idf.get(g, 1.0)) ** 2 for g, c in gb.items()))
    return (dot / (na * nb)) if (na > 0 and nb > 0) else 0.0


def measure_b4_b5_on_f3(
    repo: Path,
    model: FSModel | None = None,
    rules: RulesBundle | None = None,
    max_queries: int = 2000,
) -> dict[str, Any]:
    """Mide B4 (par verdadero en top-5 >= 95%) y B5 (recall sin código >= 50%) sobre F3
    (pares propios con mismo GTIN global entre tiendas distintas, ocultando el código al buscar).
    """
    repo = Path(repo).resolve()
    bundle = rules if rules is not None else load_rules()
    compiled = CompiledRules(bundle)
    fs = model if model is not None else load_fs_model()

    idf_path = repo / "tests" / "fixtures" / "matching" / "idf_v0.json"
    idf: dict[str, float] = json.loads(idf_path.read_text(encoding="utf-8")) if idf_path.exists() else {}

    prod_pqs = sorted((repo / "data" / "tablas" / "productos").glob("*.parquet"))
    precios_pqs = sorted((repo / "data" / "tablas" / "precios").glob("dt=*.parquet"))
    p_sql = ", ".join(f"'{p.as_posix()}'" for p in prod_pqs)
    pr_sql = f"'{precios_pqs[-1].as_posix()}'"

    con = duckdb.connect()
    try:
        df = con.sql(
            f"""
            WITH prods AS (
                SELECT retailer, sku_id, raw_name, brand, gtin, coalesce(gtin_interno, false) AS gtin_interno, measurement_unit
                FROM (
                    SELECT *, ROW_NUMBER() OVER (PARTITION BY retailer, sku_id ORDER BY last_seen DESC) AS rn
                    FROM read_parquet([{p_sql}], union_by_name=true)
                )
                WHERE rn = 1
            )
            SELECT p.retailer, p.sku_id, p.raw_name, p.brand, p.gtin, p.gtin_interno, p.measurement_unit
            FROM prods p
            JOIN read_parquet({pr_sql}) pr USING (retailer, sku_id)
            WHERE coalesce(pr.es_marketplace, false) = false
              AND p.retailer IN ('plazavea', 'metro', 'wong')
            ORDER BY p.retailer, p.sku_id
            """
        ).pl()
    finally:
        con.close()

    # Extraer v1 para todos los productos propios con precio del día
    prods = df.to_dicts()
    ext_map: dict[tuple[str, str], dict[str, Any]] = {}
    prod_map: dict[tuple[str, str], dict[str, Any]] = {}
    by_gtin: dict[str, list[tuple[str, str]]] = defaultdict(list)

    # Índices de blocking por tienda destino
    by_ret_brand: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    by_ret_tok: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)

    for p in prods:
        key = (p["retailer"], p["sku_id"])
        e = extract_record_v1(p.get("raw_name"), p.get("brand"), p.get("measurement_unit"), compiled)
        ext_map[key] = e
        prod_map[key] = p
        if p.get("gtin") and not p.get("gtin_interno"):
            by_gtin[str(p["gtin"])].append(key)
        ret = p["retailer"]
        if e.get("marca_norm"):
            by_ret_brand[(ret, e["marca_norm"])].append(key)
        if e.get("marca_madre") and e.get("marca_madre") != e.get("marca_norm"):
            by_ret_brand[(ret, e["marca_madre"])].append(key)
        for tok in e.get("core_tokens") or []:
            by_ret_tok[(ret, tok)].append(key)

    # Construir pares F3 (mismo GTIN global entre tiendas distintas, sin conflicto crítico -> verdad F3 limpia)
    f3_pairs: list[tuple[tuple[str, str], tuple[str, str]]] = []
    for gtin, keys in sorted(by_gtin.items()):
        # Elegir 1 SKU por tienda
        per_ret: dict[str, tuple[str, str]] = {}
        for k in keys:
            if k[0] not in per_ret:
                per_ret[k[0]] = k
        rets = sorted(per_ret.keys())
        for i in range(len(rets)):
            for j in range(i + 1, len(rets)):
                ka, kb = per_ret[rets[i]], per_ret[rets[j]]
                f3_pairs.append((ka, kb))

    # Muestreo determinista estratificado si supera max_queries
    total_f3 = len(f3_pairs)
    if max_queries and len(f3_pairs) > max_queries:
        step = len(f3_pairs) / max_queries
        sample_pairs = [f3_pairs[int(i * step)] for i in range(max_queries)]
    else:
        sample_pairs = f3_pairs

    n_eval = 0
    in_blocking = 0
    in_top1 = 0
    in_top5 = 0
    rec_n2 = 0
    rec_n2_or_fs_high = 0
    cand_counts: list[int] = []

    for ka, kb in sample_pairs:
        pa, pb = prod_map[ka], prod_map[kb]
        ea, eb = ext_map[ka], ext_map[kb]
        target_ret = kb[0]
        n_eval += 1

        # Buscar candidatos en target_ret SIN USAR GTIN (blocking léxico)
        cands: set[tuple[str, str]] = set()
        if ea.get("marca_norm"):
            cands.update(by_ret_brand.get((target_ret, ea["marca_norm"]), ()))
        if ea.get("marca_madre"):
            cands.update(by_ret_brand.get((target_ret, ea["marca_madre"]), ()))
        tok_hits: Counter[tuple[str, str]] = Counter()
        for tok in ea.get("core_tokens") or []:
            for ck in by_ret_tok.get((target_ret, tok), ()):
                tok_hits[ck] += 1
        for ck, cnt in tok_hits.items():
            if cnt >= 2:
                cands.add(ck)
            elif cnt == 1 and ea.get("contenido_estado") == "ok":
                ec = ext_map[ck]
                if (
                    ec.get("contenido_estado") == "ok"
                    and ec.get("contenido_unidad_base") == ea.get("contenido_unidad_base")
                    and ec.get("contenido_total") == ea.get("contenido_total")
                ):
                    cands.add(ck)

        cand_counts.append(len(cands))
        if kb not in cands:
            continue
        in_blocking += 1

        # Puntuar candidatos sin revelar GTIN
        side_a_nogtin = {**pa, "gtin": None, "gtin_interno": False}
        scored: list[tuple[float, float, tuple[str, str], bool]] = []
        for ck in cands:
            pc = prod_map[ck]
            ec = ext_map[ck]
            side_c_nogtin = {**pc, "gtin": None, "gtin_interno": False}
            g = compare_extracted_v1(side_a_nogtin, ea, side_c_nogtin, ec, compiled)
            tf = _tfidf_cos(ea["canon"], ec["canon"], idf)
            sc = fs.score(g, tfidf=tf)
            has_hard_c = "c" in (g["g_marca"], g["g_contenido"], g["g_pack"], g["g_envase"], g["g_combo"], g["g_al_peso"])
            is_n2 = (
                not has_hard_c
                and g["g_marca"] == "e"
                and g["g_contenido"] == "e"
                and g["g_pack"] == "e"
                and g["g_residuo"] == "e"
            )
            # Para ranking B4, penalizar conflictos duros para que no desplacen a los sin conflicto
            rank_sc = sc - (10.0 if has_hard_c else 0.0)
            scored.append((rank_sc, tf, ck, is_n2 and not has_hard_c, not has_hard_c and sc >= fs.umbral_alto_informativo))

        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        top_keys = [x[2] for x in scored[:5]]
        if top_keys and top_keys[0] == kb:
            in_top1 += 1
        if kb in top_keys:
            in_top5 += 1
        # B5: recuperado sin código por N2 o por FS alto sin conflicto (en top-1)
        for rank_sc, tf, ck, is_n2, is_fs_high in scored[:1]:
            if ck == kb:
                if is_n2:
                    rec_n2 += 1
                if is_n2 or is_fs_high:
                    rec_n2_or_fs_high += 1

    avg_cands = sum(cand_counts) / len(cand_counts) if cand_counts else 0.0
    p_top5 = in_top5 / n_eval if n_eval else 0.0
    p_b5 = rec_n2_or_fs_high / n_eval if n_eval else 0.0

    return {
        "model_version": fs.model_version,
        "rules_version": bundle.version,
        "f3_total_pairs": total_f3,
        "f3_evaluated": n_eval,
        "avg_candidates_per_query": round(avg_cands, 1),
        "blocking_recall": round(in_blocking / n_eval, 4) if n_eval else 0.0,
        "top1_recall": round(in_top1 / n_eval, 4) if n_eval else 0.0,
        "b4_top5_recall": round(p_top5, 4),
        "b4_verdict": "CUMPLE" if p_top5 >= 0.95 else "NO CUMPLE",
        "b5_n2_only_recall": round(rec_n2 / n_eval, 4) if n_eval else 0.0,
        "b5_n2_plus_fs_high_recall": round(p_b5, 4),
        "b5_verdict": "CUMPLE" if p_b5 >= 0.50 else "NO CUMPLE",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Entrena/evalúa Fellegi-Sunter v1 y mide B4/B5 sobre F3.")
    parser.add_argument("--repo", default=".", help="Raíz del repositorio")
    parser.add_argument("--train", action="store_true", help="Entrenar y congelar config/matching/fs_weights_v1.json")
    parser.add_argument("--measure-b4-b5", action="store_true", help="Medir B4 y B5 sobre F3 del catálogo real")
    parser.add_argument("--max-queries", type=int, default=2000, help="Número de pares F3 a evaluar")
    args = parser.parse_args(argv)

    repo = Path(args.repo).resolve()
    model = None
    if args.train:
        model = train_and_save_fs_model(
            repo / "tests" / "fixtures" / "matching",
            out_path=repo / "config" / "matching" / "fs_weights_v1.json",
        )
        print(
            f"Modelo FS congelado: {model.model_version} (n_train={model.n_train_pairs}, "
            f"umbral_bajo={model.umbral_abstencion_bajo}, umbral_alto_info={model.umbral_alto_informativo})"
        )

    if args.measure_b4_b5:
        res = measure_b4_b5_on_f3(repo, model=model, max_queries=args.max_queries)
        print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
