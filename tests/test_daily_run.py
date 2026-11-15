from __future__ import annotations

import json
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.daily_run import (
    ARCHIVE_REMOTE_ENV,
    COVERAGE_MIN,
    DROP_MAX,
    LOCAL_RETENTION_DAYS,
    PRICE_NULL_MAX,
    RETRY_DELAY_SECS,
    Step,
    StepResult,
    archive_day,
    archive_targets,
    build_steps,
    evaluate_daily,
    find_missing_days,
    lima_today,
    main,
    pending_archive_days,
    prune_local,
    run_steps,
    summarize_day,
)


def test_lima_today_uses_utc_minus_5() -> None:
    dt1 = datetime(2026, 11, 16, 4, 59, 0, tzinfo=timezone.utc)
    assert lima_today(dt1) == date(2026, 11, 15)

    dt2 = datetime(2026, 11, 16, 5, 0, 0, tzinfo=timezone.utc)
    assert lima_today(dt2) == date(2026, 11, 16)


def test_build_steps_orders_discover_before_collect_and_adds_user_agent(tmp_path: Path) -> None:
    repo = tmp_path
    dt = date(2026, 11, 16)
    binary = repo / "rust-ingestor/target/release/ingestor"

    steps = build_steps(repo, dt, binary=binary, user_agent="ua/1")
    assert len(steps) == 7

    expected_kinds = [
        ("plazavea", "discover"),
        ("plazavea", "collect"),
        ("metro", "discover"),
        ("metro", "collect"),
        ("wong", "discover"),
        ("wong", "collect"),
        ("tottus", "collect"),
    ]
    assert [(s.retailer, s.kind) for s in steps] == expected_kinds

    for s in steps:
        assert s.argv[-2:] == ["--user-agent", "ua/1"]
        assert "--enrich-tottus-pdp" not in s.argv

    # Check that discover steps include --scope-file
    for s in steps:
        if s.kind == "discover":
            disc_idx = s.argv.index("--discover-categories")
            assert s.argv[disc_idx + 2 : disc_idx + 4] == ["--scope-file", "config/catalog/scope.json"]

    # Exact argv check for tottus
    tottus_step = steps[-1]
    assert tottus_step.argv == [
        str(binary),
        "--retailer",
        "tottus",
        "--categories-file",
        "config/catalog/tottus.json",
        "--page-size",
        "48",
        "--max-pages",
        "200",
        "--resume",
        "--output-dir",
        "data/bronze",
        "--user-agent",
        "ua/1",
    ]


def test_run_steps_retries_failed_collect_once(tmp_path: Path) -> None:
    repo = tmp_path
    log_dir = tmp_path / "logs"
    steps = [
        Step(retailer="metro", kind="collect", argv=["echo", "test"]),
    ]

    calls: list[list[str]] = []
    sleeps: list[int] = []

    def mock_runner(argv, cwd, stdout, stderr):
        calls.append(argv)
        # Fail on first call, succeed on second
        rc = 1 if len(calls) == 1 else 0
        return subprocess.CompletedProcess(argv, rc)

    def mock_sleep(secs):
        sleeps.append(secs)

    results = run_steps(steps, repo=repo, log_dir=log_dir, runner=mock_runner, sleep=mock_sleep)
    assert len(calls) == 2
    assert sleeps == [RETRY_DELAY_SECS]
    res = results[("metro", "collect")]
    assert res.returncode == 0
    assert res.attempts == 2


