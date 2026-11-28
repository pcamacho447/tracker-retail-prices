"""Selección de pares para la segunda revisión a ciegas."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from scripts.referencia.muestreo import stable_key
from scripts.referencia.etiquetar import load_labels, palabras_por_lado


def seleccionar(
    items: dict[str, dict[str, Any]],
    etiquetas: dict[str, dict[str, Any]],
    sha256_primera_pasada: str = "",
) -> dict[str, Any]:
    """Selecciona pares con señales de proceso o por azar para la segunda revisión."""
    # 1. Identificar desacuerdos en repeticiones
    rep_desacuerdo: set[str] = set()
    for item_id, it in items.items():
        orig_id = it.get("rep_of")
        if orig_id and orig_id in etiquetas and item_id in etiquetas:
            etq_rep = etiquetas[item_id].get("etiqueta")
            etq_orig = etiquetas[orig_id].get("etiqueta")
            if etq_rep != etq_orig:
                rep_desacuerdo.add(item_id)
                rep_desacuerdo.add(orig_id)

    # 2. Asignar señales
    motivos_por_item: dict[str, list[str]] = {}
    c_ninguna = 0
    c_rapida = 0
    c_repeticion = 0

    for item_id, _it in items.items():
        lbl = etiquetas.get(item_id)
        if not lbl:
            continue
        senales = []
        if lbl.get("confirmacion") == "ninguna":
            senales.append("ninguna")
            c_ninguna += 1
        if lbl.get("segundos", 999) < 3:
            senales.append("rapida")
            c_rapida += 1
        if item_id in rep_desacuerdo:
            senales.append("repeticion")
            c_repeticion += 1

        if senales:
            motivos_por_item[item_id] = senales

    # 3. Pares por azar (entre los que no tienen ninguna señal)
    sin_senal = [
        item_id
        for item_id in items
        if item_id in etiquetas and item_id not in motivos_por_item
    ]
    sin_senal.sort(key=lambda iid: stable_key(f"azar|{iid}"))
    elegidos_azar = sin_senal[:100]

    for iid in elegidos_azar:
        motivos_por_item[iid] = ["azar"]

    con_senal_count = len(motivos_por_item) - len(elegidos_azar)

    # 4. Ordenar cola de revisión por stable_key(revision|item_id)
    todos_elegidos = sorted(
        motivos_por_item.keys(),
        key=lambda iid: stable_key(f"revision|{iid}"),
    )

    items_list = [{"item_id": iid, "motivos": motivos_por_item[iid]} for iid in todos_elegidos]

    return {
        "sha256_primera_pasada": sha256_primera_pasada,
        "regla": "Pares con confirmacion=='ninguna', segundos<3, desacuerdo de repetición o azar (100)",
        "conteos": {
            "ninguna": c_ninguna,
            "rapida": c_rapida,
            "repeticion": c_repeticion,
            "con_senal": con_senal_count,
            "azar": len(elegidos_azar),
            "total": len(items_list),
        },
        "items": items_list,
    }


def seleccionar_tercera(
    items: dict[str, dict[str, Any]],
    primera: dict[str, dict[str, Any]],
    revision: dict[str, dict[str, Any]],
    sha256_primera: str = "",
    sha256_revision: str = "",
) -> dict[str, Any]:
    """Selecciona pares con palabras de un solo lado y respuesta MATCH en primera o revisión."""
    candidatos = []
    for item_id, it in items.items():
        izq, der = palabras_por_lado(it)
        if not izq and not der:
            continue
        etq_pri = primera.get(item_id, {}).get("etiqueta")
        etq_rev = revision.get(item_id, {}).get("etiqueta")
        if etq_pri == "MATCH" or etq_rev == "MATCH":
            candidatos.append(item_id)

    candidatos.sort(key=lambda iid: stable_key(f"tercera|{iid}"))
    items_list = [{"item_id": iid} for iid in candidatos]

    return {
        "sha256_primera_pasada": sha256_primera,
        "sha256_revision": sha256_revision,
        "regla": "Pares con palabras de un solo lado y al menos una respuesta 'es el mismo' (primera o revisión)",
        "conteos": {"total": len(items_list)},
        "items": items_list,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Selección de pares para segunda o tercera revisión.")
    parser.add_argument("--fixtures", default="tests/fixtures/matching", help="Ruta a fixtures")
    parser.add_argument("--tercera", action="store_true", help="Selección para tercera revisión")
    args = parser.parse_args(argv)

    fx = Path(args.fixtures)

    if args.tercera:
        target = fx / "tercera_pares.json"
        if target.exists():
            print(f"El archivo {target} ya existe. Saliendo sin sobrescribir.")
            return 1

        rev_path = fx / "revision_pares.json"
        if not rev_path.exists():
            print(f"No existe {rev_path}.")
            return 1

        etq_pri_path = fx / "etiquetas_pares.jsonl"
        etq_rev_path = fx / "etiquetas_pares_revision.jsonl"
        if not etq_pri_path.exists() or not etq_rev_path.exists():
            print("Faltan archivos de etiquetas.")
            return 1

        rev_data = json.loads(rev_path.read_text(encoding="utf-8"))
        etiquetas_rev = load_labels(etq_rev_path)
        missing_rev = [it["item_id"] for it in rev_data.get("items", []) if it["item_id"] not in etiquetas_rev]
        if missing_rev:
            print("Faltan respuestas de la revisión.")
            return 1

        sha256_pri = hashlib.sha256(etq_pri_path.read_bytes()).hexdigest()
        sha256_rev = hashlib.sha256(etq_rev_path.read_bytes()).hexdigest()
        etiquetas_pri = load_labels(etq_pri_path)

        items: dict[str, dict[str, Any]] = {}
        for div in ("entrenamiento", "calibracion", "test"):
            p = fx / f"pares_{div}.jsonl"
            if p.exists():
                with p.open("r", encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            it = json.loads(line)
                            items[it["item_id"]] = it

        res = seleccionar_tercera(
            items,
            etiquetas_pri,
            etiquetas_rev,
            sha256_primera=sha256_pri,
            sha256_revision=sha256_rev,
        )
        target.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"total {res['conteos']['total']}")
        return 0

    target = fx / "revision_pares.json"
    if target.exists():
        print(f"El archivo {target} ya existe. Saliendo sin sobrescribir.")
        return 1

    etq_path = fx / "etiquetas_pares.jsonl"
    if not etq_path.exists():
        print(f"No existe {etq_path}.")
        return 1

    sha256 = hashlib.sha256(etq_path.read_bytes()).hexdigest()
    etiquetas = load_labels(etq_path)

    items = {}
    for div in ("entrenamiento", "calibracion", "test"):
        p = fx / f"pares_{div}.jsonl"
        if p.exists():
            with p.open("r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        it = json.loads(line)
                        items[it["item_id"]] = it

    res = seleccionar(items, etiquetas, sha256_primera_pasada=sha256)

    target.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    c = res["conteos"]
    print(f"ninguna {c['ninguna']}")
    print(f"rapida {c['rapida']}")
    print(f"repeticion {c['repeticion']}")
    print(f"con_senal {c['con_senal']}")
    print(f"azar {c['azar']}")
    print(f"total {c['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
