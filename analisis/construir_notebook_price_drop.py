"""Convierte analisis/reporte_price_drop_7d.py a .ipynb, lo ejecuta y audita paridad SSOT."""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import nbformat
from jupyter_client.kernelspec import KernelSpecManager
from nbclient import NotebookClient

AQUI = Path(__file__).resolve().parent
REPO = AQUI.parent
FUENTE = AQUI / "reporte_price_drop_7d.py"
DESTINO = AQUI / "reporte_price_drop_7d.ipynb"
METRICS_PATH = REPO / "docs" / "ml" / "price_drop" / "metrics.json"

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


def _collect_outputs_text(nb: nbformat.NotebookNode) -> str:
    chunks: list[str] = []
    for c in nb.cells:
        if c.cell_type != "code":
            continue
        for o in c.get("outputs", []):
            if "text" in o:
                chunks.append(str(o["text"]))
            data = o.get("data", {})
            for k in ("text/plain", "text/html", "text/markdown"):
                if k in data:
                    chunks.append(str(data[k]))
    return "\n".join(chunks)


def main() -> int:
    nb = nbformat.v4.new_notebook()
    nb.cells = parsear_celdas(FUENTE.read_text(encoding="utf-8"))
    kernel_name = "retail-analisis" if "retail-analisis" in KernelSpecManager().find_kernel_specs() else "python3"
    nb.metadata["kernelspec"] = {
        "name": "retail-analisis",
        "display_name": "Python 3 (retail-analisis)",
        "language": "python",
    }
    nb.metadata["language_info"] = {"name": "python"}

    t0 = time.time()
    cliente = NotebookClient(nb, timeout=600, kernel_name=kernel_name, resources={"metadata": {"path": str(REPO)}})
    cliente.execute()
    nbformat.write(nb, DESTINO)

    errores = [c for c in nb.cells if c.cell_type == "code" for o in c.get("outputs", []) if o.get("output_type") == "error"]
    n_code = sum(c.cell_type == "code" for c in nb.cells)

    metrics = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    out_text = _collect_outputs_text(nb)
    for token in (
        str(metrics["regime"]),
        str(metrics["best_model"]),
        f"{metrics['dataset_audit']['n_labeled_rows']:,}",
    ):
        if token not in out_text:
            print(f"ERROR SSOT: falta '{token}' en salidas del notebook.", file=sys.stderr)
            return 1

    print(
        f"Notebook ejecutado: {DESTINO.relative_to(REPO)} | celdas={len(nb.cells)} "
        f"(código={n_code}) | errores={len(errores)} | {time.time() - t0:.1f} s"
    )
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main())
