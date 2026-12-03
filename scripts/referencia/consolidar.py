"""Consolidación de etiquetas vigentes y análisis de desacuerdos."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from scripts.referencia.etiquetar import (
    load_labels,
    resumen_respuesta as resumen_respuesta,
)


def grupos_y_respuestas(fixtures: Path) -> dict[str, dict[str, Any]]:
    """Agrupa pares por original y recolecta respuestas esperadas de cada grupo."""
    all_items: dict[str, dict[str, Any]] = {}
    for div in ("entrenamiento", "calibracion", "test"):
        p = fixtures / f"pares_{div}.jsonl"
        if p.exists():
            with p.open("r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        it = json.loads(line)
                        all_items[it["item_id"]] = it

    # Identificar originales y sus repeticiones
    grupos: dict[str, list[str]] = {}
    for iid, it in all_items.items():
        orig = it.get("rep_of") or iid
        if orig not in grupos:
            grupos[orig] = [orig]
        if orig != iid and iid not in grupos[orig]:
            grupos[orig].append(iid)

    rev_path = fixtures / "revision_pares.json"
    revision_items: set[str] = set()
    if rev_path.exists():
        rev_data = json.loads(rev_path.read_text(encoding="utf-8"))
        for it in rev_data.get("items", []):
            revision_items.add(it["item_id"])

    ter_path = fixtures / "tercera_pares.json"
    tercera_items: set[str] = set()
    if ter_path.exists():
        ter_data = json.loads(ter_path.read_text(encoding="utf-8"))
        for it in ter_data.get("items", []):
            tercera_items.add(it["item_id"])

    labels_pri = load_labels(fixtures / "etiquetas_pares.jsonl")
    labels_rev = load_labels(fixtures / "etiquetas_pares_revision.jsonl")
    labels_ter = load_labels(fixtures / "etiquetas_pares_tercera.jsonl")

    res: dict[str, dict[str, Any]] = {}
    for orig, ids in grupos.items():
        respuestas: list[dict[str, Any]] = []
        for iid in ids:
            # 1. Primera pasada
            r_pri = labels_pri.get(iid)
            respuestas.append({
                "pasada": "primera",
                "item_id": iid,
                "etiqueta": r_pri.get("etiqueta") if r_pri else None,
                "atributos": r_pri.get("atributos", []) if r_pri else [],
                "ts": r_pri.get("ts") if r_pri else None,
            })
            # 2. Revisión si está en revision_pares.json
            if iid in revision_items:
                r_rev = labels_rev.get(iid)
                respuestas.append({
                    "pasada": "revision",
                    "item_id": iid,
                    "etiqueta": r_rev.get("etiqueta") if r_rev else None,
                    "atributos": r_rev.get("atributos", []) if r_rev else [],
                    "ts": r_rev.get("ts") if r_rev else None,
                })
            # 3. Tercera si está en tercera_pares.json
            if iid in tercera_items:
                r_ter = labels_ter.get(iid)
                respuestas.append({
                    "pasada": "tercera",
                    "item_id": iid,
                    "etiqueta": r_ter.get("etiqueta") if r_ter else None,
                    "atributos": r_ter.get("atributos", []) if r_ter else [],
                    "ts": r_ter.get("ts") if r_ter else None,
                })

        # Ordenar respuestas por ts
        respuestas.sort(key=lambda r: (r.get("ts") is None, r.get("ts") or ""))
        res[orig] = {
            "ids": ids,
            "respuestas": respuestas,
        }

    return res


def etiquetas_vigentes(fixtures: Path) -> dict[str, dict[str, Any]]:
    """Devuelve para cada par de la referencia: {'etiqueta', 'atributos', 'fuente', 'motivo_pendiente'}."""
    grupos = grupos_y_respuestas(fixtures)
    labels_adj = load_labels(fixtures / "etiquetas_pares_adjudicacion.jsonl")

    item_to_orig: dict[str, str] = {}
    for orig, g in grupos.items():
        for iid in g["ids"]:
            item_to_orig[iid] = orig

    all_pairs: list[str] = []
    for div in ("entrenamiento", "calibracion", "test"):
        p = fixtures / f"pares_{div}.jsonl"
        if p.exists():
            with p.open("r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        it = json.loads(line)
                        all_pairs.append(it["item_id"])

    res: dict[str, dict[str, Any]] = {}
    for item_id in all_pairs:
        orig = item_to_orig.get(item_id, item_id)
        grp = grupos.get(orig, {"ids": [item_id], "respuestas": []})

        if item_id in labels_adj:
            rec = labels_adj[item_id]
            res[item_id] = {
                "etiqueta": rec.get("etiqueta"),
                "atributos": rec.get("atributos", []),
                "fuente": "adjudicacion",
                "motivo_pendiente": None,
            }
            continue

        respuestas = grp["respuestas"]
        has_missing = any(r["etiqueta"] is None for r in respuestas)
        etiquetas_set = {r["etiqueta"] for r in respuestas if r["etiqueta"] is not None}

        if has_missing:
            res[item_id] = {
                "etiqueta": None,
                "atributos": [],
                "fuente": "pendiente",
                "motivo_pendiente": "falta_respuesta",
            }
        elif len(etiquetas_set) > 1:
            res[item_id] = {
                "etiqueta": None,
                "atributos": [],
                "fuente": "pendiente",
                "motivo_pendiente": "desacuerdo",
            }
        elif len(respuestas) == 1:
            r = respuestas[0]
            res[item_id] = {
                "etiqueta": r["etiqueta"],
                "atributos": r.get("atributos", []),
                "fuente": "primera",
                "motivo_pendiente": None,
            }
        else:
            etq = next(iter(etiquetas_set))
            item_resps = [r for r in respuestas if r["item_id"] == item_id]
            attrs = item_resps[-1].get("atributos", []) if item_resps else []
            res[item_id] = {
                "etiqueta": etq,
                "atributos": attrs,
                "fuente": "acuerdo",
                "motivo_pendiente": None,
            }

    return res


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Consolidación de etiquetas de pares.")
    parser.add_argument("--fixtures", default="tests/fixtures/matching", help="Ruta a fixtures")
    args = parser.parse_args(argv)

    fx = Path(args.fixtures)
    vig = etiquetas_vigentes(fx)

    conteos_fuente: dict[str, int] = {}
    conteos_etq: dict[str, int] = {}
    conteos_motivo: dict[str, int] = {}
    for rec in vig.values():
        f = rec["fuente"]
        conteos_fuente[f] = conteos_fuente.get(f, 0) + 1
        e = str(rec["etiqueta"])
        conteos_etq[e] = conteos_etq.get(e, 0) + 1
        m = rec.get("motivo_pendiente")
        if m:
            conteos_motivo[m] = conteos_motivo.get(m, 0) + 1

    print("Etiquetas vigentes por fuente:")
    for f in ("primera", "acuerdo", "adjudicacion", "pendiente"):
        print(f"  {f}: {conteos_fuente.get(f, 0)}")

    print("\nMotivo de pendientes:")
    for m in ("falta_respuesta", "desacuerdo"):
        print(f"  {m}: {conteos_motivo.get(m, 0)}")

    print("\nEtiquetas vigentes por valor:")
    for e in ("MATCH", "NON_MATCH", "UNCERTAIN", "None"):
        print(f"  {e}: {conteos_etq.get(e, 0)}")

    # Análisis de cambio entre primera y revisión
    rev_path = fx / "revision_pares.json"
    if rev_path.exists():
        rev_data = json.loads(rev_path.read_text(encoding="utf-8"))
        labels_pri = load_labels(fx / "etiquetas_pares.jsonl")
        labels_rev = load_labels(fx / "etiquetas_pares_revision.jsonl")

        cambios_senal = 0
        total_senal = 0
        cambios_azar = 0
        total_azar = 0

        for it in rev_data.get("items", []):
            iid = it["item_id"]
            if iid in labels_pri and iid in labels_rev:
                cambio = labels_pri[iid].get("etiqueta") != labels_rev[iid].get("etiqueta")
                if "azar" in it.get("motivos", []):
                    total_azar += 1
                    if cambio:
                        cambios_azar += 1
                else:
                    total_senal += 1
                    if cambio:
                        cambios_senal += 1

        print("\nCambio entre primera y revisión:")
        pct_senal = (cambios_senal / total_senal * 100) if total_senal else 0.0
        pct_azar = (cambios_azar / total_azar * 100) if total_azar else 0.0
        print(f"  Pares con señal: {cambios_senal}/{total_senal} ({pct_senal:.1f} %)")
        print(f"  Pares de azar:   {cambios_azar}/{total_azar} ({pct_azar:.1f} %)")

    # Análisis de cambio entre revisión y tercera
    ter_path = fx / "tercera_pares.json"
    if ter_path.exists():
        ter_data = json.loads(ter_path.read_text(encoding="utf-8"))
        labels_rev = load_labels(fx / "etiquetas_pares_revision.jsonl")
        labels_ter = load_labels(fx / "etiquetas_pares_tercera.jsonl")

        cambios_ter = 0
        total_ter = 0
        for it in ter_data.get("items", []):
            iid = it["item_id"]
            if iid in labels_rev and iid in labels_ter:
                total_ter += 1
                if labels_rev[iid].get("etiqueta") != labels_ter[iid].get("etiqueta"):
                    cambios_ter += 1

        print("\nCambio entre revisión y tercera:")
        pct_ter = (cambios_ter / total_ter * 100) if total_ter else 0.0
        print(f"  Pares en tercera: {cambios_ter}/{total_ter} ({pct_ter:.1f} %)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
