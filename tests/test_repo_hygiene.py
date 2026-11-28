from __future__ import annotations

import re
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


def test_github_actions_ci_workflow_runs_pytest_and_cargo_locked() -> None:
    ci_path = ROOT_DIR / ".github" / "workflows" / "ci.yml"
    assert ci_path.exists(), ".github/workflows/ci.yml debe existir"
    text = ci_path.read_text(encoding="utf-8")
    assert "requirements.lock.txt" in text
    assert "pytest -q" in text
    assert "working-directory: rust-ingestor" in text
    assert "cargo fmt --check" in text
    assert "cargo clippy --all-targets --locked -- -D warnings" in text
    assert "cargo test --locked" in text
