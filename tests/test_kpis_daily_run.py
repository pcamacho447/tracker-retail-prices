from __future__ import annotations

from datetime import date
from pathlib import Path
import subprocess
import sys

import pyarrow.parquet as pq
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.daily_run import StepResult, main
from scripts.kpis import compute_day_kpis, kpis_path, record_day_kpis


def test_compute_day_kpis_from_in_memory_summary(tmp_path: Path) -> None:
    dt = date(2026, 11, 26)
    summary = {
        "metro": {
            "expected": 14000,
            "collected": 13974,
            "precios": 13974,
            "out_of_stock": 0,
            "gtin_valid": 13900,
        }
    }
    step_results = {"metro:collect": {"exit_code": 0}}
    violations: list[str] = []

    rows = compute_day_kpis(
        tmp_path,
        dt,
        summary=summary,
        step_results=step_results,
        violations=violations,
        phase_timings={"collect": 10.5},
        disk_free_gib=50.0,
    )
    assert len(rows) >= 1
    metro_row = next(r for r in rows if r["retailer"] == "metro")
    assert metro_row["coverage_rate"] > 0.95  # coverage_rate está en proporción [0.0, 1.0]
    assert metro_row["run_clean"] is True


def test_record_day_kpis_normalizes_tuple_step_results_and_persists_without_daily_json(
    tmp_path: Path,
) -> None:
    dt = date(2026, 11, 26)
    summary = {
        "plazavea": {
            "expected": 1000,
            "collected": 990,
            "distinct_products": 985,
            "total_rows": 995,
            "price_null_rate": 0.0,
            "out_of_stock_rate": 0.01,
        }
    }
    step_results = {
        ("plazavea", "discover"): StepResult(
            returncode=1, attempts=1, log_path=Path("d.log"), fallback_plan=True
        ),
        ("plazavea", "collect"): StepResult(
            returncode=0, attempts=2, log_path=Path("c.log"), blocked=False
        ),
    }
    violations = ["D7_PLAN_FALLBACK:plazavea"]

    out_path, rows = record_day_kpis(
        tmp_path,
        dt,
        summary=summary,
        step_results=step_results,
        violations=violations,
        phase_timings={"total_secs": 42.0},
        disk_free_gib=30.0,
    )
    assert out_path.exists()
    assert len(rows) == 1
    r = rows[0]
    assert r["coverage_rate"] == pytest.approx(0.99)
    assert r["collect_attempts"] == 2
    assert r["plan_fallback"] is True
    assert r["run_clean"] is False
    assert r["violations_count"] == 1


def test_daily_run_main_records_nonzero_coverage_before_write_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    binary = tmp_path / "rust-ingestor" / "target" / "release" / "ingestor"
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.touch()

    today = date(2026, 11, 26)
    monkeypatch.setattr("scripts.daily_run.lima_today", lambda now=None: today)
    monkeypatch.setattr("scripts.inspect_bronze.audit_bronze", lambda *a, **k: {})
    monkeypatch.setattr("scripts.inspect_bronze.evaluate_gate", lambda *a, **k: [])
    monkeypatch.setattr(
        "scripts.daily_run.summarize_day",
        lambda *a, **k: {
            "metro": {
                "expected": 100,
                "collected": 99,
                "distinct_products": 99,
                "total_rows": 99,
                "price_null_rate": 0.0,
                "out_of_stock_rate": 0.0,
                "queries": {},
                "department_checks": [],
            }
        },
    )
    monkeypatch.setattr(
        "scripts.daily_run.finalize_day",
        lambda *a, **k: {
            "status": "ok",
            "precios_rows": 99,
            "productos_rows": 99,
            "packages": [],
            "pruned": [],
            "package_error": None,
            "prune_error": None,
        },
    )

    rc = main(
        ["--repo", str(tmp_path)],
        runner=lambda argv, cwd, stdout, stderr: subprocess.CompletedProcess(argv, 0),
    )
    assert rc == 0
    tbl = pq.read_table(kpis_path(tmp_path)).to_pylist()
    metro = next(row for row in tbl if row["retailer"] == "metro")
    assert metro["coverage_rate"] == pytest.approx(0.99)
    assert metro["run_clean"] is True
