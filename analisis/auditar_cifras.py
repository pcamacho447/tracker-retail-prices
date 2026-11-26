"""Verifica que las cifras clave citadas en el reporte Markdown coincidan con cifras.json."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CIFRAS_PATH = REPO / "docs" / "analisis" / "assets" / "cifras.json"
REPORTE_PATH = REPO / "docs" / "analisis" / "reporte-precios-retail-pe.md"


def main() -> int:
    cifras = json.loads(CIFRAS_PATH.read_text(encoding="utf-8"))
    texto = REPORTE_PATH.read_text(encoding="utf-8")
    faltantes = []
    # Verifica que todas las etiquetas explícitas <!-- cifra:CLAVE --> coincidan con cifras.json
    for m in re.finditer(r"<!--\s*cifra:([a-zA-Z0-9_]+)(?:\s*=\s*([^>]+))?\s*-->", texto):
        clave, esperado = m.group(1), (m.group(2) or "").strip()
        if clave not in cifras:
            faltantes.append(f"Clave desconocida: {clave}")
        elif esperado and str(cifras[clave]) != esperado:
            faltantes.append(f"Desajuste {clave}: markdown={esperado} vs json={cifras[clave]}")

    # Verifica que cada figura referenciada exista en docs/analisis/assets/
    for m in re.finditer(r"!\[[^\]]*\]\((assets/[^)]+)\)", texto):
        ruta = REPORTE_PATH.parent / m.group(1)
        if not ruta.exists():
            faltantes.append(f"Imagen faltante: {ruta.relative_to(REPO)}")

    for m in re.finditer(r"\((assets/[^)]+\.html)\)", texto):
        ruta = REPORTE_PATH.parent / m.group(1)
        if not ruta.exists():
            faltantes.append(f"HTML interactivo faltante: {ruta.relative_to(REPO)}")

    if faltantes:
        for f in faltantes:
            print("ERROR:", f)
        return 1
    print(f"Auditoría OK: {len(cifras)} cifras disponibles, imágenes y enlaces verificados.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
