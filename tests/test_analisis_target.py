from __future__ import annotations

from pathlib import Path


def test_analisis_requirements_does_not_modify_lock() -> None:
    lock = Path("requirements.lock.txt").read_text(encoding="utf-8")
    assert "seaborn" not in lock, "requirements.lock.txt debe permanecer limpio de dependencias pesadas de análisis"
    reqs = Path("analisis/requirements.txt").read_text(encoding="utf-8")
    for pkg in ("seaborn", "matplotlib", "plotly", "scipy", "statsmodels", "kaleido", "jupyterlab", "nbformat", "nbclient"):
        assert pkg in reqs


def test_makefile_has_analisis_target() -> None:
    mk = Path("Makefile").read_text(encoding="utf-8")
    assert "VENV_ANALISIS" in mk
    assert "\nanalisis:" in mk
    assert "analisis/construir_notebook.py" in mk
    assert "analisis/auditar_cifras.py" in mk
