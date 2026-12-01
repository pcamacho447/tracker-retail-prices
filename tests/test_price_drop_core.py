from __future__ import annotations

import ast
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
FORBIDDEN_TOP_LEVEL_ML = {
    "numpy",
    "pandas",
    "sklearn",
    "xgboost",
    "catboost",
    "tensorflow",
    "shap",
    "matplotlib",
}


def test_resolve_duckdb_path_precedence(tmp_path: Path) -> None:
    from scripts.ml.price_drop.config import resolve_duckdb_path

    cli_db = tmp_path / "cli.duckdb"
    env_db = tmp_path / "env.duckdb"
    assert resolve_duckdb_path(str(cli_db), repo_root=tmp_path, env={"RETAIL_DUCKDB_PATH": str(env_db)}) == cli_db
    assert resolve_duckdb_path(None, repo_root=tmp_path, env={"RETAIL_DUCKDB_PATH": str(env_db)}) == env_db
    assert resolve_duckdb_path(None, repo_root=tmp_path, env={}) == tmp_path / "data" / "historial.duckdb"


def test_pep420_no_scripts_ml_init_and_zero_ml_top_level_imports() -> None:
    assert not (ROOT_DIR / "scripts" / "ml" / "__init__.py").exists(), "scripts/ml/__init__.py must not exist (PEP 420)"
    core_files = [
        ROOT_DIR / "scripts" / "ml" / "price_drop" / "__init__.py",
        ROOT_DIR / "scripts" / "ml" / "price_drop" / "config.py",
    ]
    for path in core_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    assert top not in FORBIDDEN_TOP_LEVEL_ML, f"{path.name} imports {top} at top-level"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".", 1)[0]
                assert top not in FORBIDDEN_TOP_LEVEL_ML, f"{path.name} imports {top} at top-level"


def test_pr3_compat_files_and_makefile_line1() -> None:
    pyproject = (ROOT_DIR / "pyproject.toml").read_text(encoding="utf-8")
    assert "ml: heavy ML pipeline tests" in pyproject

    ml_req = (ROOT_DIR / "ml" / "requirements.txt").read_text(encoding="utf-8")
    assert "catboost" in ml_req and "xgboost" in ml_req

    gitignore = (ROOT_DIR / ".gitignore").read_text(encoding="utf-8")
    assert "\nmodels/\n" in gitignore

    makefile_lines = (ROOT_DIR / "Makefile").read_text(encoding="utf-8").splitlines()
    assert makefile_lines[0].startswith(".PHONY: verify verify-rust verify-py gate")
    makefile_text = "\n".join(makefile_lines)
    assert ".PHONY: price-drop-train price-drop-eval verify-price-drop-ml" in makefile_text
