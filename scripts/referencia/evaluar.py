"""Evaluador del conjunto de referencia y métricas de línea base."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import resource
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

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
    ZONAS,
    PAREJAS,
    CATEGORIAS,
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


def fit_fs(rows: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Estima pesos de Fellegi-Sunter solo con pares de entrenamiento sin UNCERTAIN."""
    # Filtrar solo MATCH y NON_MATCH
    train_rows = [r for r in rows if r.get("etiqueta") in ("MATCH", "NON_MATCH")]
    if not train_rows:
        return {}

    w_match_total = sum(1.0 / r["pi"] for r in train_rows if r["etiqueta"] == "MATCH")
    w_non_match_total = sum(1.0 / r["pi"] for r in train_rows if r["etiqueta"] == "NON_MATCH")

    attrs = ["g_marca", "g_contenido", "g_pack", "g_nucleo", "g_envase", "g_cabeza"]

    weights: dict[str, dict[str, float]] = {}

    for attr in attrs:
        levels = set(r.get(attr) for r in train_rows if r.get(attr) is not None)
        L = len(levels) or 1
        weights[attr] = {}
        for lvl in levels:
            w_m_l = sum(1.0 / r["pi"] for r in train_rows if r["etiqueta"] == "MATCH" and r.get(attr) == lvl)
            w_u_l = sum(1.0 / r["pi"] for r in train_rows if r["etiqueta"] == "NON_MATCH" and r.get(attr) == lvl)
            m_l = (w_m_l + 0.5) / (w_match_total + 0.5 * L) if w_match_total > 0 else 0.5
            u_l = (w_u_l + 0.5) / (w_non_match_total + 0.5 * L) if w_non_match_total > 0 else 0.5
            weights[attr][lvl] = math.log2(m_l / u_l)

    return weights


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
    s = strip_accents(val.lower())
    import re
    s = re.sub(r"[^a-z0-9]+", "", s)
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
    if rec.get("contenido_es") == "c" and rec.get("unidades") is not None:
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
    matches_rep_p = sum(1 for a, b in zip(rep_etq, orig_etq) if a == b)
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


