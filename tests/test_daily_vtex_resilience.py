from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import subprocess
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.daily_run import (
    BLOCKED_EXIT,
    MAX_VTEX_COLLECT_ATTEMPTS,
    RETRY_DELAY_SECS,
    Step,
    StepResult,
    VTEX_SUBSLICE_RETRY_DELAY_SECS,
    evaluate_daily,
    run_steps,
    should_retry_subslice,
    summarize_day,
)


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


def test_should_retry_subslice_uses_geometric_cut_on_open_ended_vtex_ceiling() -> None:
    err = 'status 500: "The operation was canceled."'
    s_full = should_retry_subslice(err, {"from": 0.01, "to": 999999.99})
    assert len(s_full) == 2
    assert s_full[0] == {"from": 0.01, "to": 100.0}
    assert s_full[1] == {"from": 100.0, "to": 999999.99}

    s_open = should_retry_subslice(err, {"from": 10.01, "to": 999999.99})
    assert len(s_open) == 2
    assert s_open[0]["from"] == 10.01
    assert 316.0 <= s_open[0]["to"] <= 317.0
    assert s_open[1] == {"from": s_open[0]["to"], "to": 999999.99}

    # Bounded range <= 10,000 keeps arithmetic midpoint
    s_bounded = should_retry_subslice(err, {"from": 23.75, "to": 31.64})
    assert s_bounded == [{"from": 23.75, "to": 27.695}, {"from": 27.695, "to": 31.64}]