def test_run_steps_falls_back_to_previous_plan_when_discover_fails(tmp_path: Path) -> None:
    repo = tmp_path
    log_dir = tmp_path / "logs"
    dt = date(2026, 11, 16)
    dt_prev = date(2026, 11, 15)

    prev_plan_dir = repo / "data" / "catalog" / f"dt={dt_prev}"
    prev_plan_dir.mkdir(parents=True)
    prev_plan_file = prev_plan_dir / "metro.json"
    prev_plan_file.write_text('{"retailer":"metro","queries":[],"checks":[]}', encoding="utf-8")

    steps = [
        Step(
            retailer="metro",
            kind="discover",
            argv=["dummy", "--retailer", "metro", "--discover-categories", f"data/catalog/dt={dt}/metro.json"],
        ),
        Step(
            retailer="metro",
            kind="collect",
            argv=["dummy", "--retailer", "metro", "--categories-file", f"data/catalog/dt={dt}/metro.json"],
        ),
    ]

    calls: list[list[str]] = []

    def mock_runner(argv, cwd, stdout, stderr):
        calls.append(argv)
        if "discover" in argv[0] or "--discover-categories" in argv:
            return subprocess.CompletedProcess(argv, 1)  # discover fails
        return subprocess.CompletedProcess(argv, 0)  # collect succeeds

    results = run_steps(steps, repo=repo, log_dir=log_dir, runner=mock_runner)
    target_plan = repo / "data" / "catalog" / f"dt={dt}" / "metro.json"
    assert target_plan.exists()
    assert json.loads(target_plan.read_text(encoding="utf-8")) == {"retailer": "metro", "queries": [], "checks": []}
    assert results[("metro", "discover")].fallback_plan is True
    assert results[("metro", "discover")].returncode != 0
    assert results[("metro", "collect")].returncode == 0

    # Test without previous plan
    target_plan.unlink()
    prev_plan_file.unlink()
    results_no_fallback = run_steps(steps, repo=repo, log_dir=log_dir, runner=mock_runner)
    assert results_no_fallback[("metro", "discover")].fallback_plan is False
    assert results_no_fallback[("metro", "collect")].returncode != 0


def test_find_missing_days_lists_gaps_since_last_report(tmp_path: Path) -> None:
    report_dir = tmp_path / "reports"
    report_dir.mkdir(parents=True)

    (report_dir / "daily-2026-11-12.json").write_text("{}", encoding="utf-8")
    (report_dir / "daily-2026-11-13.json").write_text("{}", encoding="utf-8")

    today = date(2026, 11, 16)
    missing = find_missing_days(report_dir, today)
    assert missing == ["2026-11-14", "2026-11-15"]

    empty_dir = tmp_path / "empty_reports"
    empty_dir.mkdir(parents=True)
    assert find_missing_days(empty_dir, today) == []


def test_evaluate_daily_clean_day_has_no_violations() -> None:
    summary = {
        "metro": {
            "queries": {"C:/1/": {"stop_reason": "exhausted", "total_available": 100, "collected": 99}},
            "expected": 100,
            "collected": 99,
            "distinct_products": 99,
            "price_null_rate": 0.01,
            "department_checks": [{"query": "C:/1/", "total": 100, "distinct_products": 99}],
        }
    }
    step_results = {("metro", "collect"): StepResult(returncode=0, attempts=1, log_path=Path("log"))}
    violations = evaluate_daily(summary, None, step_results, missing_days=[], gate_violations=[])
    assert violations == []


def test_evaluate_daily_flags_incomplete_queries() -> None:
    summary = {
        "metro": {
            "queries": {"C:/1/": {"stop_reason": "max_pages", "total_available": 100, "collected": 50}},
            "expected": 100,
            "collected": 50,
            "distinct_products": 50,
            "price_null_rate": 0.0,
            "department_checks": [],
        }
    }
    step_results = {("metro", "collect"): StepResult(returncode=0, attempts=1, log_path=Path("log"))}
    violations = evaluate_daily(summary, None, step_results, missing_days=[], gate_violations=[])
    assert "D2_INCOMPLETE:metro" in violations


def test_evaluate_daily_flags_low_coverage() -> None:
    summary = {
        "metro": {
            "queries": {"C:/1/": {"stop_reason": "exhausted", "total_available": 100, "collected": 80}},
            "expected": 100,
            "collected": 80,
            "distinct_products": 80,
            "price_null_rate": 0.0,
            "department_checks": [],
        }
    }
    step_results = {("metro", "collect"): StepResult(returncode=0, attempts=1, log_path=Path("log"))}
    violations = evaluate_daily(summary, None, step_results, missing_days=[], gate_violations=[])
    assert "D3_LOW_COVERAGE:metro" in violations


