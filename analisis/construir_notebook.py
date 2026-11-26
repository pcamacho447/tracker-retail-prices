"""Convierte la fuente *percent* del reporte a .ipynb y la ejecuta de principio a fin.

Uso (desde la raíz del repo, con el entorno aislado de análisis):

    /tmp/venv-analisis-retail/bin/python analisis/construir_notebook.py

- Fuente:  analisis/reporte_precios_retail_pe.py  (celdas `# %%` y `# %% [markdown]`)
- Salida:  analisis/reporte_precios_retail_pe.ipynb (ejecutado, con salidas)
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

import nbformat
from nbclient import NotebookClient

AQUI = Path(__file__).resolve().parent
REPO = AQUI.parent
FUENTE = AQUI / "reporte_precios_retail_pe.py"
DESTINO = AQUI / "reporte_precios_retail_pe.ipynb"

_MARCA = re.compile(r"^# %%(?P<md> \[markdown\])?\s*$")


def parsear_celdas(texto: str) -> list[nbformat.NotebookNode]:
    celdas: list[nbformat.NotebookNode] = []
    tipo, buffer = None, []

    def volcar() -> None:
        if tipo is None:
            return
        cuerpo = "\n".join(buffer).strip("\n")
        if tipo == "markdown":
            lineas = [re.sub(r"^# ?", "", ln) for ln in cuerpo.splitlines()]
            celdas.append(nbformat.v4.new_markdown_cell("\n".join(lineas)))
        elif cuerpo.strip():
            celdas.append(nbformat.v4.new_code_cell(cuerpo))

    for linea in texto.splitlines():
        m = _MARCA.match(linea)
        if m:
            volcar()
            tipo, buffer = ("markdown" if m.group("md") else "code"), []
        elif tipo is not None:
            buffer.append(linea)
    volcar()
    return celdas


def main() -> int:
    nb = nbformat.v4.new_notebook()
    nb.cells = parsear_celdas(FUENTE.read_text(encoding="utf-8"))
    nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3 (venv-analisis-retail)", "language": "python"}
    nb.metadata["language_info"] = {"name": "python"}
    t0 = time.time()
    cliente = NotebookClient(nb, timeout=1800, kernel_name="python3", resources={"metadata": {"path": str(REPO)}})
    cliente.execute()
    nbformat.write(nb, DESTINO)
    errores = [c for c in nb.cells if c.cell_type == "code" for o in c.get("outputs", []) if o.get("output_type") == "error"]
    n_code = sum(c.cell_type == "code" for c in nb.cells)
    print(f"Notebook ejecutado: {DESTINO.relative_to(REPO)} | celdas={len(nb.cells)} (código={n_code}) | errores={len(errores)} | {time.time() - t0:.1f} s")
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main())