def evaluate(fixtures: Path, division: str) -> dict[str, Any]:
    """Evalúa la división dada."""
    verify_fixtures_integrity(fixtures)
    verify_unknown_label_ids(fixtures)

    # Cargar etiquetas vigentes de pares y etiquetas de nombres
    vigentes_pares = etiquetas_vigentes(fixtures)
    labels_n_p = fixtures / "etiquetas_nombres.jsonl"
    labels_nombres = load_labels(labels_n_p)

    # Cargar pares de las tres divisiones con rasgos recalculados y verificar zonas
    pairs_by_div, _ = _load_all_pairs_and_verify_zones(fixtures)
    pairs = pairs_by_div.get(division, [])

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
        v = vigentes_pares.get(p["item_id"], {"etiqueta": None, "atributos": [], "fuente": "pendiente", "motivo_pendiente": "falta_respuesta"})
        fuente = v.get("fuente", "pendiente")
        fuentes_count[fuente] = fuentes_count.get(fuente, 0) + 1
        if fuente == "pendiente" or v.get("etiqueta") is None:
            mot = v.get("motivo_pendiente") or "falta_respuesta"
            pendientes_count[mot] = pendientes_count.get(mot, 0) + 1
            p["etiqueta"] = "SIN_ETIQUETA"
            p["atributos_error"] = []
            p["fuente_etiqueta"] = "pendiente"
        else:
            p["etiqueta"] = v["etiqueta"]
            attrs = v.get("atributos") or []
            p["atributos_error"] = list(attrs)
            p["fuente_etiqueta"] = fuente

    # Si es test, verificar que no falte ninguna etiqueta ni haya pendientes
    if division == "test":
        missing_p = [p["item_id"] for p in pairs if p["etiqueta"] == "SIN_ETIQUETA"]
        missing_n = [n["item_id"] for n in names if n["item_id"] not in labels_nombres]
        if missing_p or missing_n:
            raise SystemExit(
                f"Error: Faltan etiquetas o hay pendientes en test. Pares pendientes: {len(missing_p)}, Nombres sin etiqueta: {len(missing_n)}"
            )

    # Anotar decisión v0
    for p in pairs:
        p["decision_v0"] = decide_v0(p)

    # 1. Métrica A1: pares NON_MATCH con decisión N1 o N2 (cuenta una vez por cada atributo)
    a1_errors = defaultdict(list)
    a1_total_pares = 0
    for p in pairs:
        if p["decision_v0"] in ("N1", "N2") and p.get("etiqueta") == "NON_MATCH":
            a1_total_pares += 1
            attrs = p.get("atributos_error") or []
            if not attrs:
                a1_errors["desconocido"].append(p["item_id"])
            else:
                for attr in attrs:
                    a1_errors[attr].append(p["item_id"])

    a1_dictamen = "CUMPLE" if a1_total_pares == 0 else "NO CUMPLE"

    # 2. Métrica A2: Precisión de N1 y N2
    # Estricta: solo MATCH es acierto
    # No estricta: excluye UNCERTAIN
    results_a2 = {}
    for nivel, zona in (("N1", "Z1"), ("N2", "Z3")):
        nivel_pairs = [p for p in pairs if p.get("zona") == zona and p.get("decision_v0") == nivel and p.get("etiqueta") != "SIN_ETIQUETA"]
        hits_strict = [p["etiqueta"] == "MATCH" for p in nivel_pairs]
        weights = [1.0 / p["pi"] for p in nivel_pairs]

        p_strict, n_eff = weighted_proportion(hits_strict, weights)
        k_ok = p_strict * n_eff
        verdict = precision_verdict(k_ok, n_eff)

        results_a2[nivel] = {
            "n_evaluados": len(nivel_pairs),
            "p_ponderada": p_strict,
            "n_efectivo": n_eff,
            "veredicto": verdict,
        }

    # Dictamen general A2
    dictamen_a2 = "CUMPLE"
    for lvl in ("N1", "N2"):
        v = results_a2[lvl]["veredicto"]
        if v == "NO CUMPLE":
            dictamen_a2 = "NO CUMPLE"
            break
        if v == "EVIDENCIA INSUFICIENTE":
            dictamen_a2 = "EVIDENCIA INSUFICIENTE"

    # 3. Consistencia a ciegas sobre todas las divisiones
    consistencia = compute_blind_consistency(fixtures)

    return {
        "division": division,
        "fuentes": fuentes_count,
        "pendientes": pendientes_count,
        "A1": {
            "dictamen": a1_dictamen,
            "errores_por_atributo": {k: len(v) for k, v in a1_errors.items()},
        },
        "A2": {
            "dictamen": dictamen_a2,
            "niveles": results_a2,
        },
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
    por_zona = defaultdict(lambda: {"MATCH": 0, "NON_MATCH": 0, "UNCERTAIN": 0, "atributos": defaultdict(int)})
    por_pareja = defaultdict(lambda: {"MATCH": 0, "NON_MATCH": 0, "UNCERTAIN": 0, "atributos": defaultdict(int)})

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
    forzado_por_campo = defaultdict(int)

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
            for f in rec.get("forzado") or []:
                forzado_por_campo[f] += 1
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
            for f in rec.get("forzado") or []:
                forzado_por_campo[f] += 1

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

def write_report(metrics: dict[str, Any], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    today = datetime.now(LIMA_TZ).strftime("%Y-%m-%d")
    div = metrics.get("division", "reporte")
    out_json = out_dir / f"metricas-{div}-{today}.json"
    out_md = out_dir / f"metricas-{div}-{today}.md"

    with out_json.open("w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, sort_keys=True)

    with out_md.open("w", encoding="utf-8") as f:
        f.write(f"# Métricas de Referencia - División: {div}\n\n")
        f.write(f"Fecha: {today}\n\n")
        f.write("```json\n" + json.dumps(metrics, indent=2) + "\n```\n")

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
    parser.add_argument("--motivo", default="", help="Motivo de la evaluación")
    parser.add_argument("--piloto", action="store_true", help="Generar informe piloto")
    parser.add_argument("--ronda", type=int, choices=[1, 2, 3], default=3, help="Ronda del piloto (1, 2 o 3)")
    parser.add_argument("--rendimiento", action="store_true", help="Medir rendimiento de extracción y universo")
    parser.add_argument("--dt", default="2026-11-15", help="Fecha para rendimiento")
    parser.add_argument("--fixtures", default="tests/fixtures/matching", help="Ruta a fixtures")
    parser.add_argument("--out", default="docs/referencia", help="Ruta de salida para reportes")

    args = parser.parse_args(argv)

    fixtures_dir = Path(args.fixtures)
    out_dir = Path(args.out)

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

    metrics = evaluate(fixtures_dir, args.division)
    write_report(metrics, out_dir)

    if args.division == "test":
        # Registrar corrida de test en registro_test.jsonl
        hashes: dict[str, str | None] = {}
        for fn in TEST_HASH_FILES:
            fp = fixtures_dir / fn
            hashes[fn] = compute_file_sha256(fp) if fp.exists() else None
        record = {
            "ts": datetime.now(LIMA_TZ).isoformat(),
            "baseline": BASELINE_VERSION,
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
