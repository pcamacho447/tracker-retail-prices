"""Selección de pares para la segunda revisión a ciegas."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from scripts.referencia.muestreo import stable_key
from scripts.referencia.etiquetar import load_labels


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

    for item_id, it in items.items():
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Selección de pares para segunda revisión.")
    parser.add_argument("--fixtures", default="tests/fixtures/matching", help="Ruta a fixtures")
    args = parser.parse_args(argv)

    fx = Path(args.fixtures)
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

    items: dict[str, dict[str, Any]] = {}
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
