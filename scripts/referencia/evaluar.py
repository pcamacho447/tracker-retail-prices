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

from scripts.referencia.baseline_v0 import BASELINE_VERSION, load_day, extract_v0
from scripts.referencia.estadistica import (
    wilson,
    weighted_proportion,
    cohen_kappa,
    auc,
    precision_verdict,
)
from scripts.referencia.etiquetar import load_labels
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


def evaluate(fixtures: Path, division: str) -> dict[str, Any]:
    """Evalúa la división dada."""
    verify_fixtures_integrity(fixtures)

    # Cargar etiquetas
    labels_p = fixtures / "etiquetas_pares.jsonl"
    labels_n_p = fixtures / "etiquetas_nombres.jsonl"

    labels_pares = load_labels(labels_p)
    labels_nombres = load_labels(labels_n_p)

    # Cargar pares de la división
    pairs_file = fixtures / f"pares_{division}.jsonl"
    pairs = []
    with pairs_file.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                pairs.append(json.loads(line))

    # Cargar nombres de la división
    names_file = fixtures / f"nombres_{division}.jsonl"
    names = []
    with names_file.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                names.append(json.loads(line))

    # Cargar todos los item_ids válidos para verificar que no haya etiquetas con id desconocido
    all_valid_p_ids = set()
    for d in ("entrenamiento", "calibracion", "test"):
        pf = fixtures / f"pares_{d}.jsonl"
        if pf.exists():
            with pf.open("r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        all_valid_p_ids.add(json.loads(line)["item_id"])

    for l_id in labels_pares:
        if l_id not in all_valid_p_ids:
            raise SystemExit(f"Error: Etiqueta con item_id desconocido en pares: '{l_id}'")

    # Si es test, verificar que no falte ninguna etiqueta
    if division == "test":
        missing_p = [p["item_id"] for p in pairs if p["item_id"] not in labels_pares]
        missing_n = [n["item_id"] for n in names if n["item_id"] not in labels_nombres]
        if missing_p or missing_n:
            raise SystemExit(f"Error: Faltan etiquetas de test. Pares: {len(missing_p)}, Nombres: {len(missing_n)}")


    # Anotar etiquetas en pairs
    for p in pairs:
        lbl = labels_pares.get(p["item_id"])
        if lbl:
            p["etiqueta"] = lbl.get("etiqueta")
            p["atributo_error"] = lbl.get("atributo")
        else:
            p["etiqueta"] = "SIN_ETIQUETA"
            p["atributo_error"] = None

    # Anotar decisión v0
    for p in pairs:
        p["decision_v0"] = decide_v0(p)

    # 1. Métrica A1: pares NON_MATCH con decisión N1 o N2
    a1_errors = defaultdict(list)
    for p in pairs:
        if p["decision_v0"] in ("N1", "N2") and p.get("etiqueta") == "NON_MATCH":
            attr = p.get("atributo_error") or "desconocido"
            a1_errors[attr].append(p["item_id"])

    a1_dictamen = "CUMPLE" if len(a1_errors) == 0 else "NO CUMPLE"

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

    # 3. Consistencia: acuerdo y kappa en repeticiones
    rep_pairs = [p for p in pairs if p.get("rep_of")]
    orig_map = {p["item_id"]: p for p in pairs if not p.get("rep_of")}

    rep_etiquetas = []
    orig_etiquetas = []
    for r in rep_pairs:
        orig = orig_map.get(r["rep_of"])
        if orig and r.get("etiqueta") != "SIN_ETIQUETA" and orig.get("etiqueta") != "SIN_ETIQUETA":
            rep_etiquetas.append(r["etiqueta"])
            orig_etiquetas.append(orig["etiqueta"])

    kappa = cohen_kappa(rep_etiquetas, orig_etiquetas) if rep_etiquetas else 1.0

    return {
        "division": division,
        "A1": {
            "dictamen": a1_dictamen,
            "errores_por_atributo": {k: len(v) for k, v in a1_errors.items()},
        },
        "A2": {
            "dictamen": dictamen_a2,
            "niveles": results_a2,
        },
        "consistencia": {
            "n_repeticiones": len(rep_etiquetas),
            "kappa": kappa,
        },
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
        labels_p = fixtures_dir / "etiquetas_pares.jsonl"
        h = compute_file_sha256(labels_p)
        record = {
            "ts": datetime.now(LIMA_TZ).isoformat(),
            "baseline": BASELINE_VERSION,
            "motivo": args.motivo,
            "sha256_etiquetas": h,
            "resumen": metrics["A2"],
        }
        reg_file = fixtures_dir / "registro_test.jsonl"
        with reg_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