def test_evaluate_daily_flags_drop() -> None:
    previous = {"metro": {"distinct_products": 100}}
    summary = {
        "metro": {
            "queries": {},
            "expected": 0,
            "collected": 0,
            "distinct_products": 80,  # 20% drop > 15%
            "price_null_rate": 0.0,
            "department_checks": [],
        }
    }
    step_results = {("metro", "collect"): StepResult(returncode=0, attempts=1, log_path=Path("log"))}
    violations = evaluate_daily(summary, previous, step_results, missing_days=[], gate_violations=[])
    assert "D4_DROP:metro" in violations


def test_evaluate_daily_flags_price_nulls() -> None:
    summary = {
        "metro": {
            "queries": {},
            "expected": 0,
            "collected": 0,
            "distinct_products": 10,
            "price_null_rate": 0.10,  # 10% > 5%
            "department_checks": [],
        }
    }
    step_results = {("metro", "collect"): StepResult(returncode=0, attempts=1, log_path=Path("log"))}
    violations = evaluate_daily(summary, None, step_results, missing_days=[], gate_violations=[])
    assert "D5_PRICE_NULLS:metro" in violations


def test_evaluate_daily_flags_missing_days_and_gate() -> None:
    summary = {
        "metro": {
            "queries": {},
            "expected": 0,
            "collected": 0,
            "distinct_products": 10,
            "price_null_rate": 0.0,
            "department_checks": [],
        }
    }
    step_results = {("metro", "collect"): StepResult(returncode=0, attempts=1, log_path=Path("log"))}
    violations = evaluate_daily(
        summary,
        None,
        step_results,
        missing_days=["2026-11-15"],
        gate_violations=["G1_ROW_COUNT"],
    )
    assert "D0_MISSING_DAYS" in violations
    assert "D6_GATE" in violations


def test_summarize_day_counts_distinct_products_and_department_coverage(tmp_path: Path) -> None:
    dt = date(2026, 11, 16)
    bronze_dir = tmp_path / "data" / "bronze"
    catalog_dir = tmp_path / "data" / "catalog"
    retailer_dir = bronze_dir / f"dt={dt}" / "retailer=metro"
    retailer_dir.mkdir(parents=True)

    # Parquet with 3 rows: 2 distinct products, 1 null price, query_term="C:/1/10/"
    tbl = pa.Table.from_pydict(
        {
            "product_id": ["p1", "p2", "p1"],
            "selling_price": [10.0, None, 10.0],
            "query_term": ["C:/1/10/", "C:/1/10/", "C:/1/10/"],
        }
    )
    pq.write_table(tbl, retailer_dir / "part-0.parquet")

    # Metrics JSON
    manifest = {
        "finished_at": "2026-11-16T10:00:00Z",
        "categories_detail": [
            {
                "category": "C:/1/10/",
                "pages_fetched": 1,
                "products": 2,
                "skus": 2,
                "products_rejected": 0,
                "products_without_skus": 0,
                "next_offset": 2,
                "stop_reason": "exhausted",
                "total_available": 3,
            }
        ],
    }
    (retailer_dir / "metrics-run1.json").write_text(json.dumps(manifest), encoding="utf-8")

    # Catalog plan with department check C:/1/
    plan_dir = catalog_dir / f"dt={dt}"
    plan_dir.mkdir(parents=True)
    plan = {
        "retailer": "metro",
        "queries": [{"query": "C:/1/10/", "label": "Lácteos > Leche"}],
        "checks": [{"query": "C:/1/", "label": "Lácteos", "total": 2}],
    }
    (plan_dir / "metro.json").write_text(json.dumps(plan), encoding="utf-8")

    res = summarize_day(bronze_dir, catalog_dir, dt, tottus_plan=tmp_path / "tottus.json")
    metro_summary = res["metro"]
    assert metro_summary["distinct_products"] == 2
    assert abs(metro_summary["price_null_rate"] - 1 / 3) < 1e-6
    assert metro_summary["expected"] == 3
    assert metro_summary["collected"] == 2
    assert metro_summary["department_checks"][0]["distinct_products"] == 2


