"""Evaluador del conjunto de referencia y métricas de línea base."""

from __future__ import annotations

import argparse
import json
import math
import resource
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from scripts.matching import load_rules
from scripts.matching.comparador import compare_extracted_v1, decide_v1
from scripts.matching.extractor import CompiledRules, extract_record_v1
from scripts.referencia.baseline_v0 import BASELINE_VERSION, load_day, extract_v0, FACT, macro_categoria
from scripts.referencia.consolidar import etiquetas_vigentes
from scripts.referencia.estadistica import (
    wilson,
    weighted_proportion,
    cohen_kappa,
    auc,
    precision_verdict,
)
from scripts.referencia.etiquetar import load_labels, strip_accents
from scripts.referencia.muestreo import (
    compute_file_sha256,
)
from scripts.referencia.universo import load_features, score_pairs, build_universe

LIMA_TZ = timezone(timedelta(hours=-5))


def decide_v0(row: dict[str, Any]) -> str:
    """Devuelve 'N1', 'N2', 'veto', 'abstencion' o 'no_match'."""
    zona = row.get("zona")
    cc = row.get("comparte_codigo")

    if zona == "Z1":
        return "N1"
    if zona == "Z3":
        return "N2"

    # veto: algún candado en 'c' y sin código común
    candados = [row.get("g_marca"), row.get("g_contenido"), row.get("g_pack"), row.get("g_envase")]
    if not cc and "c" in candados:
        return "veto"

    if zona in ("Z2", "Z4"):
        return "abstencion"
    return "no_match"


def tfidf_bin(val: float | None) -> str:
    v = float(val or 0.0)
    if v < 0.4:
        return "<0.4"
    if v < 0.6:
        return "0.4"
    if v < 0.8:
        return "0.6"
    if v < 0.9:
        return "0.8"
    return "0.9"


FS_ATTRS = ("g_marca", "g_contenido", "g_pack", "g_nucleo", "g_envase", "g_cabeza", "tfidf_bin")

DIV_RATIO_BY_ZONE: dict[str, dict[str, float]] = {
    "Z1": {"entrenamiento": 0.25, "calibracion": 0.10, "test": 0.65},
    "Z3": {"entrenamiento": 0.25, "calibracion": 0.10, "test": 0.65},
    "Z2": {"entrenamiento": 0.40, "calibracion": 0.30, "test": 0.30},
    "Z4": {"entrenamiento": 0.40, "calibracion": 0.30, "test": 0.30},
    "Z5": {"entrenamiento": 0.40, "calibracion": 0.30, "test": 0.30},
    "Z6": {"entrenamiento": 0.40, "calibracion": 0.30, "test": 0.30},
}


def pair_weight(row: dict[str, Any], division: str | None = None, adjust_division: bool = False) -> float:
    """Peso de inclusión 1/pi; si adjust_division=True, corrige por r(zona, division)."""
    pi = float(row.get("pi") or 1.0)
    if pi <= 0:
        pi = 1.0
    if adjust_division:
        div = division or row.get("division") or "entrenamiento"
        z = str(row.get("zona") or "")
        r = DIV_RATIO_BY_ZONE.get(z, {}).get(str(div), 1.0)
        if r > 0:
            pi = pi * r
    return 1.0 / pi


