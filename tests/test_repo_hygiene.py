from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent


def test_portfolio_files_exist() -> None:
    for rel in (
        "README.md",
        "LICENSE",
        "pyproject.toml",
    ):
        assert (ROOT_DIR / rel).exists(), f"Falta archivo obligatorio: {rel}"

    assert "MIT License" in (ROOT_DIR / "LICENSE").read_text(encoding="utf-8")


def test_only_root_readme_md_and_no_notebooks_tracked() -> None:
    proc = subprocess.run(
        ["git", "ls-files", "*.md", "*.ipynb"],
        cwd=ROOT_DIR,
        text=True,
        capture_output=True,
        check=True,
    )
    tracked = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    assert tracked == ["README.md"], f"Solo README.md debe estar rastreado entre .md/.ipynb: {tracked}"


def test_no_personal_home_paths_in_tracked_files() -> None:
    needle = "balon" + "zifer"
    proc = subprocess.run(
        ["git", "grep", "-n", "-I", needle],
        cwd=ROOT_DIR,
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 1, f"Rutas personales encontradas:\n{proc.stdout}"


def test_github_actions_ci_workflow() -> None:
    ci_path = ROOT_DIR / ".github" / "workflows" / "ci.yml"
    assert ci_path.exists(), ".github/workflows/ci.yml debe existir"
    ci_text = ci_path.read_text(encoding="utf-8")
    for token in (
        "requirements.lock.txt",
        "pytest -q",
        "working-directory: rust-ingestor",
        "cargo fmt --check",
        "cargo clippy --all-targets --locked -- -D warnings",
        "cargo test --locked",
        "lint-py:",
        "ruff==0.17.6",
        "mypy==1.20.2",
        "ruff check scripts/",
        "mypy scripts/",
        "pg-integration:",
        "postgres:14",
        "pytest -q -m pg_integration",
        "serving:",
        "make verify-serving",
        "make serving-obs-validate",
        "services/serving-exporter/requirements.txt",
        "services/catalog-deals-service/requirements.txt",
        "services/basket-optimizer-service/requirements.txt",
        "web:",
        "actions/setup-node@v7",
        'node-version: "24"',
        "npm ci",
        "gen:types",
        "git diff --exit-code -- apps/web/src/api/generated/",
        "make verify-web",
    ):
        assert token in ci_text, f"Falta '{token}' en .github/workflows/ci.yml"

    uses_refs = re.findall(r"^\s*(?:-\s*)?uses:\s*([^\s#]+)", ci_text, flags=re.MULTILINE)
    assert uses_refs, "No se encontraron directivas uses: en ci.yml"
    for ref in uses_refs:
        if ref.startswith(("actions/checkout@", "actions/setup-python@", "actions/setup-node@")):
            assert ref.endswith("@v7"), f"Action obsoleta (debe usar @v7 / Node 24): {ref}"


def test_subdirectory_readmes_are_gitignored() -> None:
    for rel in (
        "docs/README.md",
        "config/catalog/README.md",
        "state/seeds/README.md",
    ):
        proc = subprocess.run(
            ["git", "check-ignore", "-q", rel],
            cwd=ROOT_DIR,
            check=False,
        )
        assert proc.returncode == 0, f"{rel} debe estar ignorado por .gitignore"