def test_summarize_day_uses_latest_manifest_after_resume(tmp_path: Path) -> None:
    dt = date(2026, 11, 16)
    bronze_dir = tmp_path / "data" / "bronze"
    catalog_dir = tmp_path / "data" / "catalog"
    retailer_dir = bronze_dir / f"dt={dt}" / "retailer=metro"
    retailer_dir.mkdir(parents=True)

    tbl = pa.Table.from_pydict(
        {
            "product_id": ["p1", "p2"],
            "selling_price": [10.0, 12.0],
            "query_term": ["C:/1/10/", "C:/1/10/"],
        }
    )
    pq.write_table(tbl, retailer_dir / "part-0.parquet")

    # Manifest 1 (earlier): stop_reason="error", total_available=3
    m1 = {
        "finished_at": "2026-11-16T10:00:00Z",
        "categories_detail": [
            {
                "category": "C:/1/10/",
                "stop_reason": "error",
                "total_available": 3,
            }
        ],
    }
    (retailer_dir / "metrics-run1.json").write_text(json.dumps(m1), encoding="utf-8")

    # Manifest 2 (later): stop_reason="exhausted", products=0, total_available=None
    m2 = {
        "finished_at": "2026-11-16T10:30:00Z",
        "categories_detail": [
            {
                "category": "C:/1/10/",
                "stop_reason": "exhausted",
                "products": 0,
                "total_available": None,
            }
        ],
    }
    (retailer_dir / "metrics-run2.json").write_text(json.dumps(m2), encoding="utf-8")

    plan_dir = catalog_dir / f"dt={dt}"
    plan_dir.mkdir(parents=True)
    plan = {
        "retailer": "metro",
        "queries": [{"query": "C:/1/10/", "label": "Lácteos > Leche"}],
        "checks": [],
    }
    (plan_dir / "metro.json").write_text(json.dumps(plan), encoding="utf-8")

    res = summarize_day(bronze_dir, catalog_dir, dt, tottus_plan=tmp_path / "tottus.json")
    metro_summary = res["metro"]
    assert metro_summary["queries"]["C:/1/10/"]["stop_reason"] == "exhausted"
    assert metro_summary["expected"] == 3
    assert metro_summary["collected"] == 2


def test_main_refuses_second_concurrent_run(tmp_path: Path) -> None:
    import fcntl
    lock_file = tmp_path / "data" / ".daily_run.lock"
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    fp = lock_file.open("w")
    fcntl.flock(fp, fcntl.LOCK_EX | fcntl.LOCK_NB)

    rc = main(["--repo", str(tmp_path)])
    assert rc == 2
    fcntl.flock(fp, fcntl.LOCK_UN)