def fit_fs(rows: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Estima pesos de Fellegi-Sunter solo con pares originales de entrenamiento sin UNCERTAIN.

    Cada clase (MATCH y NON_MATCH) normaliza sus pesos a suma igual al número de ejemplos de
    su clase (media 1 dentro de cada clase), evitando que una zona de peso extremo (como Z6)
    vuelva asimétrico el suavizado de Laplace (+0.5) e invierta los signos.
    """
    train_rows = [
        r for r in rows
        if not r.get("rep_of") and r.get("etiqueta") in ("MATCH", "NON_MATCH")
    ]
    if not train_rows:
        return {}

    # Normalizar pesos a media 1 DENTRO de cada clase, con tope moderado (winsorize p95 / 20x mediana)
    # para que un solo par de Z6 no acapare >80% de la masa de MATCH.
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
        for r, w in zip(cls_rows, capped, strict=True):
            rc = dict(r)
            if "tfidf_bin" not in rc:
                rc["tfidf_bin"] = tfidf_bin(rc.get("tfidf"))
            annotated.append((rc, w / mean_c if mean_c > 0 else 1.0))

    w_match_total = sum(w for rc, w in annotated if rc["etiqueta"] == "MATCH")
    w_non_match_total = sum(w for rc, w in annotated if rc["etiqueta"] == "NON_MATCH")

    weights: dict[str, dict[str, float]] = {}

    for attr in FS_ATTRS:
        levels = sorted(set(str(rc.get(attr)) for rc, _ in annotated if rc.get(attr) is not None))
        L = len(levels) or 1
        weights[attr] = {}
        for lvl in levels:
            w_m_l = sum(w for rc, w in annotated if rc["etiqueta"] == "MATCH" and str(rc.get(attr)) == lvl)
            w_u_l = sum(w for rc, w in annotated if rc["etiqueta"] == "NON_MATCH" and str(rc.get(attr)) == lvl)
            m_l = (w_m_l + 0.5) / (w_match_total + 0.5 * L) if w_match_total > 0 else (1.0 / L)
            u_l = (w_u_l + 0.5) / (w_non_match_total + 0.5 * L) if w_non_match_total > 0 else (1.0 / L)
            weights[attr][lvl] = round(math.log2(m_l / u_l), 6)

    return weights


def score_fs_row(row: dict[str, Any], weights: dict[str, dict[str, float]]) -> float:
    total = 0.0
    t_bin = row.get("tfidf_bin") or tfidf_bin(row.get("tfidf"))
    for attr in FS_ATTRS:
        val = t_bin if attr == "tfidf_bin" else row.get(attr)
        if val is not None and attr in weights:
            total += weights[attr].get(str(val), 0.0)
    return round(total, 6)


def verify_fixtures_integrity(fixtures: Path) -> None:
    """Verifica que los hashes de sello.json coincidan con los archivos en disco."""
    sello_p = fixtures / "sello.json"
    if not sello_p.exists():
        raise SystemExit("Error: sello.json no existe.")

    with sello_p.open("r", encoding="utf-8") as f:
        sello = json.load(f)

    for fn, expected_hash in sello.get("archivos", {}).items():
        fp = fixtures / fn
        if not fp.exists():
            raise SystemExit(f"Error: Archivo {fn} no existe.")
        actual_hash = compute_file_sha256(fp)
        if actual_hash != expected_hash:
            raise SystemExit(f"Error: Hash de {fn} no coincide con sello.json.")


def rasgos_de_pares(fixtures: Path, items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Recalcula desde el texto g_*, tfidf, jw, jac, comparte_codigo, en_blocking y zona."""
    if not items:
        return {}

    idf_path = fixtures / "idf_v0.json"
    idf: dict[str, float] = {}
    if idf_path.exists():
        idf = json.loads(idf_path.read_text(encoding="utf-8"))

    # Recolectar SKU únicos por (retailer, sku_id)
    sku_map: dict[tuple[str, str], dict[str, Any]] = {}
    for it in items:
        for side_key in ("a", "b"):
            side = it[side_key]
            key = (str(side["retailer"]), str(side["sku_id"]))
            if key not in sku_map:
                sku_map[key] = {
                    "retailer": str(side["retailer"]),
                    "sku_id": str(side["sku_id"]),
                    "mkt": bool(side.get("mkt", False)),
                    "departamento": side.get("departamento"),
                    "raw_name": side.get("raw_name") or "",
                    "brand": side.get("brand"),
                    "category_path": side.get("category_path"),
                    "gtin": side.get("gtin"),
                    "gtin_interno": bool(side.get("gtin_interno", False)),
                    "measurement_unit": side.get("measurement_unit"),
                    "product_url": side.get("product_url"),
                    "macro": macro_categoria(side.get("departamento")),
                }

    schema_overrides = {
        "retailer": pl.String,
        "sku_id": pl.String,
        "mkt": pl.Boolean,
        "departamento": pl.String,
        "raw_name": pl.String,
        "brand": pl.String,
        "category_path": pl.String,
        "gtin": pl.String,
        "gtin_interno": pl.Boolean,
        "measurement_unit": pl.String,
        "product_url": pl.String,
        "macro": pl.String,
    }
    df_skus = pl.DataFrame(list(sku_map.values()), schema=schema_overrides)
    feats = extract_v0(df_skus.lazy()).collect()

    con = duckdb.connect()
    load_features(con, feats)

    # Crear idf_tbl que score_pairs necesita
    if idf:
        df_idf = pl.DataFrame(
            [{"gram": str(g), "w": float(w)} for g, w in idf.items()],
            schema={"gram": pl.String, "w": pl.Float64},
        )
        con.register("idf_view", df_idf)
        con.execute("create or replace table idf_tbl as select gram, w from idf_view")
        con.unregister("idf_view")
    else:
        con.execute("create or replace table idf_tbl (gram varchar, w double)")

    # Mapear (retailer, sku_id) -> id en tabla f
    id_rows = con.sql("select retailer, sku_id, id from f").fetchall()
    sku_to_fid: dict[tuple[str, str], int] = {(str(r), str(s)): int(fid) for r, s, fid in id_rows}

    pair_rows = []
    for it in items:
        aid = sku_to_fid[(str(it["a"]["retailer"]), str(it["a"]["sku_id"]))]
        bid = sku_to_fid[(str(it["b"]["retailer"]), str(it["b"]["sku_id"]))]
        pair_rows.append({"a_id": aid, "b_id": bid})

    df_pairs = pl.DataFrame(pair_rows, schema={"a_id": pl.Int64, "b_id": pl.Int64}).unique()
    con.register("pairs_view", df_pairs)
    con.execute("create or replace table eval_pairs as select a_id, b_id from pairs_view")
    con.unregister("pairs_view")

    score_pairs(con, "eval_pairs", idf)

    cols = [
        "a_id",
        "b_id",
        "g_marca",
        "g_contenido",
        "g_pack",
        "g_nucleo",
        "g_envase",
        "g_cabeza",
        "tfidf",
        "jw",
        "jac",
        "comparte_codigo",
        "en_blocking",
        "zona",
    ]
    scored_rows = con.sql(f"select {', '.join(cols)} from eval_pairs_s").fetchall()
    scored_by_ab: dict[tuple[int, int], dict[str, Any]] = {}
    for row in scored_rows:
        ab = (int(row[0]), int(row[1]))
        scored_by_ab[ab] = {
            "g_marca": row[2],
            "g_contenido": row[3],
            "g_pack": row[4],
            "g_nucleo": row[5],
            "g_envase": row[6],
            "g_cabeza": row[7],
            "tfidf": float(row[8]),
            "jw": float(row[9]),
            "jac": float(row[10]),
            "comparte_codigo": bool(row[11]),
            "en_blocking": bool(row[12]),
            "zona": row[13],
        }

    out: dict[str, dict[str, Any]] = {}
    for it in items:
        aid = sku_to_fid[(str(it["a"]["retailer"]), str(it["a"]["sku_id"]))]
        bid = sku_to_fid[(str(it["b"]["retailer"]), str(it["b"]["sku_id"]))]
        out[it["item_id"]] = dict(scored_by_ab[(aid, bid)])
    return out


def _load_all_pairs_and_verify_zones(fixtures: Path) -> tuple[dict[str, list[dict[str, Any]]], dict[str, dict[str, Any]]]:
    """Carga todos los pares de las 3 divisiones, recalcula rasgos y aborta si alguna zona difiere."""
    by_div: dict[str, list[dict[str, Any]]] = {}
    all_items: list[dict[str, Any]] = []
    for d in ("entrenamiento", "calibracion", "test"):
        pf = fixtures / f"pares_{d}.jsonl"
        div_items: list[dict[str, Any]] = []
        if pf.exists():
            with pf.open("r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        it = json.loads(line)
                        div_items.append(it)
                        all_items.append(it)
        by_div[d] = div_items

    rasgos = rasgos_de_pares(fixtures, all_items)
    mismatches: Counter[tuple[str, str]] = Counter()
    for it in all_items:
        iid = it["item_id"]
        z_saved = it.get("zona")
        z_calc = rasgos[iid]["zona"]
        if z_saved != z_calc:
            mismatches[(str(z_saved), str(z_calc))] += 1

    if mismatches:
        total_m = sum(mismatches.values())
        detail = ", ".join(f"{zs}->{zc}: {cnt}" for (zs, zc), cnt in sorted(mismatches.items()))
        raise SystemExit(f"Error: Zona recalculada difiere de la guardada en {total_m} pares ({detail}).")

    for d_items in by_div.values():
        for it in d_items:
            r = rasgos[it["item_id"]]
            for k, v in r.items():
                if k != "zona":
                    it[k] = v

    return by_div, rasgos


def verificar(fixtures: Path) -> dict[str, Any]:
    """Ejecuta todas las comprobaciones previas sin calcular métricas de precisión ni escribir nada."""
    verify_fixtures_integrity(fixtures)
    verify_unknown_label_ids(fixtures)

    all_items: list[dict[str, Any]] = []
    pairs_by_div: dict[str, list[dict[str, Any]]] = {}
    names_by_div: dict[str, list[dict[str, Any]]] = {}
    for d in ("entrenamiento", "calibracion", "test"):
        pf = fixtures / f"pares_{d}.jsonl"
        p_list: list[dict[str, Any]] = []
        if pf.exists():
            with pf.open("r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        it = json.loads(line)
                        p_list.append(it)
                        all_items.append(it)
        pairs_by_div[d] = p_list

        nf = fixtures / f"nombres_{d}.jsonl"
        n_list: list[dict[str, Any]] = []
        if nf.exists():
            with nf.open("r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        n_list.append(json.loads(line))
        names_by_div[d] = n_list

    rasgos = rasgos_de_pares(fixtures, all_items)
    iguales = 0
    distintas = 0
    mismatches: Counter[tuple[str, str]] = Counter()
    for it in all_items:
        z_s = it.get("zona")
        z_c = rasgos[it["item_id"]]["zona"]
        if z_s == z_c:
            iguales += 1
        else:
            distintas += 1
            mismatches[(str(z_s), str(z_c))] += 1

    if distintas > 0:
        detail = ", ".join(f"{zs}->{zc}: {cnt}" for (zs, zc), cnt in sorted(mismatches.items()))
        raise SystemExit(f"Error: zonas: {iguales} iguales, {distintas} distintas ({detail})")

    vig = etiquetas_vigentes(fixtures)
    labels_nom = load_labels(fixtures / "etiquetas_nombres.jsonl")

    pendientes_por_div: dict[str, dict[str, int]] = {}
    nombres_por_div: dict[str, dict[str, int]] = {}
    for d in ("entrenamiento", "calibracion", "test"):
        falta = 0
        desac = 0
        for p in pairs_by_div[d]:
            v = vig.get(p["item_id"], {})
            if v.get("fuente") == "pendiente" or v.get("etiqueta") is None:
                if v.get("motivo_pendiente") == "desacuerdo":
                    desac += 1
                else:
                    falta += 1
        pendientes_por_div[d] = {"total": falta + desac, "falta_respuesta": falta, "desacuerdo": desac}

        n_tot = len(names_by_div[d])
        n_etq = sum(1 for n in names_by_div[d] if n["item_id"] in labels_nom)
        nombres_por_div[d] = {"etiquetados": n_etq, "total": n_tot}

    print("sello: OK")
    print("ids desconocidos: 0")
    print(f"zonas: {iguales} iguales, {distintas} distintas")
    for d in ("entrenamiento", "calibracion", "test"):
        pd = pendientes_por_div[d]
        print(f"pares pendientes {d}: {pd['total']} (falta_respuesta: {pd['falta_respuesta']}, desacuerdo: {pd['desacuerdo']})")
    for d in ("entrenamiento", "calibracion", "test"):
        nd = nombres_por_div[d]
        print(f"nombres etiquetados {d}: {nd['etiquetados']}/{nd['total']}")

    return {
        "sello": "OK",
        "ids_desconocidos": 0,
        "zonas": {"iguales": iguales, "distintas": distintas},
        "pares_pendientes": pendientes_por_div,
        "nombres_etiquetados": nombres_por_div,
    }


PAIR_LABEL_FILES = (
    "etiquetas_pares.jsonl",
    "etiquetas_pares_revision.jsonl",
    "etiquetas_pares_tercera.jsonl",
    "etiquetas_pares_adjudicacion.jsonl",
)
NAME_LABEL_FILES = ("etiquetas_nombres.jsonl",)
TEST_HASH_FILES = (
    "etiquetas_pares.jsonl",
    "etiquetas_pares_revision.jsonl",
    "etiquetas_pares_tercera.jsonl",
    "etiquetas_pares_adjudicacion.jsonl",
    "etiquetas_nombres.jsonl",
    "revision_pares.json",
    "tercera_pares.json",
)


def _norm_brand_key(val: str | None) -> str | None:
    if val is None:
        return None
    import re
    s = strip_accents(val.lower())
    s = re.sub(r"(\d)[.,](\d)", r"\1_\2", s)
    s = re.sub(r"[^a-z0-9_]+", " ", s)
    s = s.replace("_", ".")
    s = re.sub(r"\s+", "", s).strip()
    return s or None


def _norm_content_total(rec: dict[str, Any]) -> tuple[float | None, str | None]:
    val = rec.get("contenido_valor")
    unit = rec.get("contenido_unidad")
    if val is None or unit is None:
        return None, None
    u_clean = strip_accents(str(unit).lower().strip())
    if u_clean not in FACT:
        base_u, factor = u_clean, 1.0
    else:
        base_u, factor = FACT[u_clean]
    total = float(val) * factor
    if rec.get("contenido_es") in ("c", "cada", "unidad") and rec.get("unidades") is not None:
        total *= float(rec["unidades"])
    return round(total, 3), base_u


def verify_unknown_label_ids(fixtures: Path) -> None:
    """Revisa cada item_id de los cinco archivos de etiquetas de la referencia."""
    all_valid_p_ids: set[str] = set()
    all_valid_n_ids: set[str] = set()
    for d in ("entrenamiento", "calibracion", "test"):
        pf = fixtures / f"pares_{d}.jsonl"
        if pf.exists():
            with pf.open("r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        all_valid_p_ids.add(json.loads(line)["item_id"])
        nf = fixtures / f"nombres_{d}.jsonl"
        if nf.exists():
            with nf.open("r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        all_valid_n_ids.add(json.loads(line)["item_id"])

    for fn in PAIR_LABEL_FILES:
        fp = fixtures / fn
        if not fp.exists():
            continue
        with fp.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    iid = rec.get("item_id")
                    if iid and iid not in all_valid_p_ids:
                        raise SystemExit(f"Error: Etiqueta con item_id desconocido en {fn}: '{iid}'")

    for fn in NAME_LABEL_FILES:
        fp = fixtures / fn
        if not fp.exists():
            continue
        with fp.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    iid = rec.get("item_id")
                    if iid and iid not in all_valid_n_ids:
                        raise SystemExit(f"Error: Etiqueta con item_id desconocido en {fn}: '{iid}'")


def compute_blind_consistency(fixtures: Path) -> dict[str, Any]:
    """Consistencia a ciegas sobre todas las divisiones (primera pasada para pares)."""
    all_pairs: list[dict[str, Any]] = []
    all_names: list[dict[str, Any]] = []
    for d in ("entrenamiento", "calibracion", "test"):
        pf = fixtures / f"pares_{d}.jsonl"
        if pf.exists():
            with pf.open("r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        all_pairs.append(json.loads(line))
        nf = fixtures / f"nombres_{d}.jsonl"
        if nf.exists():
            with nf.open("r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        all_names.append(json.loads(line))

    labels_pri = load_labels(fixtures / "etiquetas_pares.jsonl")
    labels_rev = load_labels(fixtures / "etiquetas_pares_revision.jsonl")
    labels_ter = load_labels(fixtures / "etiquetas_pares_tercera.jsonl")
    labels_nom = load_labels(fixtures / "etiquetas_nombres.jsonl")

    # 1. Pares: repeticiones vs original solo con primera pasada
    rep_pairs = [p for p in all_pairs if p.get("rep_of")]
    rep_etq: list[str] = []
    orig_etq: list[str] = []
    for r in rep_pairs:
        rid = r["item_id"]
        oid = r["rep_of"]
        if rid in labels_pri and oid in labels_pri:
            e_r = labels_pri[rid].get("etiqueta")
            e_o = labels_pri[oid].get("etiqueta")
            if e_r and e_o:
                rep_etq.append(e_r)
                orig_etq.append(e_o)

    n_rep_p = len(rep_etq)
    matches_rep_p = sum(1 for a, b in zip(rep_etq, orig_etq, strict=True) if a == b)
    acuerdo_p = matches_rep_p / n_rep_p if n_rep_p else 1.0
    lo_p, hi_p = wilson(matches_rep_p, n_rep_p)
    kappa_p = cohen_kappa(rep_etq, orig_etq) if n_rep_p else 1.0

    # 2. Entre pasadas
    entre_pasadas: dict[str, Any] = {}
    rev_path = fixtures / "revision_pares.json"
    rev_ids: list[str] = []
    if rev_path.exists():
        rev_data = json.loads(rev_path.read_text(encoding="utf-8"))
        rev_ids = [it["item_id"] for it in rev_data.get("items", [])]
    else:
        rev_ids = list(labels_rev.keys())

    p_to_r_total = 0
    p_to_r_changed = 0
    for iid in rev_ids:
        if iid in labels_pri and iid in labels_rev:
            p_to_r_total += 1
            if labels_pri[iid].get("etiqueta") != labels_rev[iid].get("etiqueta"):
                p_to_r_changed += 1
    lo_pr, hi_pr = wilson(p_to_r_changed, p_to_r_total)
    entre_pasadas["primera_a_revision"] = {
        "n": p_to_r_total,
        "cambios": p_to_r_changed,
        "proporcion": p_to_r_changed / p_to_r_total if p_to_r_total else 0.0,
        "wilson_95": [lo_pr, hi_pr],
    }

    ter_path = fixtures / "tercera_pares.json"
    ter_ids: list[str] = []
    if ter_path.exists():
        ter_data = json.loads(ter_path.read_text(encoding="utf-8"))
        ter_ids = [it["item_id"] for it in ter_data.get("items", [])]
    else:
        ter_ids = list(labels_ter.keys())

    r_to_t_total = 0
    r_to_t_changed = 0
    for iid in ter_ids:
        if iid in labels_rev and iid in labels_ter:
            r_to_t_total += 1
            if labels_rev[iid].get("etiqueta") != labels_ter[iid].get("etiqueta"):
                r_to_t_changed += 1
    lo_rt, hi_rt = wilson(r_to_t_changed, r_to_t_total)
    entre_pasadas["revision_a_tercera"] = {
        "n": r_to_t_total,
        "cambios": r_to_t_changed,
        "proporcion": r_to_t_changed / r_to_t_total if r_to_t_total else 0.0,
        "wilson_95": [lo_rt, hi_rt],
    }

    # 3. Nombres: en las 20 repeticiones, acuerdo por campo
    rep_names = [n for n in all_names if n.get("rep_of")]
    campos_nom = ("marca", "unidades", "contenido", "combo", "al_peso")
    acuerdo_campos: dict[str, Any] = {}
    n_rep_n_evaluados = 0
    hits_by_field: dict[str, int] = {c: 0 for c in campos_nom}
    for r in rep_names:
        rid = r["item_id"]
        oid = r["rep_of"]
        if rid in labels_nom and oid in labels_nom:
            n_rep_n_evaluados += 1
            lr = labels_nom[rid]
            lo = labels_nom[oid]
            if _norm_brand_key(lr.get("marca")) == _norm_brand_key(lo.get("marca")):
                hits_by_field["marca"] += 1
            if lr.get("unidades") == lo.get("unidades"):
                hits_by_field["unidades"] += 1
            tot_r, u_r = _norm_content_total(lr)
            tot_o, u_o = _norm_content_total(lo)
            if tot_r is None and tot_o is None and u_r is None and u_o is None:
                hits_by_field["contenido"] += 1
            elif (
                tot_r is not None
                and tot_o is not None
                and u_r == u_o
                and abs(tot_r - tot_o) <= 0.001 * max(abs(tot_r), abs(tot_o), 1.0)
            ):
                hits_by_field["contenido"] += 1
            if lr.get("combo") == lo.get("combo"):
                hits_by_field["combo"] += 1
            if lr.get("al_peso") == lo.get("al_peso"):
                hits_by_field["al_peso"] += 1

    for c in campos_nom:
        k = hits_by_field[c]
        lo_c, hi_c = wilson(k, n_rep_n_evaluados)
        acuerdo_campos[c] = {
            "n": n_rep_n_evaluados,
            "aciertos": k,
            "acuerdo": k / n_rep_n_evaluados if n_rep_n_evaluados else 0.0,
            "wilson_95": [lo_c, hi_c],
        }

    return {
        "n_repeticiones": n_rep_p,
        "kappa": kappa_p,
        "pares": {
            "n_repeticiones": n_rep_p,
            "aciertos": matches_rep_p,
            "acuerdo": acuerdo_p,
            "wilson_95": [lo_p, hi_p],
            "kappa": kappa_p,
        },
        "entre_pasadas": entre_pasadas,
        "nombres": {
            "n_repeticiones": n_rep_n_evaluados,
            "por_campo": acuerdo_campos,
        },
    }


def _precision_block(
    pairs_subset: list[dict[str, Any]],
    exclude_uncertain: bool = False,
    division: str | None = None,
    adjust_division: bool = False,
) -> dict[str, Any]:
    filtered = [
        p for p in pairs_subset
        if p.get("etiqueta") != "SIN_ETIQUETA"
        and (not exclude_uncertain or p.get("etiqueta") != "UNCERTAIN")
    ]
    n = len(filtered)
    hits = [p["etiqueta"] == "MATCH" for p in filtered]
    k_ok_raw = sum(1 for h in hits if h)
    errores_raw = n - k_ok_raw
    p_raw = (k_ok_raw / n) if n > 0 else 0.0
    lo_raw, hi_raw = wilson(k_ok_raw, n)

    weights = [pair_weight(p, division=division, adjust_division=adjust_division) for p in filtered]
    p_w, n_eff = weighted_proportion(hits, weights)
    k_ok_eff = p_w * n_eff
    lo_w, hi_w = wilson(k_ok_eff, n_eff)
    verdict = precision_verdict(k_ok_eff, n_eff)

    return {
        "sin_pesos": {
            "n": n,
            "aciertos": k_ok_raw,
            "errores": errores_raw,
            "p": p_raw,
            "wilson_95": [lo_raw, hi_raw],
        },
        "ponderada": {
            "n_evaluados": n,
            "n_efectivo": n_eff,
            "p": p_w,
            "wilson_95": [lo_w, hi_w],
            "veredicto": verdict,
        },
    }


def evaluar_f1(
    names: list[dict[str, Any]],
    labels_nombres: dict[str, dict[str, Any]],
    motor: str = "v0",
) -> dict[str, Any]:
    """Evalúa F1 (extracción de nombres) con el registro de la guía 6, excluyendo repeticiones."""
    orig_names = [n for n in names if not n.get("rep_of")]
    labeled_items = [n for n in orig_names if n["item_id"] in labels_nombres]
    if not labeled_items:
        empty_attr = {
            "n": 0,
            "aciertos": 0,
            "errores": 0,
            "acierto": {"p": 0.0, "wilson_95": [0.0, 1.0]},
            "cobertura": {"n_conocidos": 0, "afirmados": 0, "p": 0.0, "wilson_95": [0.0, 1.0]},
            "afirmado_incorrecto": {"n": 0, "n_afirmados": 0, "incorrectos": 0, "p": 0.0, "p_sobre_afirmados": 0.0, "wilson_95": [0.0, 1.0]},
            "umbral_b1": 0.98,
            "veredicto": "EVIDENCIA INSUFICIENTE",
        }
        return {
            "n_etiquetados": 0,
            "n_total": len(orig_names),
            "por_atributo": {
                "marca": dict(empty_attr, umbral_b1=0.98),
                "unidades": dict(empty_attr, umbral_b1=0.97),
                "contenido_total": dict(empty_attr, umbral_b1=0.98),
                "unidad_medida": dict(empty_attr, umbral_b1=0.98),
                "presentacion": {
                    "estado": "no medido: la etiqueta no la pone el propietario",
                    "umbral_b1": 0.95,
                    "veredicto": "EVIDENCIA INSUFICIENTE",
                },
            },
            "por_tienda": {},
            "distribucion_combo": {"true": 0, "false": 0},
            "distribucion_al_peso": {"true": 0, "false": 0, "null": 0},
        }

    ext_by_id: dict[str, dict[str, Any]] = {}
    if motor == "v1":
        compiled = CompiledRules(load_rules())
        for n in labeled_items:
            pr = n.get("producto", {})
            ext_by_id[n["item_id"]] = extract_record_v1(
                pr.get("raw_name"), pr.get("brand"), pr.get("measurement_unit"), compiled
            )
    else:
        schema_overrides = {
            "item_id": pl.String,
            "retailer": pl.String,
            "sku_id": pl.String,
            "mkt": pl.Boolean,
            "departamento": pl.String,
            "raw_name": pl.String,
            "brand": pl.String,
            "category_path": pl.String,
            "gtin": pl.String,
            "gtin_interno": pl.Boolean,
            "measurement_unit": pl.String,
            "product_url": pl.String,
        }
        prod_rows = []
        for n in labeled_items:
            pr = n.get("producto", {})
            prod_rows.append({
                "item_id": str(n["item_id"]),
                "retailer": str(pr.get("retailer") or n.get("tienda") or ""),
                "sku_id": str(pr.get("sku_id") or n["item_id"]),
                "mkt": bool(pr.get("mkt", False)),
                "departamento": pr.get("departamento"),
                "raw_name": pr.get("raw_name") or "",
                "brand": pr.get("brand"),
                "category_path": pr.get("category_path"),
                "gtin": pr.get("gtin"),
                "gtin_interno": bool(pr.get("gtin_interno", False)),
                "measurement_unit": pr.get("measurement_unit"),
                "product_url": pr.get("product_url"),
            })

        df_extracted = extract_v0(pl.DataFrame(prod_rows, schema=schema_overrides).lazy()).collect()
        ext_by_id = {row["item_id"]: row for row in df_extracted.to_dicts()}

    dist_combo = {"true": 0, "false": 0}
    dist_peso = {"true": 0, "false": 0, "null": 0}

    # Evaluar cada ítem para cada atributo elegible
    # Tuplas: (item_id, tienda, lbl_known: bool, v0_known: bool, is_equal: bool)
    eval_records: dict[str, list[tuple[str, str, bool, bool, bool]]] = {
        "marca": [],
        "unidades": [],
        "contenido_total": [],
        "unidad_medida": [],
    }

    for n in labeled_items:
        iid = n["item_id"]
        tienda = str(n.get("tienda") or n.get("producto", {}).get("retailer") or "desconocida")
        lbl = labels_nombres[iid]
        ext = ext_by_id[iid]

        is_combo = bool(lbl.get("combo") is True)
        is_peso = bool(lbl.get("al_peso") is True)

        if is_combo:
            dist_combo["true"] += 1
        else:
            dist_combo["false"] += 1

        if lbl.get("al_peso") is True:
            dist_peso["true"] += 1
        elif lbl.get("al_peso") is False:
            dist_peso["false"] += 1
        else:
            dist_peso["null"] += 1

        # 1. Marca: aplica a todos (incluidos combos y al peso)
        lbl_brand = _norm_brand_key(lbl.get("marca"))
        if motor == "v1":
            if lbl_brand in compiled.marcas_genericas:
                lbl_brand = None
            elif lbl_brand is not None:
                lbl_brand = compiled.marcas_alias.get(lbl_brand, lbl_brand)
            v0_brand = ext.get("marca_norm")
        else:
            v0_brand = ext.get("brand_key") or None
            if v0_brand == "":
                v0_brand = None
        eq_brand = (lbl_brand == v0_brand)
        eval_records["marca"].append((iid, tienda, lbl_brand is not None, v0_brand is not None, eq_brand))

        # Exclusiones: combos solo cuentan para marca; productos al peso solo para marca
        if is_combo or is_peso:
            continue

        # 2. Unidades
        lbl_unid = lbl.get("unidades")
        if motor == "v1":
            v0_unid = ext.get("unidades") if ext.get("unidades_estado") == "ok" else None
        else:
            if ext.get("c_qty") is not None:
                v0_unid = ext.get("n_pack")
            else:
                v0_unid = ext.get("piezas") if ext.get("piezas") is not None else ext.get("n_pack")
        eq_unid = (lbl_unid == v0_unid)
        eval_records["unidades"].append((iid, tienda, lbl_unid is not None, v0_unid is not None, eq_unid))

        # 3. Contenido total y 4. Unidad de medida
        lbl_tot, lbl_unit = _norm_content_total(lbl)
        if motor == "v1":
            v0_tot = ext.get("contenido_total") if ext.get("contenido_estado") == "ok" else None
            v0_c_unit = ext.get("contenido_unidad_base") if ext.get("contenido_estado") == "ok" else None
        else:
            v0_c_qty = ext.get("c_qty")
            v0_n_pack = ext.get("n_pack")
            v0_c_unit = ext.get("c_unit")
            if v0_c_qty is not None:
                mult_pack = float(v0_n_pack) if v0_n_pack is not None else 1.0
                v0_tot = round(float(v0_c_qty) * mult_pack, 3)
            else:
                v0_tot = None

        if lbl_tot is None and v0_tot is None:
            eq_tot = True
        elif lbl_tot is not None and v0_tot is not None:
            eq_tot = abs(lbl_tot - v0_tot) <= 0.001 * max(abs(lbl_tot), abs(v0_tot), 1.0)
        else:
            eq_tot = False

        eval_records["contenido_total"].append((iid, tienda, lbl_tot is not None, v0_tot is not None, eq_tot))

        eq_unit = (lbl_unit == v0_c_unit)
        eval_records["unidad_medida"].append((iid, tienda, lbl_unit is not None, v0_c_unit is not None, eq_unit))

    thresholds = {
        "marca": 0.98,
        "unidades": 0.97,
        "contenido_total": 0.98,
        "unidad_medida": 0.98,
    }

    def summarize_records(recs: list[tuple[str, str, bool, bool, bool]], umbral: float) -> dict[str, Any]:
        n = len(recs)
        aciertos = sum(1 for _, _, _, _, eq in recs if eq)
        errores = n - aciertos
        p_ac = (aciertos / n) if n > 0 else 0.0
        lo_ac, hi_ac = wilson(aciertos, n)

        conocidos = [r for r in recs if r[2]]
        n_con = len(conocidos)
        afirmados_en_con = sum(1 for _, _, _, v0_k, _ in conocidos if v0_k)
        p_cob = (afirmados_en_con / n_con) if n_con > 0 else 0.0
        lo_cob, hi_cob = wilson(afirmados_en_con, n_con)

        # afirmado incorrecto: la v0 afirma algo distinto de la etiqueta, o afirma algo cuando la etiqueta es desconocida
        n_afirmados = sum(1 for _, _, _, v0_k, _ in recs if v0_k)
        afirmados_incorrectos = sum(1 for _, _, _, v0_k, eq in recs if v0_k and not eq)
        p_inc = (afirmados_incorrectos / n) if n > 0 else 0.0
        p_inc_af = (afirmados_incorrectos / n_afirmados) if n_afirmados > 0 else 0.0
        lo_inc, hi_inc = wilson(afirmados_incorrectos, n_afirmados) if n_afirmados > 0 else (0.0, 1.0)

        if n == 0:
            verdict = "EVIDENCIA INSUFICIENTE"
        elif p_ac < umbral or p_inc_af > 0.01:
            verdict = "NO CUMPLE"
        elif lo_ac < umbral - 0.03:
            verdict = "EVIDENCIA INSUFICIENTE"
        else:
            verdict = "CUMPLE"

        return {
            "n": n,
            "aciertos": aciertos,
            "errores": errores,
            "acierto": {"p": p_ac, "wilson_95": [lo_ac, hi_ac]},
            "cobertura": {
                "n_conocidos": n_con,
                "afirmados": afirmados_en_con,
                "p": p_cob,
                "wilson_95": [lo_cob, hi_cob],
            },
            "afirmado_incorrecto": {
                "n": n,
                "n_afirmados": n_afirmados,
                "incorrectos": afirmados_incorrectos,
                "p": p_inc,
                "p_sobre_afirmados": p_inc_af,
                "wilson_95": [lo_inc, hi_inc],
            },
            "umbral_b1": umbral,
            "veredicto": verdict,
        }

    por_atributo: dict[str, Any] = {}
    for attr, umbral in thresholds.items():
        por_atributo[attr] = summarize_records(eval_records[attr], umbral)
    por_atributo["presentacion"] = {
        "estado": "no medido: la etiqueta no la pone el propietario",
        "umbral_b1": 0.95,
        "veredicto": "EVIDENCIA INSUFICIENTE",
    }

    tiendas = sorted({r[1] for recs in eval_records.values() for r in recs})
    por_tienda: dict[str, Any] = {}
    for t in tiendas:
        por_tienda[t] = {}
        for attr, umbral in thresholds.items():
            t_recs = [r for r in eval_records[attr] if r[1] == t]
            por_tienda[t][attr] = summarize_records(t_recs, umbral)

    return {
        "n_etiquetados": len(labeled_items),
        "n_total": len(orig_names),
        "por_atributo": por_atributo,
        "por_tienda": por_tienda,
        "distribucion_combo": dist_combo,
        "distribucion_al_peso": dist_peso,
    }


def evaluate(fixtures: Path, division: str, motor: str = "v0") -> dict[str, Any]:
    """Evalúa la división dada usando el motor 'v0' (congelado) o 'v1' (reglas/diccionarios)."""
    verify_fixtures_integrity(fixtures)
    verify_unknown_label_ids(fixtures)

    # Cargar etiquetas vigentes de pares y etiquetas de nombres
    vigentes_pares = etiquetas_vigentes(fixtures)
    labels_n_p = fixtures / "etiquetas_nombres.jsonl"
    labels_nombres = load_labels(labels_n_p)

    # Cargar pares de las tres divisiones con rasgos v0 recalculados y verificar zonas (invariante de muestra)
    pairs_by_div, _ = _load_all_pairs_and_verify_zones(fixtures)
    pairs = pairs_by_div.get(division, [])

    compiled_v1: CompiledRules | None = None
    version_motor = BASELINE_VERSION
    if motor == "v1":
        bundle = load_rules()
        compiled_v1 = CompiledRules(bundle)
        version_motor = bundle.version

    # Anotar etiquetas vigentes y decisión (v0 o v1) en todas las divisiones
    for _div_key, div_pairs in pairs_by_div.items():
        for p in div_pairs:
            v = vigentes_pares.get(
                p["item_id"],
                {"etiqueta": None, "atributos": [], "fuente": "pendiente", "motivo_pendiente": "falta_respuesta"},
            )
            fuente = v.get("fuente", "pendiente")
            if fuente == "pendiente" or v.get("etiqueta") is None:
                p["etiqueta"] = "SIN_ETIQUETA"
                p["atributos_error"] = []
                p["fuente_etiqueta"] = "pendiente"
                p["motivo_pendiente"] = v.get("motivo_pendiente") or "falta_respuesta"
            else:
                p["etiqueta"] = v["etiqueta"]
                p["atributos_error"] = list(v.get("atributos") or [])
                p["fuente_etiqueta"] = fuente
                p["motivo_pendiente"] = None

            if motor == "v1" and compiled_v1 is not None:
                ea = extract_record_v1(p["a"].get("raw_name"), p["a"].get("brand"), p["a"].get("measurement_unit"), compiled_v1)
                eb = extract_record_v1(p["b"].get("raw_name"), p["b"].get("brand"), p["b"].get("measurement_unit"), compiled_v1)
                g1 = compare_extracted_v1(p["a"], ea, p["b"], eb, compiled_v1)
                for gk in ("comparte_codigo", "codigos_distintos", "g_marca", "g_contenido", "g_pack", "g_envase", "g_combo", "g_al_peso", "g_residuo", "g_nucleo", "g_cabeza", "jac", "en_blocking"):
                    p[gk] = g1[gk]
                p["decision_v0"] = decide_v1(g1, tfidf=float(p.get("tfidf") or 0.0))
            else:
                p["decision_v0"] = decide_v0(p)
            p["tfidf_bin"] = tfidf_bin(p.get("tfidf"))

    # Cargar nombres de la división
    names_file = fixtures / f"nombres_{division}.jsonl"
    names = []
    with names_file.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                names.append(json.loads(line))

    # Contar fuentes y motivos de pendientes en la división
    fuentes_count: dict[str, int] = {"primera": 0, "acuerdo": 0, "adjudicacion": 0, "pendiente": 0}
    pendientes_count: dict[str, int] = {"falta_respuesta": 0, "desacuerdo": 0}

    for p in pairs:
        fuente = p["fuente_etiqueta"]
        fuentes_count[fuente] = fuentes_count.get(fuente, 0) + 1
        if fuente == "pendiente":
            mot = p.get("motivo_pendiente") or "falta_respuesta"
            pendientes_count[mot] = pendientes_count.get(mot, 0) + 1

    # Si es test, verificar que no falte ninguna etiqueta ni haya pendientes
    if division == "test":
        missing_p = [p["item_id"] for p in pairs if p["etiqueta"] == "SIN_ETIQUETA"]
        missing_n = [n["item_id"] for n in names if n["item_id"] not in labels_nombres]
        if missing_p or missing_n:
            raise SystemExit(
                f"Error: Faltan etiquetas o hay pendientes en test. Pares pendientes: {len(missing_p)}, Nombres sin etiqueta: {len(missing_n)}"
            )

    # Excluir repeticiones ciegas (rep_of != None) de todas las métricas de modelo;
    # las repeticiones solo se usan en compute_blind_consistency().
    labeled_pairs = [
        p for p in pairs
        if not p.get("rep_of") and p["etiqueta"] != "SIN_ETIQUETA"
    ]

    # 1. Métrica A1: pares NON_MATCH con decisión N1 o N2 (cuenta una vez por cada atributo) + UNCERTAIN aprobados aparte
    a1_errors: dict[str, list[str]] = defaultdict(list)
    a1_total_pares = 0
    uncertain_aprobados_por_attr: dict[str, int] = defaultdict(int)
    uncertain_aprobados_total = 0
    for p in labeled_pairs:
        if p["decision_v0"] in ("N1", "N2"):
            if p.get("etiqueta") == "NON_MATCH":
                a1_total_pares += 1
                attrs = p.get("atributos_error") or []
                if not attrs:
                    a1_errors["desconocido"].append(p["item_id"])
                else:
                    for attr in attrs:
                        a1_errors[attr].append(p["item_id"])
            elif p.get("etiqueta") == "UNCERTAIN":
                uncertain_aprobados_total += 1
                attrs = p.get("atributos_error") or []
                if not attrs:
                    uncertain_aprobados_por_attr["desconocido"] += 1
                else:
                    for attr in attrs:
                        uncertain_aprobados_por_attr[attr] += 1

    a1_dictamen = "CUMPLE" if a1_total_pares == 0 else "NO CUMPLE"

    # 2. Métrica A2: Precisión de N1 y N2 (en v1 sobre todos los pares decididos N1/N2, con peso corregido por división)
    results_a2: dict[str, Any] = {}
    for nivel, zona in (("N1", "Z1"), ("N2", "Z3")):
        if motor == "v1":
            nivel_pairs = [p for p in labeled_pairs if p.get("decision_v0") == nivel]
        else:
            nivel_pairs = [p for p in labeled_pairs if p.get("zona") == zona and p.get("decision_v0") == nivel]
        use_adj = (motor == "v1")
        estricta = _precision_block(nivel_pairs, exclude_uncertain=False, division=division, adjust_division=use_adj)
        sin_unc = _precision_block(nivel_pairs, exclude_uncertain=True, division=division, adjust_division=use_adj)

        por_pareja: dict[str, Any] = {}
        for par in sorted({str(p.get("pareja")) for p in nivel_pairs}):
            sub = [p for p in nivel_pairs if str(p.get("pareja")) == par]
            por_pareja[par] = {
                "estricta": _precision_block(sub, exclude_uncertain=False, division=division, adjust_division=use_adj),
                "sin_uncertain": _precision_block(sub, exclude_uncertain=True, division=division, adjust_division=use_adj),
            }

        por_categoria: dict[str, Any] = {}
        for cat in sorted({str(p.get("categoria")) for p in nivel_pairs}):
            sub = [p for p in nivel_pairs if str(p.get("categoria")) == cat]
            por_categoria[cat] = {
                "estricta": _precision_block(sub, exclude_uncertain=False, division=division, adjust_division=use_adj),
                "sin_uncertain": _precision_block(sub, exclude_uncertain=True, division=division, adjust_division=use_adj),
            }

        results_a2[nivel] = {
            "n_evaluados": len(nivel_pairs),
            "p_ponderada": estricta["ponderada"]["p"],
            "n_efectivo": estricta["ponderada"]["n_efectivo"],
            "veredicto": estricta["ponderada"]["veredicto"],
            "estricta": estricta,
            "sin_uncertain": sin_unc,
            "por_pareja": por_pareja,
            "por_categoria": por_categoria,
        }

    dictamen_a2 = "CUMPLE"
    for lvl in ("N1", "N2"):
        v = results_a2[lvl]["veredicto"]
        if v == "NO CUMPLE":
            dictamen_a2 = "NO CUMPLE"
            break
        if v == "EVIDENCIA INSUFICIENTE":
            dictamen_a2 = "EVIDENCIA INSUFICIENTE"

    # 3. Falsos conflictos (B2):
    # - Global sobre todos los MATCH (con pesos ajustados por fracción de división)
    # - En Z1+Z2 (pares por código, equivalente directo a B2 en F3 del § 10), que gobierna el dictamen
    candados_criticos = ("g_marca", "g_contenido", "g_pack", "g_envase")
    match_pairs = [p for p in labeled_pairs if p["etiqueta"] == "MATCH"]
    n_match = len(match_pairs)
    any_c_hits = [any(p.get(g) == "c" for g in candados_criticos) for p in match_pairs]
    k_any_c = sum(1 for h in any_c_hits if h)
    lo_fc, hi_fc = wilson(k_any_c, n_match)
    w_match = [pair_weight(p, division=division, adjust_division=True) for p in match_pairs]
    p_fc_w, neff_fc_w = weighted_proportion(any_c_hits, w_match)
    lo_fc_w, hi_fc_w = wilson(p_fc_w * neff_fc_w, neff_fc_w)

    z12_code_match = [p for p in match_pairs if p.get("zona") in ("Z1", "Z2")]
    n_z12_code = len(z12_code_match)
    z12_c_hits = [any(p.get(g) == "c" for g in candados_criticos) for p in z12_code_match]
    k_z12_c = sum(1 for h in z12_c_hits if h)
    lo_z12_fc, hi_z12_fc = wilson(k_z12_c, n_z12_code)
    w_z12_code = [pair_weight(p, division=division, adjust_division=True) for p in z12_code_match]
    p_z12_fc_w, neff_z12_fc = weighted_proportion(z12_c_hits, w_z12_code)
    lo_z12_fc_w, hi_z12_fc_w = wilson(p_z12_fc_w * neff_z12_fc, neff_z12_fc)

    if n_z12_code == 0:
        b2_verdict = "EVIDENCIA INSUFICIENTE"
    elif p_z12_fc_w > 0.03:
        b2_verdict = "NO CUMPLE"
    elif hi_z12_fc_w > 0.05:
        b2_verdict = "EVIDENCIA INSUFICIENTE"
    else:
        b2_verdict = "CUMPLE"

    fc_por_candado: dict[str, Any] = {}
    for g in ("g_marca", "g_contenido", "g_pack", "g_envase", "g_cabeza"):
        k_g = sum(1 for p in match_pairs if p.get(g) == "c")
        lo_g, hi_g = wilson(k_g, n_match)
        fc_por_candado[g] = {
            "n_match": n_match,
            "en_conflicto": k_g,
            "p": (k_g / n_match) if n_match else 0.0,
            "wilson_95": [lo_g, hi_g],
        }

    falsos_conflictos = {
        "n_match": n_match,
        "con_algun_conflicto": k_any_c,
        "sin_pesos": {"p": (k_any_c / n_match) if n_match else 0.0, "wilson_95": [lo_fc, hi_fc]},
        "ponderada": {"p": p_fc_w, "n_efectivo": neff_fc_w, "wilson_95": [lo_fc_w, hi_fc_w]},
        "por_codigo_z1_z2": {
            "n_match": n_z12_code,
            "con_algun_conflicto": k_z12_c,
            "sin_pesos": {"p": (k_z12_c / n_z12_code) if n_z12_code else 0.0, "wilson_95": [lo_z12_fc, hi_z12_fc]},
            "ponderada": {"p": p_z12_fc_w, "n_efectivo": neff_z12_fc, "wilson_95": [lo_z12_fc_w, hi_z12_fc_w]},
        },
        "por_candado": fc_por_candado,
        "umbral_b2": 0.03,
        "veredicto": b2_verdict,
    }

    # 4. Cobertura de vetos: de los NON_MATCH por contenido, pack o presentacion, fracción con candado en 'c'
    veto_map = {
        "contenido": "g_contenido",
        "pack": "g_pack",
        "presentacion": "g_envase",
    }
    cobertura_vetos: dict[str, Any] = {}
    for attr_name, g_col in veto_map.items():
        nm_attr = [
            p for p in labeled_pairs
            if p["etiqueta"] == "NON_MATCH" and attr_name in (p.get("atributos_error") or [])
        ]
        n_nm = len(nm_attr)
        k_veto = sum(1 for p in nm_attr if p.get(g_col) == "c")
        lo_v, hi_v = wilson(k_veto, n_nm)
        cobertura_vetos[attr_name] = {
            "candado": g_col,
            "n_non_match": n_nm,
            "detectados_en_c": k_veto,
            "p": (k_veto / n_nm) if n_nm else 0.0,
            "wilson_95": [lo_v, hi_v],
        }

    # 5. Regla de la ausencia: de los pares con algún candado 'u', distribución de etiquetas
    u_pairs = [p for p in labeled_pairs if any(p.get(g) == "u" for g in candados_criticos)]
    u_dist = Counter(p["etiqueta"] for p in u_pairs)
    u_por_candado: dict[str, dict[str, int]] = {}
    for g in candados_criticos:
        sub_u = [p for p in labeled_pairs if p.get(g) == "u"]
        c_u = Counter(p["etiqueta"] for p in sub_u)
        u_por_candado[g] = {
            "total": len(sub_u),
            "MATCH": c_u.get("MATCH", 0),
            "NON_MATCH": c_u.get("NON_MATCH", 0),
            "UNCERTAIN": c_u.get("UNCERTAIN", 0),
        }
    regla_ausencia = {
        "total_con_algun_u": len(u_pairs),
        "distribucion": {
            "MATCH": u_dist.get("MATCH", 0),
            "NON_MATCH": u_dist.get("NON_MATCH", 0),
            "UNCERTAIN": u_dist.get("UNCERTAIN", 0),
        },
        "por_candado": u_por_candado,
    }

    # 6. Recall del blocking (B3): de los MATCH propios (sin marketplace) de Z1 y Z2,
    # fracción ponderada (ajustada por fracción de división) con en_blocking
    z12_match = [
        p for p in labeled_pairs
        if p.get("zona") in ("Z1", "Z2")
        and p["etiqueta"] == "MATCH"
        and not p.get("a", {}).get("mkt", False)
        and not p.get("b", {}).get("mkt", False)
    ]
    n_z12 = len(z12_match)
    hits_blk = [bool(p.get("en_blocking")) for p in z12_match]
    k_blk = sum(1 for h in hits_blk if h)
    lo_blk, hi_blk = wilson(k_blk, n_z12)
    w_z12 = [pair_weight(p, division=division, adjust_division=True) for p in z12_match]
    p_blk_w, neff_blk = weighted_proportion(hits_blk, w_z12)
    lo_blk_w, hi_blk_w = wilson(p_blk_w * neff_blk, neff_blk)
    recall_blocking = {
        "n_match_z1_z2": n_z12,
        "en_blocking": k_blk,
        "sin_pesos": {"p": (k_blk / n_z12) if n_z12 else 0.0, "wilson_95": [lo_blk, hi_blk]},
        "ponderada": {"p": p_blk_w, "n_efectivo": neff_blk, "wilson_95": [lo_blk_w, hi_blk_w]},
        "umbral_b3": 0.98,
        "veredicto": (
            "EVIDENCIA INSUFICIENTE"
            if n_z12 == 0
            else ("CUMPLE" if p_blk_w >= 0.98 else "NO CUMPLE")
        ),
    }

    # 7. Fellegi-Sunter (pesos solo de entrenamiento originales; umbral en calibración originales)
    train_labeled = [
        p for p in pairs_by_div.get("entrenamiento", [])
        if not p.get("rep_of") and p.get("etiqueta") in ("MATCH", "NON_MATCH")
    ]
    fs_weights = fit_fs(train_labeled)

    for div_pairs in pairs_by_div.values():
        for p in div_pairs:
            p["fs_score"] = score_fs_row(p, fs_weights)

    # Umbral en calibración (pares originales sin veto de Z3-Z6):
    # menor peso t tal que entre los pares con peso >= t, la precisión estricta puntual >= 0.99
    # y el límite inferior de Wilson >= 0.90 (nota: en calibración n_match en Z3-Z6 < 125, así que
    # el umbral estricto wilson >= 0.97 es inalcanzable; se reportan ambos criterios).
    cal_candidates = [
        p for p in pairs_by_div.get("calibracion", [])
        if not p.get("rep_of")
        and p.get("etiqueta") != "SIN_ETIQUETA"
        and p.get("decision_v0") != "veto"
        and p.get("zona") in ("Z3", "Z4", "Z5", "Z6")
    ]
    thresholds_cand = sorted({float(p["fs_score"]) for p in cal_candidates})
    chosen_threshold: float | str = "sin umbral"
    chosen_threshold_wilson97: float | str = "sin umbral"
    for t in thresholds_cand:
        above = [p for p in cal_candidates if float(p["fs_score"]) >= t]
        if not above:
            continue
        k_ok_t = sum(1 for p in above if p["etiqueta"] == "MATCH")
        p_t = k_ok_t / len(above)
        lo_t, _ = wilson(k_ok_t, len(above))
        if chosen_threshold == "sin umbral" and p_t >= 0.99 and lo_t >= 0.90:
            chosen_threshold = t
        if chosen_threshold_wilson97 == "sin umbral" and lo_t >= 0.97:
            chosen_threshold_wilson97 = t

    if isinstance(chosen_threshold, float):
        div_above = [
            p for p in labeled_pairs
            if p.get("decision_v0") != "veto"
            and p.get("zona") in ("Z3", "Z4", "Z5", "Z6")
            and float(p["fs_score"]) >= chosen_threshold
        ]
        prec_en_umbral = _precision_block(div_above, exclude_uncertain=False)
    else:
        prec_en_umbral = None

    fellegi_sunter = {
        "n_entrenamiento_usados": len(train_labeled),
        "pesos": fs_weights,
        "umbral_calibracion": chosen_threshold,
        "umbral_calibracion_wilson97": chosen_threshold_wilson97,
        "desempeno_en_umbral": prec_en_umbral,
    }

    # 8. Ordenadores: AUC de tfidf, jw, jac y puntaje FS en Z3 a Z6, MATCH contra NON_MATCH
    z36_pos = [p for p in labeled_pairs if p.get("zona") in ("Z3", "Z4", "Z5", "Z6") and p["etiqueta"] == "MATCH"]
    z36_neg = [p for p in labeled_pairs if p.get("zona") in ("Z3", "Z4", "Z5", "Z6") and p["etiqueta"] == "NON_MATCH"]
    ordenadores_auc = {
        "n_match_z3_z6": len(z36_pos),
        "n_non_match_z3_z6": len(z36_neg),
        "tfidf": auc([float(p.get("tfidf", 0.0)) for p in z36_pos], [float(p.get("tfidf", 0.0)) for p in z36_neg]),
        "jw": auc([float(p.get("jw", 0.0)) for p in z36_pos], [float(p.get("jw", 0.0)) for p in z36_neg]),
        "jac": auc([float(p.get("jac", 0.0)) for p in z36_pos], [float(p.get("jac", 0.0)) for p in z36_neg]),
        "fs": auc([float(p.get("fs_score", 0.0)) for p in z36_pos], [float(p.get("fs_score", 0.0)) for p in z36_neg]),
    }

    # 9. Distribución de etiquetas por zona, pareja y categoría, con atributos de UNCERTAIN y NON_MATCH
    def _dist_breakdown(group_key: str) -> dict[str, Any]:
        groups = sorted({str(p.get(group_key)) for p in labeled_pairs})
        out_g: dict[str, Any] = {}
        for gval in groups:
            sub = [p for p in labeled_pairs if str(p.get(group_key)) == gval]
            c_etq = Counter(p["etiqueta"] for p in sub)
            attr_nm: Counter[str] = Counter()
            attr_unc: Counter[str] = Counter()
            for p in sub:
                if p["etiqueta"] == "NON_MATCH":
                    for a in p.get("atributos_error") or ["desconocido"]:
                        attr_nm[a] += 1
                elif p["etiqueta"] == "UNCERTAIN":
                    for a in p.get("atributos_error") or ["desconocido"]:
                        attr_unc[a] += 1
            out_g[gval] = {
                "total": len(sub),
                "MATCH": c_etq.get("MATCH", 0),
                "NON_MATCH": c_etq.get("NON_MATCH", 0),
                "UNCERTAIN": c_etq.get("UNCERTAIN", 0),
                "atributos_non_match": dict(attr_nm),
                "atributos_uncertain": dict(attr_unc),
            }
        return out_g

    c_total = Counter(p["etiqueta"] for p in labeled_pairs)
    unc_attrs_total: Counter[str] = Counter()
    for p in labeled_pairs:
        if p["etiqueta"] == "UNCERTAIN":
            for a in p.get("atributos_error") or ["desconocido"]:
                unc_attrs_total[a] += 1

    distribucion_etiquetas = {
        "total": {
            "n": len(labeled_pairs),
            "MATCH": c_total.get("MATCH", 0),
            "NON_MATCH": c_total.get("NON_MATCH", 0),
            "UNCERTAIN": c_total.get("UNCERTAIN", 0),
            "atributos_uncertain": dict(unc_attrs_total),
        },
        "por_zona": _dist_breakdown("zona"),
        "por_pareja": _dist_breakdown("pareja"),
        "por_categoria": _dist_breakdown("categoria"),
    }

    # 10. F1 (nombres)
    f1_metrics = evaluar_f1(names, labels_nombres, motor=motor)

    # 11. Consistencia a ciegas sobre todas las divisiones
    consistencia = compute_blind_consistency(fixtures)

    # Conteo de decisiones del motor en la división (útil para medir cola de abstención)
    decisiones_count = dict(Counter(p.get("decision_v0") for p in labeled_pairs))

    return {
        "division": division,
        "motor": motor,
        "baseline": version_motor,
        "decisiones": decisiones_count,
        "fuentes": fuentes_count,
        "pendientes": pendientes_count,
        "A1": {
            "dictamen": a1_dictamen,
            "pares_non_match_aprobados": a1_total_pares,
            "errores_por_atributo": {k: len(v) for k, v in a1_errors.items()},
            "uncertain_aprobados": {
                "total": uncertain_aprobados_total,
                "por_atributo": dict(uncertain_aprobados_por_attr),
            },
        },
        "A2": {
            "dictamen": dictamen_a2,
            "niveles": results_a2,
        },
        "F1": f1_metrics,
        "falsos_conflictos": falsos_conflictos,
        "cobertura_vetos": cobertura_vetos,
        "regla_ausencia": regla_ausencia,
        "recall_blocking": recall_blocking,
        "ordenadores_auc": ordenadores_auc,
        "fellegi_sunter": fellegi_sunter,
        "distribucion_etiquetas": distribucion_etiquetas,
        "consistencia": consistencia,
    }


def pilot_report(fixtures: Path, ronda: int = 3) -> dict[str, Any]:
    """Genera el informe piloto validando la herramienta y la guía. NO mide el modelo."""
    verify_fixtures_integrity(fixtures)

    prefix = "etiquetas_piloto_" if ronda == 1 else f"etiquetas_piloto{ronda}_"
    p_pares_file = fixtures / f"{prefix}pares.jsonl"
    l_pares = load_labels(p_pares_file) if p_pares_file.exists() else {}
    l_nombres = load_labels(fixtures / f"{prefix}nombres.jsonl")

    # Cargar pares del piloto para conocer su zona y pareja
    pilot_pairs_map = {}
    p_pilot_file = fixtures / "pares_piloto.jsonl"
    if p_pilot_file.exists():
        with p_pilot_file.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    item = json.loads(line)
                    pilot_pairs_map[item["item_id"]] = item

    # Tiempos
    segundos_pares = [rec.get("segundos", 0.0) for rec in l_pares.values() if "segundos" in rec]
    segundos_nombres = [rec.get("segundos", 0.0) for rec in l_nombres.values() if "segundos" in rec]

    def calc_stats(vals: list[float]) -> dict[str, float]:
        if not vals:
            return {"mediana": 0.0, "p90": 0.0, "media": 0.0}
        s = sorted(vals)
        med = s[len(s) // 2]
        p90 = s[int(len(s) * 0.9)]
        media = sum(vals) / len(vals)
        return {"mediana": round(med, 2), "p90": round(p90, 2), "media": round(media, 2)}

    stats_p = calc_stats(segundos_pares)
    stats_n = calc_stats(segundos_nombres)

    # Proyección con la media, limitando cada ítem a 180 s (las pausas largas no cuentan),
    # para 1,260 pares y 420 nombres
    capped_p = [min(180.0, s) for s in segundos_pares]
    capped_n = [min(180.0, s) for s in segundos_nombres]
    mean_capped_p = sum(capped_p) / len(capped_p) if capped_p else 0.0
    mean_capped_n = sum(capped_n) / len(capped_n) if capped_n else 0.0
    horas_proyectadas = (mean_capped_p * 1260 + mean_capped_n * 420) / 3600.0

    # Desgloses de pares por zona y por pareja con atributo
    por_zona: defaultdict[str, dict[str, Any]] = defaultdict(
        lambda: {"MATCH": 0, "NON_MATCH": 0, "UNCERTAIN": 0, "atributos": defaultdict(int)}
    )
    por_pareja: defaultdict[str, dict[str, Any]] = defaultdict(
        lambda: {"MATCH": 0, "NON_MATCH": 0, "UNCERTAIN": 0, "atributos": defaultdict(int)}
    )

    for i_id, rec in l_pares.items():
        p_info = pilot_pairs_map.get(i_id, {})
        z = p_info.get("zona", "desconocida")
        par = p_info.get("pareja", "desconocida")
        etq = rec.get("etiqueta", "UNKNOWN")
        attrs = rec.get("atributos") or ([rec["atributo"]] if rec.get("atributo") else [])

        for d in (por_zona[z], por_pareja[par]):
            if etq in d:
                d[etq] += 1
            for a in attrs:
                d["atributos"][a] += 1

    # Formatear por_zona y por_pareja a dict normal
    por_zona_clean = {
        z: {
            "MATCH": d["MATCH"],
            "NON_MATCH": d["NON_MATCH"],
            "UNCERTAIN": d["UNCERTAIN"],
            "atributos": dict(d["atributos"]),
        }
        for z, d in sorted(por_zona.items())
    }
    por_pareja_clean = {
        par: {
            "MATCH": d["MATCH"],
            "NON_MATCH": d["NON_MATCH"],
            "UNCERTAIN": d["UNCERTAIN"],
            "atributos": dict(d["atributos"]),
        }
        for par, d in sorted(por_pareja.items())
    }

    # Desconocidos por campo en nombres
    total_n = len(l_nombres) if l_nombres else 1
    desconocidos = {}
    conteo_combo = 0
    conteo_al_peso = 0
    forzado_por_campo: defaultdict[str, int] = defaultdict(int)

    if ronda == 1:
        campos_eval = ["marca", "contenido", "pack", "piezas", "presentacion"]
        for c in campos_eval:
            if c == "contenido":
                cnt = sum(1 for rec in l_nombres.values() if rec.get("contenido_valor") is None)
            else:
                cnt = sum(1 for rec in l_nombres.values() if rec.get(c) is None)
            desconocidos[c] = round(cnt / total_n, 4)
    elif ronda in (2, 3):
        conteo_combo = sum(1 for rec in l_nombres.values() if rec.get("combo") is True)
        conteo_al_peso = sum(1 for rec in l_nombres.values() if rec.get("al_peso") is True)
        campos_eval_v2 = ["marca", "contenido", "unidades", "presentacion"]
        for c in campos_eval_v2:
            if c == "contenido":
                cnt = sum(1 for rec in l_nombres.values() if rec.get("contenido_valor") is None)
            else:
                cnt = sum(1 for rec in l_nombres.values() if rec.get(c) is None)
            desconocidos[c] = round(cnt / total_n, 4)
        for rec in l_nombres.values():
            for campo_f in rec.get("forzado") or []:
                forzado_por_campo[campo_f] += 1
    else:
        # Ronda 4 en adelante (Guía 4)
        conteo_combo = sum(1 for rec in l_nombres.values() if rec.get("combo") is True)
        conteo_al_peso = sum(1 for rec in l_nombres.values() if rec.get("al_peso") is True)
        campos_eval_v4 = ["marca", "contenido", "unidades"]
        for c in campos_eval_v4:
            if c == "contenido":
                cnt = sum(1 for rec in l_nombres.values() if rec.get("contenido_valor") is None)
            else:
                cnt = sum(1 for rec in l_nombres.values() if rec.get(c) is None)
            desconocidos[c] = round(cnt / total_n, 4)
        for rec in l_nombres.values():
            for campo_f in rec.get("forzado") or []:
                forzado_por_campo[campo_f] += 1

    # Notas
    notas_pares = [rec["nota"] for rec in l_pares.values() if rec.get("nota")]
    notas_nombres = [rec["nota"] for rec in l_nombres.values() if rec.get("nota")]

    # Distribución de respuestas general
    dist_pares = Counter(rec.get("etiqueta") for rec in l_pares.values())

    segunda_pregunta_total = sum(1 for rec in l_pares.values() if rec.get("palabras_revisadas"))
    segunda_pregunta_alguna = sum(1 for rec in l_pares.values() if rec.get("confirmacion") == "alguna")

    res = {
        "tipo": "informe_piloto",
        "ronda": ronda,
        "pares_etiquetados": len(l_pares),
        "nombres_etiquetados": len(l_nombres),
        "segundos_pares": stats_p,
        "segundos_nombres": stats_n,
        "horas_proyectadas": round(horas_proyectadas, 2),
        "distribucion_etiquetas_pares": dict(dist_pares),
        "por_zona": por_zona_clean,
        "por_pareja": por_pareja_clean,
        "desconocidos_por_campo": desconocidos,
        "notas": {"pares": notas_pares, "nombres": notas_nombres},
    }
    if not l_pares:
        res["pares"] = "Pares: no se repitieron en esta ronda"
    if ronda >= 2:
        res["conteo_combo"] = conteo_combo
        res["conteo_al_peso"] = conteo_al_peso
    if ronda >= 3 or l_pares:
        res["segunda_pregunta"] = {"total": segunda_pregunta_total, "alguna": segunda_pregunta_alguna}
    if ronda >= 3 or forzado_por_campo:
        res["forzado"] = dict(forzado_por_campo)
        res["forzado_por_campo"] = dict(forzado_por_campo)
    return res

def _fmt_ci(ci: list[float] | tuple[float, float]) -> str:
    if not ci or len(ci) < 2:
        return "[0.0%, 100.0%]"
    return f"[{ci[0] * 100:.1f}%, {ci[1] * 100:.1f}%]"


def write_report(metrics: dict[str, Any], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    today = datetime.now(LIMA_TZ).strftime("%Y-%m-%d")
    div = metrics.get("division", "reporte")
    motor = metrics.get("motor", "v0")
    prefix = f"metricas-{div}-{today}" if motor == "v0" else f"metricas-{motor}-{div}-{today}"
    out_json = out_dir / f"{prefix}.json"
    out_md = out_dir / f"{prefix}.md"

    with out_json.open("w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, sort_keys=True)

    a1 = metrics.get("A1", {})
    a2 = metrics.get("A2", {})
    f1 = metrics.get("F1", {})
    fc = metrics.get("falsos_conflictos", {})
    rb = metrics.get("recall_blocking", {})
    cv = metrics.get("cobertura_vetos", {})
    ra = metrics.get("regla_ausencia", {})
    aucs = metrics.get("ordenadores_auc", {})
    fs_info = metrics.get("fellegi_sunter", {})
    cons = metrics.get("consistencia", {})

    lines: list[str] = [
        f"# Métricas de Referencia — División: `{div}`",
        "",
        f"- **Fecha:** {today}",
        f"- **Línea base:** `{metrics.get('baseline', BASELINE_VERSION)}`",
        "",
        "## Resumen de Criterios",
        "",
        "| Criterio | Subcriterio | Casos / Efectivo | Errores | Estimación | Wilson 95% | Dictamen |",
        "|---|---|---:|---:|---:|---|---|",
    ]

    # A1
    a1_err = a1.get("pares_non_match_aprobados", sum((a1.get("errores_por_atributo") or {}).values()))
    lines.append(f"| **A1** | Cero NON_MATCH en N1/N2 | — | {a1_err} | — | — | **{a1.get('dictamen', 'N/A')}** |")

    # A2 por nivel
    for lvl in ("N1", "N2"):
        info = (a2.get("niveles") or {}).get(lvl, {})
        est = info.get("estricta", {})
        pond = est.get("ponderada", {})
        sp = est.get("sin_pesos", {})
        n_ev = info.get("n_evaluados", sp.get("n", 0))
        n_eff = info.get("n_efectivo", pond.get("n_efectivo", 0.0))
        err_sp = sp.get("errores", 0)
        p_w = info.get("p_ponderada", pond.get("p", 0.0))
        ci_w = _fmt_ci(pond.get("wilson_95", [0.0, 1.0]))
        verd = info.get("veredicto", "N/A")
        lines.append(f"| **A2** | Nivel `{lvl}` (ponderada estricta) | {n_ev} / {n_eff:.1f} | {err_sp} | {p_w * 100:.2f}% | {ci_w} | **{verd}** |")

    # B1 por atributo
    f1_attrs = f1.get("por_atributo") or {}
    for attr_k in ("marca", "unidades", "contenido_total", "unidad_medida", "presentacion"):
        ainfo = f1_attrs.get(attr_k, {})
        if "acierto" in ainfo:
            n_a = ainfo.get("n", 0)
            err_a = ainfo.get("errores", 0)
            p_a = ainfo["acierto"].get("p", 0.0)
            ci_a = _fmt_ci(ainfo["acierto"].get("wilson_95", [0.0, 1.0]))
            verd_a = ainfo.get("veredicto", "N/A")
            lines.append(f"| **B1** | F1 `{attr_k}` | {n_a} | {err_a} | {p_a * 100:.2f}% | {ci_a} | **{verd_a}** |")
        else:
            lines.append(f"| **B1** | F1 `{attr_k}` | 0 | — | {ainfo.get('estado', 'no medido')} | — | **{ainfo.get('veredicto', 'EVIDENCIA INSUFICIENTE')}** |")

    # B2 falsos conflictos (sobre Z1+Z2 ponderado ajustado)
    if fc:
        fc_z = fc.get("por_codigo_z1_z2") or {}
        n_m = fc_z.get("n_match", fc.get("n_match", 0))
        k_fc = fc_z.get("con_algun_conflicto", fc.get("con_algun_conflicto", 0))
        pond_z = fc_z.get("ponderada") or fc.get("sin_pesos") or {}
        p_fc = pond_z.get("p", 0.0)
        ci_fc = _fmt_ci(pond_z.get("wilson_95", [0.0, 1.0]))
        lines.append(f"| **B2** | Falsos conflictos en MATCH (Z1/Z2 ponderado) | {n_m} | {k_fc} | {p_fc * 100:.2f}% | {ci_fc} | **{fc.get('veredicto', 'N/A')}** |")

    # B3 recall blocking
    if rb:
        n_rb = rb.get("n_match_z1_z2", 0)
        k_rb = rb.get("en_blocking", 0)
        p_rb = (rb.get("ponderada") or {}).get("p", 0.0)
        ci_rb = _fmt_ci((rb.get("ponderada") or {}).get("wilson_95", [0.0, 1.0]))
        lines.append(f"| **B3** | Recall del blocking (Z1/Z2 ponderado) | {n_rb} | {n_rb - k_rb} | {p_rb * 100:.2f}% | {ci_rb} | **{rb.get('veredicto', 'N/A')}** |")

    lines.extend([
        "",
        "## Precisión por Nivel Automático (A2)",
        "",
        "| Nivel | Variante | Modo | Casos / n_eff | Aciertos | Errores | Precisión | Wilson 95% |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ])
    for lvl in ("N1", "N2"):
        info = (a2.get("niveles") or {}).get(lvl, {})
        for var_k, var_label in (("estricta", "Estricta (UNC=error)"), ("sin_uncertain", "Sin UNCERTAIN")):
            vblock = info.get(var_k) or {}
            sp = vblock.get("sin_pesos") or {}
            pw = vblock.get("ponderada") or {}
            if sp:
                lines.append(
                    f"| `{lvl}` | {var_label} | Sin pesos | {sp.get('n', 0)} | {sp.get('aciertos', 0)} | {sp.get('errores', 0)} | {sp.get('p', 0.0) * 100:.2f}% | {_fmt_ci(sp.get('wilson_95', [0.0, 1.0]))} |"
                )
            if pw:
                lines.append(
                    f"| `{lvl}` | {var_label} | Ponderada | {pw.get('n_efectivo', 0.0):.1f} | — | — | {pw.get('p', 0.0) * 100:.2f}% | {_fmt_ci(pw.get('wilson_95', [0.0, 1.0]))} |"
                )

    if f1_attrs:
        lines.extend([
            "",
            "## Extracción de Nombres (F1 / B1)",
            "",
            "| Atributo | Casos | Aciertos | Errores | Acierto (Wilson 95%) | Cobertura | Afirmado Incorrecto | Dictamen |",
            "|---|---:|---:|---:|---|---:|---:|---|",
        ])
        for attr_k in ("marca", "unidades", "contenido_total", "unidad_medida"):
            ainfo = f1_attrs.get(attr_k) or {}
            if "acierto" in ainfo:
                ac = ainfo["acierto"]
                cob = ainfo.get("cobertura") or {}
                inc = ainfo.get("afirmado_incorrecto") or {}
                lines.append(
                    f"| `{attr_k}` | {ainfo.get('n', 0)} | {ainfo.get('aciertos', 0)} | {ainfo.get('errores', 0)} | {ac.get('p', 0.0) * 100:.2f}% {_fmt_ci(ac.get('wilson_95', []))} | {cob.get('p', 0.0) * 100:.1f}% | {inc.get('p', 0.0) * 100:.2f}% | **{ainfo.get('veredicto', 'N/A')}** |"
                )

    if fc and fc.get("por_candado"):
        lines.extend([
            "",
            "## Falsos Conflictos en Pares MATCH (B2) y Cobertura de Vetos",
            "",
            "| Candado | MATCH Totales | En Conflicto (`c`) | Fracción | Wilson 95% |",
            "|---|---:|---:|---:|---|",
        ])
        for g_k, g_info in (fc.get("por_candado") or {}).items():
            lines.append(
                f"| `{g_k}` | {g_info.get('n_match', 0)} | {g_info.get('en_conflicto', 0)} | {g_info.get('p', 0.0) * 100:.2f}% | {_fmt_ci(g_info.get('wilson_95', []))} |"
            )

    if cv:
        lines.extend([
            "",
            "| Atributo NON_MATCH | Candado | Casos NON_MATCH | Vetados (`c`) | Cobertura | Wilson 95% |",
            "|---|---|---:|---:|---:|---|",
        ])
        for attr_k, cinfo in cv.items():
            lines.append(
                f"| `{attr_k}` | `{cinfo.get('candado')}` | {cinfo.get('n_non_match', 0)} | {cinfo.get('detectados_en_c', 0)} | {cinfo.get('p', 0.0) * 100:.2f}% | {_fmt_ci(cinfo.get('wilson_95', []))} |"
            )

    if aucs or fs_info or ra or cons:
        lines.extend([
            "",
            "## Ordenadores (AUC en Z3–Z6), Fellegi-Sunter y Consistencia",
            "",
            f"- **AUC Z3–Z6** (MATCH={aucs.get('n_match_z3_z6', 0)}, NON_MATCH={aucs.get('n_non_match_z3_z6', 0)}): "
            f"`tfidf`={aucs.get('tfidf', 0.0):.4f} · `jw`={aucs.get('jw', 0.0):.4f} · `jac`={aucs.get('jac', 0.0):.4f} · `fs`={aucs.get('fs', 0.0):.4f}",
            f"- **Umbral Fellegi-Sunter (calibración):** `{fs_info.get('umbral_calibracion', 'sin umbral')}`",
            f"- **Regla de la ausencia (algún candado `u`):** total={ra.get('total_con_algun_u', 0)} → {ra.get('distribucion', {})}",
            f"- **Consistencia a ciegas (primera pasada pares):** repeticiones={cons.get('n_repeticiones', 0)} · kappa={cons.get('kappa', 0.0):.4f}",
        ])

    lines.extend([
        "",
        "## JSON Completo",
        "",
        "```json",
        json.dumps(metrics, indent=2, sort_keys=True),
        "```",
        "",
    ])

    with out_md.open("w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    return out_md


def run_rendimiento(repo: Path, dt: str) -> None:
    dt_parts = [int(p) for p in dt.split("-")]
    day = datetime(dt_parts[0], dt_parts[1], dt_parts[2]).date()

    df_full = load_day(repo, day)
    df_60k = df_full.head(60000)

    # Copia x5 con sufijo en sku_id
    copies = []
    for i in range(5):
        c = df_full.with_columns(sku_id=pl.col("sku_id") + f"_c{i}")
        copies.append(c)
    df_x5 = pl.concat(copies)

    print(f"# Rendimiento - Medición {dt}\n")
    print(f"Población base: {df_full.height} productos.\n")

    escalas = [
        ("Muestra 60,000", df_60k, True),
        (f"Día completo ({df_full.height})", df_full, True),
        (f"Copia x5 ({df_x5.height})", df_x5, False),
    ]

    for label, df_data, do_universe in escalas:
        print(f"## {label}")
        ts = []
        for _ in range(5):
            t0 = time.perf_counter()
            _ = extract_v0(df_data.lazy()).collect()
            ts.append(time.perf_counter() - t0)
        med_ext = sorted(ts)[2]
        print(f"- extract_v0 (mediana de 5): {med_ext:.3f} s")

        if do_universe:
            con = duckdb.connect()
            con.execute("set threads=16")
            df_feats = extract_v0(df_data.lazy()).collect()
            t0 = time.perf_counter()
            counts = build_universe(con, df_feats)
            t_uni = time.perf_counter() - t0
            print(f"- build_universe: {t_uni:.2f} s")
            print(f"- conteo de zonas: {counts}")
        else:
            print("- build_universe: omitido (universo x5 no representativo)")

        usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        print(f"- Memoria máxima (ru_maxrss): {usage / 1024:.1f} MB\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluador del conjunto de referencia.")
    parser.add_argument("--division", choices=["entrenamiento", "calibracion", "test"], help="División a evaluar")
    parser.add_argument("--motor", choices=["v0", "v1"], default="v0", help="Motor a evaluar (v0 congelado o v1)")
    parser.add_argument("--motivo", default="", help="Motivo de la evaluación")
    parser.add_argument("--piloto", action="store_true", help="Generar informe piloto")
    parser.add_argument("--ronda", type=int, choices=[1, 2, 3], default=3, help="Ronda del piloto (1, 2 o 3)")
    parser.add_argument("--rendimiento", action="store_true", help="Medir rendimiento de extracción y universo")
    parser.add_argument("--verificar", action="store_true", help="Ejecutar comprobaciones previas sin calcular métricas")
    parser.add_argument("--dt", default="2026-11-15", help="Fecha para rendimiento")
    parser.add_argument("--fixtures", default="tests/fixtures/matching", help="Ruta a fixtures")
    parser.add_argument("--out", default="docs/referencia", help="Ruta de salida para reportes")

    args = parser.parse_args(argv)

    fixtures_dir = Path(args.fixtures)
    out_dir = Path(args.out)

    if args.verificar:
        verificar(fixtures_dir)
        return 0

    if args.rendimiento:
        run_rendimiento(Path("."), args.dt)
        return 0

    if args.piloto:
        rep = pilot_report(fixtures_dir, ronda=args.ronda)
        today = datetime.now(LIMA_TZ).strftime("%Y-%m-%d")
        out_dir.mkdir(parents=True, exist_ok=True)
        out_json = out_dir / f"piloto-ronda{args.ronda}-{today}.json"
        out_md = out_dir / f"piloto-ronda{args.ronda}-{today}.md"
        with out_json.open("w", encoding="utf-8") as f:
            json.dump(rep, f, indent=2, sort_keys=True)
        with out_md.open("w", encoding="utf-8") as f:
            f.write(f"# Informe Piloto Ronda {args.ronda} - {today}\n\n")
            if rep.get("pares"):
                f.write(f"- {rep['pares']}\n")
            f.write(f"- Pares etiquetados: {rep['pares_etiquetados']}\n")
            f.write(f"- Nombres etiquetados: {rep['nombres_etiquetados']}\n")
            f.write(f"- Proyección horas: {rep['horas_proyectadas']}\n")
            f.write("\n```json\n" + json.dumps(rep, indent=2) + "\n```\n")
        print(f"Informe piloto generado en {out_md}")
        return 0

    if not args.division:
        parser.error("Debe especificar --division, --piloto o --rendimiento.")

    metrics = evaluate(fixtures_dir, args.division, motor=args.motor)
    write_report(metrics, out_dir)

    if args.division == "test":
        # Registrar corrida de test en registro_test.jsonl
        hashes: dict[str, str | None] = {}
        for fn in TEST_HASH_FILES:
            fp = fixtures_dir / fn
            hashes[fn] = compute_file_sha256(fp) if fp.exists() else None
        record = {
            "ts": datetime.now(LIMA_TZ).isoformat(),
            "motor": args.motor,
            "baseline": metrics.get("baseline", BASELINE_VERSION),
            "motivo": args.motivo,
            "sha256_etiquetas": hashes,
            "resumen": metrics["A2"],
        }
        reg_file = fixtures_dir / "registro_test.jsonl"
        with reg_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