def test_run_steps_converges_across_multiple_vtex_500_subslice_passes(tmp_path: Path) -> None:
    repo = tmp_path
    dt = date(2026, 11, 27)
    cat_dir = repo / "data" / "catalog" / f"dt={dt}"
    cat_dir.mkdir(parents=True)
    plan_file = cat_dir / "plazavea.json"
    plan_file.write_text(
        json.dumps(
            {
                "retailer": "plazavea",
                "queries": [
                    {"query": "C:/297/ P:[177.85 TO 205.38]", "label": "Cuidado Personal · S/ 177.85 a 205.38"},
                    {"query": "C:/620/ P:[31.65 TO 56.26]", "label": "Mascotas · S/ 31.65 a 56.26"},
                ],
                "checks": [],
            }
        ),
        encoding="utf-8",
    )

    log_dir = repo / "data" / "logs" / f"dt={dt}"
    log_dir.mkdir(parents=True)
    log_path = log_dir / "plazavea-collect.log"
    # Pre-existing stale error from an earlier run in the same day must be ignored by since_byte
    log_path.write_text(
        json.dumps(
            {
                "level": "ERROR",
                "fields": {
                    "category": "C:/297/ P:[177.85 TO 205.38]",
                    "error": "status 500: The operation was canceled.",
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )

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
    seen_labels: list[list[str]] = []
    sleeps: list[float] = []

    def mock_runner(argv, cwd, stdout, stderr):
        plan_snapshot = json.loads(plan_file.read_text(encoding="utf-8"))
        queries = [q["query"] for q in plan_snapshot["queries"]]
        labels = [q["label"] for q in plan_snapshot["queries"]]
        seen_queries.append(queries)
        seen_labels.append(labels)

        if len(seen_queries) == 1:
            for q in queries:
                stdout.write(
                    json.dumps(
                        {
                            "level": "ERROR",
                            "fields": {
                                "category": q,
                                "error": 'failed with status 500 after 3 retries: "The operation was canceled."',
                            },
                        }
                    )
                    + "\n"
                )
            stdout.flush()
            return subprocess.CompletedProcess(argv, 2)

        if len(seen_queries) == 2:
            # One child slice still fails with HTTP 500 on pass 2
            failing_child = next(q for q in queries if q.startswith("C:/297/ P:[191."))
            stdout.write(
                json.dumps(
                    {
                        "level": "ERROR",
                        "fields": {
                            "category": failing_child,
                            "error": 'failed with status 500 after 3 retries: "The operation was canceled."',
                        },
                    }
                )
                + "\n"
            )
            stdout.flush()
            return subprocess.CompletedProcess(argv, 2)

        return subprocess.CompletedProcess(argv, 0)

    results = run_steps(
        steps,
        repo=repo,
        log_dir=log_dir,
        runner=mock_runner,
        sleep=lambda s: sleeps.append(s),
    )

    res = results[("plazavea", "collect")]
    assert res.returncode == 0
    assert res.attempts == 3
    assert sleeps == [RETRY_DELAY_SECS, VTEX_SUBSLICE_RETRY_DELAY_SECS]
    assert len(seen_queries) == 3
    # Pass 2 had 4 queries (2 parents split into 4); Pass 3 had 5 (1 child split into 2)
    assert len(seen_queries[1]) == 4
    assert len(seen_queries[2]) == 5
    # Labels must not stack "(subtramo X) (subtramo Y)"
    for lbl in seen_labels[2]:
        assert lbl.count("(subtramo ") <= 1


def test_run_steps_stops_vtex_retries_when_blocked_unsplit_or_max_attempts(tmp_path: Path) -> None:
    dt = date(2026, 11, 27)

    # 1. Blocked on retry -> stops immediately without extra sleep
    repo_blk = tmp_path / "blk"
    (repo_blk / "data" / "catalog" / f"dt={dt}").mkdir(parents=True)
    (repo_blk / "data" / "catalog" / f"dt={dt}" / "plazavea.json").write_text(
        json.dumps({"retailer": "plazavea", "queries": [{"query": "C:/297/ P:[10.00 TO 20.00]", "label": "X"}], "checks": []}),
        encoding="utf-8",
    )
    step_blk = [Step(retailer="plazavea", kind="collect", argv=["dummy", "--categories-file", f"data/catalog/dt={dt}/plazavea.json"])]
    sleeps_blk: list[float] = []
    calls_blk = 0

    def runner_blk(argv, cwd, stdout, stderr):
        nonlocal calls_blk
        calls_blk += 1
        if calls_blk == 1:
            stdout.write(json.dumps({"level": "ERROR", "fields": {"category": "C:/297/ P:[10.00 TO 20.00]", "error": "status 500: canceled"}}) + "\n")
            stdout.flush()
            return subprocess.CompletedProcess(argv, 2)
        return subprocess.CompletedProcess(argv, BLOCKED_EXIT)

    res_blk = run_steps(step_blk, repo=repo_blk, log_dir=repo_blk / "logs", runner=runner_blk, sleep=lambda s: sleeps_blk.append(s))
    assert res_blk[("plazavea", "collect")].blocked is True
    assert res_blk[("plazavea", "collect")].attempts == 2
    assert sleeps_blk == [RETRY_DELAY_SECS]

    # 2. Attempt 2 fails without splittable 500s -> stops at attempts == 2
    repo_unsplit = tmp_path / "unsplit"
    (repo_unsplit / "data" / "catalog" / f"dt={dt}").mkdir(parents=True)
    (repo_unsplit / "data" / "catalog" / f"dt={dt}" / "plazavea.json").write_text(
        json.dumps({"retailer": "plazavea", "queries": [{"query": "C:/297/ P:[10.00 TO 20.00]", "label": "X"}], "checks": []}),
        encoding="utf-8",
    )
    step_unsplit = [Step(retailer="plazavea", kind="collect", argv=["dummy", "--categories-file", f"data/catalog/dt={dt}/plazavea.json"])]
    sleeps_unsplit: list[float] = []
    calls_unsplit = 0

    def runner_unsplit(argv, cwd, stdout, stderr):
        nonlocal calls_unsplit
        calls_unsplit += 1
        if calls_unsplit == 1:
            stdout.write(json.dumps({"level": "ERROR", "fields": {"category": "C:/297/ P:[10.00 TO 20.00]", "error": "status 500: canceled"}}) + "\n")
            stdout.flush()
            return subprocess.CompletedProcess(argv, 2)
        stdout.write(json.dumps({"level": "ERROR", "fields": {"category": "C:/297/ P:[10.00 TO 15.00]", "error": "status 404: not found"}}) + "\n")
        stdout.flush()
        return subprocess.CompletedProcess(argv, 2)

    res_unsplit = run_steps(step_unsplit, repo=repo_unsplit, log_dir=repo_unsplit / "logs", runner=runner_unsplit, sleep=lambda s: sleeps_unsplit.append(s))
    assert res_unsplit[("plazavea", "collect")].returncode == 2
    assert res_unsplit[("plazavea", "collect")].attempts == 2
    assert sleeps_unsplit == [RETRY_DELAY_SECS]

    # 3. Persistent 500s across all passes -> caps at MAX_VTEX_COLLECT_ATTEMPTS == 4
    repo_max = tmp_path / "max"
    (repo_max / "data" / "catalog" / f"dt={dt}").mkdir(parents=True)
    plan_max = repo_max / "data" / "catalog" / f"dt={dt}" / "plazavea.json"
    plan_max.write_text(
        json.dumps({"retailer": "plazavea", "queries": [{"query": "C:/297/ P:[0.01 TO 100.00]", "label": "X"}], "checks": []}),
        encoding="utf-8",
    )
    step_max = [Step(retailer="plazavea", kind="collect", argv=["dummy", "--categories-file", f"data/catalog/dt={dt}/plazavea.json"])]
    sleeps_max: list[float] = []

    def runner_max(argv, cwd, stdout, stderr):
        plan_snapshot = json.loads(plan_max.read_text(encoding="utf-8"))
        first_q = plan_snapshot["queries"][0]["query"]
        stdout.write(json.dumps({"level": "ERROR", "fields": {"category": first_q, "error": "status 500: canceled"}}) + "\n")
        stdout.flush()
        return subprocess.CompletedProcess(argv, 2)

    res_max = run_steps(step_max, repo=repo_max, log_dir=repo_max / "logs", runner=runner_max, sleep=lambda s: sleeps_max.append(s))
    assert MAX_VTEX_COLLECT_ATTEMPTS == 4
    assert res_max[("plazavea", "collect")].returncode == 2
    assert res_max[("plazavea", "collect")].attempts == MAX_VTEX_COLLECT_ATTEMPTS
    assert sleeps_max == [RETRY_DELAY_SECS, VTEX_SUBSLICE_RETRY_DELAY_SECS, VTEX_SUBSLICE_RETRY_DELAY_SECS]


def test_summarize_day_excludes_multigeneration_and_bare_superseded_vtex_slices(tmp_path: Path) -> None:
    import duckdb

    bronze = tmp_path / "bronze"
    catalog = tmp_path / "catalog"
    dt = date(2026, 11, 27)
    pv_dir = bronze / f"dt={dt}" / "retailer=plazavea"
    pv_dir.mkdir(parents=True)
    cat_dt_dir = catalog / f"dt={dt}"
    cat_dt_dir.mkdir(parents=True)

    # Generation 1 -> 2 -> 3 for C:/297/, plus bare C:/478/ split into two slices
    parent_297 = "C:/297/ P:[177.85 TO 205.38]"
    child_297_a = "C:/297/ P:[177.85 TO 191.61]"
    child_297_b = "C:/297/ P:[191.62 TO 205.38]"
    grand_297_b1 = "C:/297/ P:[191.62 TO 198.50]"
    grand_297_b2 = "C:/297/ P:[198.51 TO 205.38]"

    bare_478 = "C:/478/"
    child_478_1 = "C:/478/ P:[0.01 TO 100.00]"
    child_478_2 = "C:/478/ P:[100.01 TO 999999.99]"

    (cat_dt_dir / "plazavea.json").write_text(
        json.dumps(
            {
                "retailer": "plazavea",
                "queries": [
                    {"query": child_297_a, "label": "CP1"},
                    {"query": grand_297_b1, "label": "CP2a"},
                    {"query": grand_297_b2, "label": "CP2b"},
                    {"query": child_478_1, "label": "Des1"},
                    {"query": child_478_2, "label": "Des2"},
                ],
                "checks": [
                    {"query": "C:/297/", "label": "Cuidado Personal", "total": 90, "total_all": 100},
                    {"query": "C:/478/", "label": "Desayunos", "total": 20, "total_all": 25},
                ],
            }
        ),
        encoding="utf-8",
    )

    (pv_dir / "metrics-001.json").write_text(
        json.dumps(
            {
                "finished_at": "2026-11-27T14:50:00Z",
                "categories_detail": [
                    {"category": parent_297, "stop_reason": "error", "total_available": 90},
                    {"category": bare_478, "stop_reason": "error", "total_available": 20},
                ],
            }
        ),
        encoding="utf-8",
    )
    (pv_dir / "metrics-002.json").write_text(
        json.dumps(
            {
                "finished_at": "2026-11-27T15:05:00Z",
                "categories_detail": [
                    {"category": child_297_a, "stop_reason": "exhausted", "total_available": 40},
                    {"category": child_297_b, "stop_reason": "error", "total_available": 50},
                    {"category": child_478_1, "stop_reason": "exhausted", "total_available": 15},
                    {"category": child_478_2, "stop_reason": "exhausted", "total_available": 5},
                ],
            }
        ),
        encoding="utf-8",
    )
    (pv_dir / "metrics-003.json").write_text(
        json.dumps(
            {
                "finished_at": "2026-11-27T15:10:00Z",
                "categories_detail": [
                    {"category": grand_297_b1, "stop_reason": "exhausted", "total_available": 25},
                    {"category": grand_297_b2, "stop_reason": "exhausted", "total_available": 25},
                ],
            }
        ),
        encoding="utf-8",
    )

    con = duckdb.connect(":memory:")
    con.execute(
        f"""
        COPY (
            SELECT 'a' || i AS product_id, '{child_297_a}' AS query_term, 'in_stock' AS availability_status, 180.0 AS selling_price FROM range(1, 41) t(i)
            UNION ALL
            SELECT 'b' || i AS product_id, '{grand_297_b1}' AS query_term, 'in_stock' AS availability_status, 195.0 AS selling_price FROM range(1, 26) t(i)
            UNION ALL
            SELECT 'c' || i AS product_id, '{grand_297_b2}' AS query_term, 'in_stock' AS availability_status, 200.0 AS selling_price FROM range(1, 26) t(i)
            UNION ALL
            SELECT 'd' || i AS product_id, '{child_478_1}' AS query_term, 'in_stock' AS availability_status, 20.0 AS selling_price FROM range(1, 16) t(i)
            UNION ALL
            SELECT 'e' || i AS product_id, '{child_478_2}' AS query_term, 'in_stock' AS availability_status, 120.0 AS selling_price FROM range(1, 6) t(i)
        ) TO '{(pv_dir / "part-000.parquet").as_posix()}' (FORMAT PARQUET)
        """
    )
    con.close()

    tottus_plan = tmp_path / "tottus.json"
    tottus_plan.write_text(json.dumps({"retailer": "tottus", "queries": [], "checks": []}), encoding="utf-8")

    summary = summarize_day(bronze, catalog, dt, tottus_plan=tottus_plan)
    pv_queries = summary["plazavea"]["queries"]
    assert parent_297 not in pv_queries
    assert child_297_b not in pv_queries
    assert bare_478 not in pv_queries
    assert summary["plazavea"]["expected"] == 110
    assert summary["plazavea"]["collected"] == 110

    violations = evaluate_daily(
        summary,
        previous=None,
        step_results={("plazavea", "collect"): StepResult(returncode=0, attempts=3, log_path=tmp_path / "run.log")},
        missing_days=[],
        gate_violations=[],
    )
    assert violations == []
