from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent


def test_architecture_v020_exists_and_links_are_valid() -> None:
    arch_path = ROOT_DIR / "docs" / "architecture.md"
    assert arch_path.exists(), "docs/architecture.md debe existir"
    text = arch_path.read_text(encoding="utf-8")
    assert not text.startswith("---\n"), "docs/architecture.md no debe tener YAML frontmatter"
    assert "0.2.0" in text

    for token in (
        "E1",
        "E1.6",
        "E1.7",
        "E1.8",
        "historial.duckdb",
        "systemd",
        ".github/workflows/ci.yml",
    ):
        assert token in text, f"Falta '{token}' en docs/architecture.md"

    mermaid_blocks = re.findall(r"```mermaid\n(.*?)```", text, flags=re.DOTALL)
    assert mermaid_blocks, "docs/architecture.md debe incluir al menos un diagrama Mermaid"
    flowchart = mermaid_blocks[0]
    subgraphs = len(re.findall(r"^\s*subgraph\b", flowchart, flags=re.MULTILINE))
    ends = len(re.findall(r"^\s*end\s*$", flowchart, flags=re.MULTILINE))
    assert subgraphs >= 4 and subgraphs == ends

    links = re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", text)
    assert links, "docs/architecture.md debe incluir enlaces relativos"
    for target in links:
        if target.startswith(("http://", "https://", "#")):
            continue
        rel = target.split("#", 1)[0]
        resolved = (arch_path.parent / rel).resolve()
        assert resolved.exists(), f"Enlace roto en docs/architecture.md: {target} -> {resolved}"


def test_architecture_e1_points_to_architecture_v020() -> None:
    legacy_path = ROOT_DIR / "docs" / "architecture-e1.md"
    text = legacy_path.read_text(encoding="utf-8")
    assert "architecture.md" in text


def test_portfolio_files_exist_and_docs_links_valid() -> None:
    for rel in (
        "LICENSE",
        "pyproject.toml",
        "docs/README.md",
    ):
        assert (ROOT_DIR / rel).exists(), f"Falta archivo obligatorio: {rel}"

    assert "MIT License" in (ROOT_DIR / "LICENSE").read_text(encoding="utf-8")

    docs_readme = ROOT_DIR / "docs" / "README.md"
    md_links = re.findall(r"\[[^\]]*\]\(([^)]+)\)", docs_readme.read_text(encoding="utf-8"))
    assert md_links
    for target in md_links:
        if target.startswith(("http://", "https://", "#")):
            continue
        rel = target.split("#", 1)[0]
        assert (docs_readme.parent / rel).exists(), f"Enlace roto en docs/README.md: {target}"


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
        "ruff>=0.8,<1",
        "mypy>=1.13,<2",
        "ruff check scripts/",
        "mypy scripts/",
        "pg-integration:",
        "postgres:14",
        "pytest -q -m pg_integration",
    ):
        assert token in ci_text, f"Falta '{token}' en .github/workflows/ci.yml"