def test_main_dry_run_prints_steps_without_running(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(["--repo", str(tmp_path), "--dry-run"])
    assert rc == 0
    captured = capsys.readouterr()
    assert "plazavea" in captured.out
    assert "tottus" in captured.out


def test_evaluate_daily_flags_plan_fallback() -> None:
    summary = {
        "metro": {
            "queries": {},
            "expected": 0,
            "collected": 0,
            "distinct_products": 10,
            "price_null_rate": 0.0,
            "department_checks": [],
        }
    }
    step_results = {
        ("metro", "discover"): StepResult(
            returncode=1, attempts=1, log_path=Path("log"), fallback_plan=True
        ),
        ("metro", "collect"): StepResult(
            returncode=0, attempts=1, log_path=Path("log")
        ),
    }
    violations = evaluate_daily(
        summary, None, step_results, missing_days=[], gate_violations=[]
    )
    assert "D7_PLAN_FALLBACK:metro" in violations


def test_summarize_day_uses_given_tottus_plan(tmp_path: Path) -> None:
    dt = date(2026, 11, 16)
    bronze_dir = tmp_path / "bronze"
    catalog_dir = tmp_path / "catalog"
    tottus_plan_file = tmp_path / "custom_tottus.json"
    tottus_plan_file.write_text(
        json.dumps(
            {
                "retailer": "tottus",
                "queries": [],
                "checks": [
                    {"query": "/tottus-pe/category/cat1/", "label": "Cat 1", "total": 100}
                ],
            }
        ),
        encoding="utf-8",
    )
    res = summarize_day(bronze_dir, catalog_dir, dt, tottus_plan=tottus_plan_file)
    assert res["tottus"]["department_checks"][0]["query"] == "/tottus-pe/category/cat1/"
    assert res["tottus"]["department_checks"][0]["total"] == 100


def test_main_dry_run_reads_user_agent_from_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("INGESTOR_USER_AGENT", "ua/env")
    rc = main(["--repo", str(tmp_path), "--dry-run"])
    assert rc == 0
    captured = capsys.readouterr()
    assert captured.out.count("--user-agent ua/env") == 7


def test_archive_day_copies_then_checks_each_target(tmp_path: Path) -> None:
    dt = date(2026, 11, 16)
    bronze_dir = tmp_path / "data" / "bronze" / f"dt={dt}"
    catalog_dir = tmp_path / "data" / "catalog" / f"dt={dt}"
    logs_dir = tmp_path / "data" / "logs" / f"dt={dt}"
    bronze_dir.mkdir(parents=True)
    catalog_dir.mkdir(parents=True)
    logs_dir.mkdir(parents=True)

    calls: list[list[str]] = []

    def mock_runner(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0)

    ok = archive_day(tmp_path, dt, "gdrive:bucket", runner=mock_runner)
    assert ok is True
    assert len(calls) == 6

    expected_calls = [
        ["rclone", "copy", str(bronze_dir), f"gdrive:bucket/bronze/dt={dt}", "--checksum"],
        ["rclone", "check", str(bronze_dir), f"gdrive:bucket/bronze/dt={dt}", "--one-way"],
        ["rclone", "copy", str(catalog_dir), f"gdrive:bucket/catalog/dt={dt}", "--checksum"],
        ["rclone", "check", str(catalog_dir), f"gdrive:bucket/catalog/dt={dt}", "--one-way"],
        ["rclone", "copy", str(logs_dir), f"gdrive:bucket/logs/dt={dt}", "--checksum"],
        ["rclone", "check", str(logs_dir), f"gdrive:bucket/logs/dt={dt}", "--one-way"],
    ]
    assert calls == expected_calls

    marker_file = tmp_path / "data" / "archive_state" / f"dt={dt}.json"
    assert marker_file.exists()
    marker_data = json.loads(marker_file.read_text(encoding="utf-8"))
    assert marker_data["remote"] == "gdrive:bucket"
    assert "verified_at" in marker_data


def test_archive_day_without_marker_when_check_fails(tmp_path: Path) -> None:
    dt = date(2026, 11, 16)
    bronze_dir = tmp_path / "data" / "bronze" / f"dt={dt}"
    bronze_dir.mkdir(parents=True)

    def mock_runner(argv, **kwargs):
        if argv[1] == "check":
            return subprocess.CompletedProcess(argv, 1)
        return subprocess.CompletedProcess(argv, 0)

    ok = archive_day(tmp_path, dt, "gdrive:bucket", runner=mock_runner)
    assert ok is False
    marker_file = tmp_path / "data" / "archive_state" / f"dt={dt}.json"
    assert not marker_file.exists()


def test_pending_archive_days_lists_days_without_marker(tmp_path: Path) -> None:
    today = date(2026, 11, 16)
    bronze = tmp_path / "data" / "bronze"
    (bronze / "dt=2026-11-14").mkdir(parents=True)
    (bronze / "dt=2026-11-15").mkdir(parents=True)
    (bronze / "dt=2026-11-16").mkdir(parents=True)
    (bronze / "dt=2026-11-17").mkdir(parents=True)  # future

    archive_state = tmp_path / "data" / "archive_state"
    archive_state.mkdir(parents=True)
    (archive_state / "dt=2026-11-14.json").write_text("{}", encoding="utf-8")

    pending = pending_archive_days(tmp_path, today)
    assert pending == [date(2026, 11, 15), date(2026, 11, 16)]


def test_prune_local_requires_marker_and_age(tmp_path: Path) -> None:
    today = date(2026, 11, 16)
    bronze = tmp_path / "data" / "bronze"
    reports = tmp_path / "data" / "reports"
    archive_state = tmp_path / "data" / "archive_state"
    reports.mkdir(parents=True)
    archive_state.mkdir(parents=True)
    (reports / "daily-2026-10-16.json").write_text("{}", encoding="utf-8")

    # Day 1: 31 days ago (2026-10-16), has marker
    d1 = today - timedelta(days=31)
    (bronze / f"dt={d1}").mkdir(parents=True)
    (archive_state / f"dt={d1}.json").write_text("{}", encoding="utf-8")

    # Day 2: 29 days ago (2026-10-18), has marker
    d2 = today - timedelta(days=29)
    (bronze / f"dt={d2}").mkdir(parents=True)
    (archive_state / f"dt={d2}.json").write_text("{}", encoding="utf-8")

    # Day 3: 31 days ago, NO marker
    d3 = d1 - timedelta(days=1)
    (bronze / f"dt={d3}").mkdir(parents=True)

    def mock_runner(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 0)

    pruned = prune_local(tmp_path, today, "gdrive:bucket", runner=mock_runner)
    assert pruned == [d1]
    assert not (bronze / f"dt={d1}").exists()
    assert (bronze / f"dt={d2}").exists()
    assert (bronze / f"dt={d3}").exists()
    assert (reports / "daily-2026-10-16.json").exists()


def test_prune_local_keeps_day_when_recheck_fails(tmp_path: Path) -> None:
    today = date(2026, 11, 16)
    bronze = tmp_path / "data" / "bronze"
    archive_state = tmp_path / "data" / "archive_state"
    archive_state.mkdir(parents=True)

    d1 = today - timedelta(days=31)
    (bronze / f"dt={d1}").mkdir(parents=True)
    (archive_state / f"dt={d1}.json").write_text("{}", encoding="utf-8")

    def mock_runner(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 1)

    pruned = prune_local(tmp_path, today, "gdrive:bucket", runner=mock_runner)
    assert pruned == []
    assert (bronze / f"dt={d1}").exists()


def test_runner_never_invoked_with_destructive_rclone_commands(tmp_path: Path) -> None:
    today = date(2026, 11, 16)
    d = today - timedelta(days=35)
    (tmp_path / "data" / "bronze" / f"dt={d}").mkdir(parents=True)
    (tmp_path / "data" / "archive_state").mkdir(parents=True, exist_ok=True)
    (tmp_path / "data" / "archive_state" / f"dt={d}.json").write_text("{}", encoding="utf-8")

    all_commands: list[list[str]] = []

    def mock_runner(argv, **kwargs):
        all_commands.append(argv)
        return subprocess.CompletedProcess(argv, 0)

    archive_day(tmp_path, d, "gdrive:bucket", runner=mock_runner)
    prune_local(tmp_path, today, "gdrive:bucket", runner=mock_runner)

    for argv in all_commands:
        for forbidden in ["sync", "delete", "purge", "move", "deletefile"]:
            assert forbidden not in argv, f"Forbidden command '{forbidden}' in {argv}"


def test_main_skips_archive_when_not_configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(ARCHIVE_REMOTE_ENV, raising=False)
    # Simulate dry run or mock run
    rc = main(["--repo", str(tmp_path), "--dry-run"])
    assert rc == 0


def test_main_flags_archive_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    today = lima_today()
    monkeypatch.setenv(ARCHIVE_REMOTE_ENV, "gdrive:bucket")
    monkeypatch.setattr("shutil.which", lambda cmd: "/usr/bin/rclone" if cmd == "rclone" else None)

    # Set up binary and lock and bronze dir
    repo = tmp_path
    binary = repo / "rust-ingestor" / "target" / "release" / "ingestor"
    binary.parent.mkdir(parents=True)
    binary.write_text("#!/bin/sh\nexit 0\n")
    binary.chmod(0o755)

    (repo / "data" / "bronze" / f"dt={today}").mkdir(parents=True)

    calls: list[list[str]] = []

    def mock_runner(argv, **kwargs):
        calls.append(argv)
        if len(argv) > 1 and argv[1] == "check":
            return subprocess.CompletedProcess(argv, 1)  # fail check
        return subprocess.CompletedProcess(argv, 0)

    rc = main(["--repo", str(repo)], runner=mock_runner)
    assert rc == 1
    report_file = repo / "data" / "reports" / f"daily-{today}.json"
    assert report_file.exists()
    report_data = json.loads(report_file.read_text(encoding="utf-8"))
    assert "D8_ARCHIVE_FAILED" in report_data["violations"]
