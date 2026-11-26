from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import subprocess
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.daily_run import Step, run_steps, should_retry_subslice


def test_should_retry_subslice_on_vtex_500() -> None:
    error_msg = "status 500: The operation was canceled."
    slice_def = {"from": 23.75, "to": 31.64}
    sub_slices = should_retry_subslice(error_msg, slice_def)
    assert len(sub_slices) == 2
    assert sub_slices[0]["to"] == 27.695
    assert sub_slices[0]["from"] == 23.75
    assert sub_slices[1]["to"] == 31.64


def test_should_retry_subslice_ignores_non_500_or_tiny_range() -> None:
    assert should_retry_subslice("status 404: Not Found", {"from": 10.0, "to": 20.0}) == []
    assert should_retry_subslice("status 500: The operation was canceled.", {"from": 10.00, "to": 10.01}) == []


def test_run_steps_splits_failed_vtex_500_slice_before_retry(tmp_path: Path) -> None:
    repo = tmp_path
    dt = date(2026, 11, 26)
    cat_dir = repo / "data" / "catalog" / f"dt={dt}"
    cat_dir.mkdir(parents=True)
    plan_file = cat_dir / "plazavea.json"
    plan_file.write_text(
        json.dumps(
            {
                "retailer": "plazavea",
                "queries": [
                    {"query": "C:/297/ P:[23.75 TO 31.64]", "label": "Cuidado Personal"}
                ],
                "checks": [],
            }
        ),
        encoding="utf-8",
    )

    log_dir = repo / "data" / "logs" / f"dt={dt}"
    steps = [
        Step(
            retailer="plazavea",
            kind="collect",
            argv=[
                "dummy",
                "--retailer",
                "plazavea",
                "--categories-file",
                f"data/catalog/dt={dt}/plazavea.json",
            ],
        )
    ]

    seen_queries: list[list[str]] = []

    def mock_runner(argv, cwd, stdout, stderr):
        plan_snapshot = json.loads(plan_file.read_text(encoding="utf-8"))
        seen_queries.append([q["query"] for q in plan_snapshot["queries"]])
        if len(seen_queries) == 1:
            stdout.write(
                json.dumps(
                    {
                        "level": "ERROR",
                        "fields": {
                            "category": "C:/297/ P:[23.75 TO 31.64]",
                            "error": 'failed with status 500 after 3 retries: "The operation was canceled."',
                        },
                    }
                )
                + "\n"
            )
            stdout.flush()
            return subprocess.CompletedProcess(argv, 1)
        return subprocess.CompletedProcess(argv, 0)

    results = run_steps(
        steps,
        repo=repo,
        log_dir=log_dir,
        runner=mock_runner,
        sleep=lambda _s: None,
    )
    assert results[("plazavea", "collect")].returncode == 0
    assert results[("plazavea", "collect")].attempts == 2
    assert len(seen_queries) == 2
    assert seen_queries[0] == ["C:/297/ P:[23.75 TO 31.64]"]
    assert len(seen_queries[1]) == 2
    assert seen_queries[1][0].startswith("C:/297/ P:[23.75 TO ")
    assert seen_queries[1][1].endswith(" TO 31.64]")
