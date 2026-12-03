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
    BLOCKED_EXIT,
    COVERAGE_MIN,
    DROP_MAX,
    PRICE_NULL_MAX,
    RETRY_DELAY_SECS,
    Step,
    StepResult,
    build_steps,
    evaluate_daily,
    finalize_day,
    find_missing_days,
    lima_today,
    main,
    run_steps,
    summarize_day,
    write_report,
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
            "availability_status": ["in_stock", "in_stock", "in_stock"],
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
            "availability_status": ["in_stock", "in_stock"],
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


def test_summarize_day_ignores_out_of_stock_nulls(tmp_path: Path) -> None:
    dt = date(2026, 11, 16)
    bronze_dir = tmp_path / "data" / "bronze"
    catalog_dir = tmp_path / "data" / "catalog"
    retailer_dir = bronze_dir / f"dt={dt}" / "retailer=metro"
    retailer_dir.mkdir(parents=True)

    tbl = pa.Table.from_pydict({
        "product_id": ["p1", "p2", "p3"],
        "selling_price": [10.0, 12.0, None],
        "availability_status": ["in_stock", "in_stock", "out_of_stock"],
        "query_term": ["C:/1/", "C:/1/", "C:/1/"],
    })
    pq.write_table(tbl, retailer_dir / "part-0.parquet")

    res = summarize_day(bronze_dir, catalog_dir, dt, tottus_plan=tmp_path / "tottus.json")
    s = res["metro"]
    assert s["price_null_rate"] == 0.0
    assert abs(s["out_of_stock_rate"] - 1 / 3) < 1e-6


def test_evaluate_daily_flags_tables_failure() -> None:
    violations = evaluate_daily(
        {}, None, {}, missing_days=[], gate_violations=[], tables={"status": "failed"}
    )
    assert "D9_TABLES_FAILED" in violations


def test_finalize_day_builds_tables_packages_and_prunes(tmp_path: Path) -> None:
    repo = tmp_path
    d15 = date(2026, 11, 15)
    from tests.test_tables import _write_test_bronze

    _write_test_bronze(repo, d15, "metro", [{"sku_id": "1", "selling_price": 10.0}])
    (repo / "data" / "catalog" / f"dt={d15}").mkdir(parents=True)
    (repo / "data" / "logs" / f"dt={d15}").mkdir(parents=True)

    res1 = finalize_day(repo, d15)
    assert res1["status"] == "ok"
    assert res1["precios_rows"] > 0
    assert res1["packages"] == []
    assert res1["pruned"] == []

    # On 2027-01-01 with new day:
    d_jan = date(2027, 1, 1)
    _write_test_bronze(repo, d_jan, "metro", [{"sku_id": "2", "selling_price": 20.0}])
    res2 = finalize_day(repo, d_jan)
    assert res2["status"] == "ok"
    assert any("retail-intel-2026-11_2026-12" in p for p in res2["packages"])
    assert "2026-11-15" in res2["pruned"]


def test_finalize_day_does_not_prune_when_tables_fail(tmp_path: Path) -> None:
    repo = tmp_path
    d_old = date(2026, 11, 15)
    from tests.test_tables import _write_test_bronze
    _write_test_bronze(repo, d_old, "metro", [{"sku_id": "1"}])
    from scripts.tables import build_day_tables
    build_day_tables(repo, d_old)

    # Run finalize_day for today (2026-11-25) without Bronze for today:
    today = date(2026, 11, 25)
    res = finalize_day(repo, today)
    assert res["status"] == "failed"
    assert res["pruned"] == []
    assert (repo / "data" / "bronze" / f"dt={d_old}").exists()


def test_write_report_lists_packages(tmp_path: Path) -> None:
    rep_dir = tmp_path / "reports"
    pkg_dir = tmp_path / "data" / "para_drive" / "retail-intel-2026-11_2026-12"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / "sample.txt").write_text("hello", encoding="utf-8")

    tables = {
        "status": "ok",
        "precios_rows": 100,
        "productos_rows": 50,
        "packages": [str(pkg_dir)],
        "pruned": [],
    }
    j_p, m_p = write_report(rep_dir, date(2026, 11, 16), {}, [], {}, tables=tables)
    content = m_p.read_text(encoding="utf-8")
    assert "Para subir a Drive" in content
    assert "retail-intel-2026-11_2026-12" in content


def test_daily_run_has_no_rclone() -> None:
    content = Path("scripts/daily_run.py").read_text(encoding="utf-8")
    assert "rclone" not in content


def test_run_steps_skips_discover_when_todays_sliced_plan_exists(tmp_path: Path) -> None:
    repo = tmp_path
    log_dir = tmp_path / "logs"
    dt = date(2026, 11, 16)

    plan_dir = repo / "data" / "catalog" / f"dt={dt}"
    plan_dir.mkdir(parents=True)
    plan_file = plan_dir / "metro.json"
    plan_file.write_text(
        json.dumps({
            "retailer": "metro",
            "generated_at": f"{dt}T10:00:00Z",
            "source": "vtex-price-slices-v1+scope",
            "queries": [],
            "checks": [],
        }),
        encoding="utf-8",
    )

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
        return subprocess.CompletedProcess(argv, 0)

    results = run_steps(steps, repo=repo, log_dir=log_dir, runner=mock_runner)
    assert len(calls) == 1
    assert "--categories-file" in calls[0]
    assert results[("metro", "discover")].attempts == 0
    assert results[("metro", "discover")].returncode == 0
    assert results[("metro", "collect")].returncode == 0


def test_run_steps_rediscovers_when_plan_is_leaf_based_or_from_yesterday(tmp_path: Path) -> None:
    repo = tmp_path
    log_dir = tmp_path / "logs"
    dt = date(2026, 11, 16)
    dt_prev = date(2026, 11, 15)

    plan_dir = repo / "data" / "catalog" / f"dt={dt}"
    plan_dir.mkdir(parents=True)
    plan_file = plan_dir / "metro.json"

    steps = [
        Step(
            retailer="metro",
            kind="discover",
            argv=["dummy", "--retailer", "metro", "--discover-categories", f"data/catalog/dt={dt}/metro.json"],
        ),
    ]

    # Case A: Plan from today, but leaf-based
    plan_file.write_text(
        json.dumps({
            "retailer": "metro",
            "generated_at": f"{dt}T10:00:00Z",
            "source": "vtex-category-tree-v3+scope",
            "queries": [],
            "checks": [],
        }),
        encoding="utf-8",
    )
    calls_a: list[list[str]] = []
    run_steps(
        steps,
        repo=repo,
        log_dir=log_dir,
        runner=lambda a, cwd, stdout, stderr: (calls_a.append(a), subprocess.CompletedProcess(a, 0))[1],
    )
    assert len(calls_a) == 1

    # Case B: Sliced plan, but from yesterday
    plan_file.write_text(
        json.dumps({
            "retailer": "metro",
            "generated_at": f"{dt_prev}T10:00:00Z",
            "source": "vtex-price-slices-v1+scope",
            "queries": [],
            "checks": [],
        }),
        encoding="utf-8",
    )
    calls_b: list[list[str]] = []
    run_steps(
        steps,
        repo=repo,
        log_dir=log_dir,
        runner=lambda a, cwd, stdout, stderr: (calls_b.append(a), subprocess.CompletedProcess(a, 0))[1],
    )
    assert len(calls_b) == 1


def test_summarize_day_uses_live_tottus_totals_and_declared_out_of_stock(tmp_path: Path) -> None:
    dt = date(2026, 11, 16)
    bronze_dir = tmp_path / "bronze"
    catalog_dir = tmp_path / "catalog"

    # Tottus setup
    tottus_bronze = bronze_dir / f"dt={dt}" / "retailer=tottus"
    tottus_bronze.mkdir(parents=True)
    manifest = {
        "finished_at": "2026-11-16T12:00:00Z",
        "categories_detail": [
            {
                "category": "/tottus-pe/category/cat13920465/Utiles-de-aseo-y-limpieza?sortBy=derived.price.search%2Casc",
                "total_available": 705,
                "stop_reason": "exhausted",
            },
            {
                "category": "/tottus-pe/category/cat13920465/Utiles-de-aseo-y-limpieza?sortBy=derived.price.search%2Cdesc",
                "total_available": 705,
                "stop_reason": "exhausted",
            },
        ],
    }
    (tottus_bronze / "metrics-run1.json").write_text(json.dumps(manifest), encoding="utf-8")

    tottus_plan_file = tmp_path / "tottus.json"
    tottus_plan_file.write_text(
        json.dumps({
            "retailer": "tottus",
            "queries": [],
            "checks": [
                {
                    "query": "/tottus-pe/category/cat13920465/Utiles-de-aseo-y-limpieza",
                    "label": "Útiles de Aseo y Limpieza",
                    "total": 699,
                }
            ],
        }),
        encoding="utf-8",
    )

    # VTEX (Metro) setup
    vtex_plan_dir = catalog_dir / f"dt={dt}"
    vtex_plan_dir.mkdir(parents=True)
    vtex_plan_file = vtex_plan_dir / "metro.json"
    vtex_plan_file.write_text(
        json.dumps({
            "retailer": "metro",
            "source": "vtex-price-slices-v1+scope",
            "queries": [],
            "checks": [
                {
                    "query": "C:/1/",
                    "label": "Lácteos",
                    "total": 6173,
                    "total_all": 11650,
                }
            ],
        }),
        encoding="utf-8",
    )

    res = summarize_day(bronze_dir, catalog_dir, dt, tottus_plan=tottus_plan_file)
    tottus_check = res["tottus"]["department_checks"][0]
    assert tottus_check["total"] == 705

    metro_summary = res["metro"]
    assert metro_summary["declared_out_of_stock"] == 5477
    assert metro_summary["department_checks"][0]["total_all"] == 11650


def test_evaluate_daily_d3_prefers_department_checks() -> None:
    summary = {
        "tottus": {
            "queries": {
                "q1": {"stop_reason": "exhausted", "total_available": 699, "collected": 650},
                "q2": {"stop_reason": "exhausted", "total_available": 699, "collected": 650},
            },
            "expected": 1398,
            "collected": 1300,
            "distinct_products": 699,
            "price_null_rate": 0.0,
            "department_checks": [
                {
                    "query": "cat1",
                    "label": "Cat 1",
                    "total": 699,
                    "distinct_products": 699,
                }
            ],
        }
    }
    step_results = {("tottus", "collect"): StepResult(returncode=0, attempts=1, log_path=Path("log"))}
    violations = evaluate_daily(summary, None, step_results, missing_days=[], gate_violations=[])
    assert "D3_LOW_COVERAGE:tottus" not in violations


def test_write_report_shows_declared_out_of_stock(tmp_path: Path) -> None:
    rep_dir = tmp_path / "reports"
    dt = date(2026, 11, 16)
    summary = {
        "metro": {
            "distinct_products": 6000,
            "total_rows": 6000,
            "expected": 6173,
            "collected": 6000,
            "price_null_rate": 0.0,
            "out_of_stock_rate": 0.0,
            "declared_out_of_stock": 5477,
            "department_checks": [],
        }
    }
    j_p, m_p = write_report(rep_dir, dt, summary, [], {})
    content = m_p.read_text(encoding="utf-8")
    assert "Agotados declarados" in content
    assert "5,477" in content


def test_finalize_day_reports_package_and_prune_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path
    today = date(2026, 11, 16)

    from scripts import tables

    monkeypatch.setattr(
        tables,
        "build_day_tables",
        lambda r, d: {
            "status": "ok",
            "precios_rows": 10,
            "productos_rows": 5,
            "packages": [],
            "pruned": [],
        },
    )

    def failing_prune(r, d):
        raise RuntimeError("simulated prune failure")

    monkeypatch.setattr(tables, "prune_raw", failing_prune)

    res = finalize_day(repo, today)
    assert res["status"] == "ok"
    assert "simulated prune failure" in str(res.get("prune_error"))


def test_evaluate_daily_flags_package_and_prune_failures() -> None:
    tables_data = {
        "status": "ok",
        "precios_rows": 10,
        "productos_rows": 5,
        "package_error": "package creation failed",
        "prune_error": "prune disk read error",
    }
    violations = evaluate_daily(
        {}, None, {}, missing_days=[], gate_violations=[], tables=tables_data
    )
    assert "D10_PACKAGE_FAILED" in violations
    assert "D11_PRUNE_FAILED" in violations


def test_run_steps_blocked_discover_skips_fallback_and_collect(tmp_path: Path) -> None:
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
        if "--discover-categories" in argv:
            return subprocess.CompletedProcess(argv, BLOCKED_EXIT)
        return subprocess.CompletedProcess(argv, 0)

    results = run_steps(steps, repo=repo, log_dir=log_dir, runner=mock_runner)
    target_plan = repo / "data" / "catalog" / f"dt={dt}" / "metro.json"
    assert not target_plan.exists()
    assert len(calls) == 1
    disc_res = results[("metro", "discover")]
    assert disc_res.blocked is True
    assert disc_res.fallback_plan is False
    assert disc_res.returncode == BLOCKED_EXIT
    coll_res = results[("metro", "collect")]
    assert coll_res.attempts == 0
    assert coll_res.returncode != 0


def test_run_steps_does_not_retry_blocked_collect(tmp_path: Path) -> None:
    repo = tmp_path
    log_dir = tmp_path / "logs"
    steps = [
        Step(retailer="metro", kind="collect", argv=["echo", "test"]),
    ]

    calls: list[list[str]] = []
    sleeps: list[float] = []

    def mock_runner(argv, cwd, stdout, stderr):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, BLOCKED_EXIT)

    def mock_sleep(secs: float) -> None:
        sleeps.append(secs)

    results = run_steps(steps, repo=repo, log_dir=log_dir, runner=mock_runner, sleep=mock_sleep)
    assert len(calls) == 1
    assert sleeps == []
    res = results[("metro", "collect")]
    assert res.returncode == BLOCKED_EXIT
    assert res.attempts == 1
    assert res.blocked is True


def test_evaluate_daily_flags_blocked_retailer() -> None:
    summary = {
        "metro": {
            "queries": {},
            "expected": 0,
            "collected": 0,
            "distinct_products": 0,
            "price_null_rate": 0.0,
            "department_checks": [],
        }
    }
    step_results = {
        ("metro", "collect"): StepResult(
            returncode=BLOCKED_EXIT, attempts=1, log_path=Path("log"), blocked=True
        ),
    }
    violations = evaluate_daily(
        summary=summary,
        previous=None,
        step_results=step_results,
        missing_days=[],
        gate_violations=[],
    )
    assert "D12_BLOCKED:metro" in violations
    assert "D1_RETAILER_FAILED:metro" in violations


def test_evaluate_daily_flags_incomplete_on_blocked_query() -> None:
    summary = {
        "metro": {
            "queries": {
                "C:/1/": {
                    "stop_reason": "blocked",
                    "total_available": 100,
                    "collected": 50,
                }
            },
            "expected": 100,
            "collected": 50,
            "distinct_products": 50,
            "price_null_rate": 0.0,
            "department_checks": [],
        }
    }
    step_results = {
        ("metro", "collect"): StepResult(
            returncode=BLOCKED_EXIT, attempts=1, log_path=Path("log"), blocked=True
        ),
    }
    violations = evaluate_daily(
        summary=summary,
        previous=None,
        step_results=step_results,
        missing_days=[],
        gate_violations=[],
    )
    assert "D2_INCOMPLETE:metro" in violations


def test_main_notifies_blocked_retailers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    binary = tmp_path / "rust-ingestor" / "target" / "release" / "ingestor"
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.touch()

    notifications: list[str] = []
    monkeypatch.setattr("scripts.daily_run.notify", lambda msg: notifications.append(msg))

    def mock_runner(argv, cwd, stdout, stderr):
        if "--retailer" in argv and "wong" in argv and "--categories-file" in argv:
            return subprocess.CompletedProcess(argv, BLOCKED_EXIT)
        return subprocess.CompletedProcess(argv, 0)

    rc = main(["--repo", str(tmp_path)], runner=mock_runner)
    assert rc != 0
    assert any("wong" in n and "403/429" in n for n in notifications)


def test_write_report_includes_kpis_section_and_phase_timings(tmp_path: Path) -> None:
    report_dir = tmp_path / "reports"
    today = date(2026, 11, 16)
    summary = {
        "metro": {
            "expected": 10,
            "collected": 10,
            "distinct_products": 10,
            "total_rows": 10,
            "price_null_rate": 0.0,
            "out_of_stock_rate": 0.0,
        }
    }
    step_results = {
        ("metro", "collect"): StepResult(
            returncode=0, attempts=1, log_path=Path("log"), duration_secs=5.0
        )
    }
    kpi_rows = [
        {
            "retailer": "metro",
            "duration_secs": 5.0,
            "skus_per_sec": 2.0,
            "p95_latency_ms": 300.0,
            "peak_ram_mb": 40.0,
            "coverage_rate": 1.0,
            "gtin_valid_rate": 0.9,
            "sku_churn_new_rate": 0.05,
            "price_inversion_rate": 0.0,
        }
    ]
    phase_timings = {
        "discover_secs": 1.0,
        "collect_secs": 5.0,
        "tables_secs": 0.5,
        "prune_secs": 0.1,
        "total_secs": 6.6,
    }

    j_path, md_path = write_report(
        report_dir,
        today,
        summary,
        violations=[],
        step_results=step_results,
        tables={"status": "ok", "precios_rows": 10, "productos_rows": 10},
        phase_timings=phase_timings,
        disk_free_gib=55.0,
        kpi_rows=kpi_rows,
        sla_7d=1.0,
    )

    data = json.loads(j_path.read_text(encoding="utf-8"))
    assert data["phase_timings"]["total_secs"] == 6.6
    assert data["disk_free_gib"] == 55.0

    md_content = md_path.read_text(encoding="utf-8")
    assert "## KPIs de Ingeniería y Calidad" in md_content
    assert "**SLA Corrida Limpia (7 días):** `100.0%`" in md_content
    assert "| metro | 5.0s | 2 SKU/s | 300ms | 40.0MB | 100.0% | 90.0% | 5.0% | 0.00% |" in md_content


def test_daily_run_main_survives_kpi_recording_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    binary = tmp_path / "rust-ingestor" / "target" / "release" / "ingestor"
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.touch()

    # Create dummy bronze and catalog structures for clean run
    today = date(2026, 11, 16)
    monkeypatch.setattr("scripts.daily_run.lima_today", lambda now=None: today)

    def mock_runner(argv, cwd, stdout, stderr):
        return subprocess.CompletedProcess(argv, 0)

    from scripts import kpis

    def broken_record(*args, **kwargs):
        raise RuntimeError("simulated kpi failure")

    monkeypatch.setattr(kpis, "record_day_kpis", broken_record)

    # Mock inspect_bronze audit & gate
    monkeypatch.setattr("scripts.inspect_bronze.audit_bronze", lambda *a, **k: {})
    monkeypatch.setattr("scripts.inspect_bronze.evaluate_gate", lambda *a, **k: [])
    monkeypatch.setattr(
        "scripts.daily_run.summarize_day",
        lambda *a, **k: {
            r: {
                "expected": 1,
                "collected": 1,
                "distinct_products": 1,
                "total_rows": 1,
                "price_null_rate": 0.0,
                "out_of_stock_rate": 0.0,
                "queries": {},
                "department_checks": [],
            }
            for r in ("plazavea", "metro", "wong", "tottus")
        },
    )
    monkeypatch.setattr(
        "scripts.daily_run.finalize_day",
        lambda *a, **k: {
            "status": "ok",
            "precios_rows": 4,
            "productos_rows": 4,
            "packages": [],
            "pruned": [],
            "package_error": None,
            "prune_error": None,
        },
    )

    rc = main(["--repo", str(tmp_path)], runner=mock_runner)
    assert rc == 0
    rep_md = tmp_path / "data" / "reports" / f"daily-{today}.md"
    assert rep_md.exists()
    assert "No fue posible registrar los KPIs diarios" in rep_md.read_text(encoding="utf-8")


def test_evaluate_daily_flags_d13_identidad_failed() -> None:
    violations = evaluate_daily(
        summary={},
        previous=None,
        step_results={},
        missing_days=[],
        gate_violations=[],
        tables={"status": "ok"},
        identidad={"status": "failed", "error": "pg down"},
    )
    assert "D13_IDENTIDAD_FAILED" in violations

    violations_ok = evaluate_daily(
        summary={},
        previous=None,
        step_results={},
        missing_days=[],
        gate_violations=[],
        tables={"status": "ok"},
        identidad={"status": "ok"},
    )
    assert "D13_IDENTIDAD_FAILED" not in violations_ok


def test_run_identity_step_skips_when_pgdatabase_unset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts.daily_run import run_identity_step

    monkeypatch.delenv("PGDATABASE", raising=False)
    res = run_identity_step(tmp_path, date(2026, 11, 25))
    assert res["status"] == "skipped"


def test_run_identity_step_fail_safe_on_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts.daily_run import run_identity_step

    monkeypatch.setenv("PGDATABASE", "retail_intel_fake")
    monkeypatch.setattr("scripts.matching.fichas.build_fichas", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    res = run_identity_step(tmp_path, date(2026, 11, 25))
    assert res["status"] == "failed"
    assert "boom" in res["error"]


def test_run_identity_step_runs_fichas_identidad_equivalentes_and_historial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts.daily_run import run_identity_step

    monkeypatch.setenv("PGDATABASE", "retail_intel_test")
    order: list[str] = []

    monkeypatch.setattr(
        "scripts.matching.fichas.build_fichas",
        lambda repo, dt=None: (order.append("fichas"), {"nuevos": 3, "reprocesados": 1})[1],
    )
    monkeypatch.setattr(
        "scripts.matching.identidad.run_identity_sync",
        lambda repo, dry_run=False, export_parquet=True: (
            order.append("identidad"),
            {
                "rule_version": "v1.0.0+abc",
                "skus_total": 50,
                "skus_skipped": 46,
                "skus_processed": 4,
                "decisions": {"N1": 2, "N1b": 0, "N2": 1, "provisional": 1},
                "queued_review": 0,
            },
        )[1],
    )
    monkeypatch.setattr(
        "scripts.matching.equivalentes.sync_comparison_groups",
        lambda repo, dry_run=False: (
            order.append("equivalentes"),
            {"groups_active": 161, "trade_items_assigned": 5557},
        )[1],
    )
    monkeypatch.setattr(
        "scripts.historial.open_history",
        lambda repo: (order.append("historial"), (repo / "data/historial.duckdb", []))[1],
    )
    cand_kwargs: dict[str, object] = {}
    monkeypatch.setattr(
        "scripts.matching.probabilistico.enqueue_probabilistic_candidates",
        lambda repo, **kw: (
            order.append("candidatos"),
            cand_kwargs.update(kw),
            {
                "candidates_generated": 12,
                "pending_after": 428,
                "skipped_at_cap": False,
            },
        )[2],
    )

    res = run_identity_step(tmp_path, date(2026, 11, 25))
    assert order == ["fichas", "identidad", "equivalentes", "historial", "candidatos"]
    assert cand_kwargs["retailer"] is None
    assert cand_kwargs["max_pending"] == 500
    assert res["status"] == "ok"
    assert res["equivalentes_grupos"] == 161
    assert res["equivalentes_asignados"] == 5557
    assert res["candidatos_status"] == "ok"
    assert res["candidatos_encolados"] == 12
    assert res["candidatos_pendientes"] == 428
    assert res["candidatos_tope"] == 500


def test_run_identity_step_candidatos_fail_safe_and_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts.daily_run import run_identity_step

    monkeypatch.setenv("PGDATABASE", "retail_intel_test")
    monkeypatch.setattr("scripts.matching.fichas.build_fichas", lambda repo, dt=None: {"nuevos": 0, "reprocesados": 0})
    monkeypatch.setattr(
        "scripts.matching.identidad.run_identity_sync",
        lambda repo, dry_run=False, export_parquet=True: {
            "rule_version": "v1.0.0+abc",
            "skus_total": 10,
            "skus_skipped": 10,
            "skus_processed": 0,
            "decisions": {},
            "queued_review": 0,
        },
    )
    monkeypatch.setattr(
        "scripts.matching.equivalentes.sync_comparison_groups",
        lambda repo, dry_run=False: {"groups_active": 1, "trade_items_assigned": 2},
    )
    monkeypatch.setattr(
        "scripts.historial.open_history",
        lambda repo: (repo / "data/historial.duckdb", []),
    )
    monkeypatch.setattr(
        "scripts.matching.probabilistico.enqueue_probabilistic_candidates",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("cand boom")),
    )

    res = run_identity_step(tmp_path, date(2026, 11, 25))
    assert res["status"] == "ok"
    assert res["candidatos_status"] == "failed"
    assert "cand boom" in res["candidatos_error"]

    _, mpath = write_report(
        tmp_path,
        date(2026, 11, 25),
        summary={},
        violations=[],
        step_results={},
        tables={"status": "ok", "precios_rows": 10, "productos_rows": 10},
        identidad={
            "status": "ok",
            "rule_version": "v1.0.0+abc",
            "duration_secs": 1.2,
            "skus_total": 10,
            "skus_processed": 0,
            "skus_skipped": 10,
            "decisions": {},
            "queued_review": 0,
            "candidatos_status": "ok",
            "candidatos_encolados": 5,
            "candidatos_pendientes": 500,
            "candidatos_tope": 500,
            "candidatos_omitido_por_tope": False,
        },
    )
    md = mpath.read_text(encoding="utf-8")
    assert "Candidatos probabilísticos (FS v1):" in md
    assert "nuevos `5`" in md


def test_write_report_includes_identidad_section(tmp_path: Path) -> None:
    dt = date(2026, 11, 25)
    jpath, mpath = write_report(
        tmp_path,
        dt,
        summary={},
        violations=[],
        step_results={},
        tables={"status": "ok", "precios_rows": 10, "productos_rows": 10},
        identidad={
            "status": "ok",
            "rule_version": "v1.0.0+abc",
            "duration_secs": 3.21,
            "skus_total": 100,
            "skus_processed": 2,
            "skus_skipped": 98,
            "decisions": {"N1": 1, "N1b": 0, "N2": 1, "provisional": 0},
            "queued_review": 0,
            "equivalentes_grupos": 161,
            "equivalentes_asignados": 5557,
        },
    )
    data = json.loads(jpath.read_text(encoding="utf-8"))
    assert data["identidad"]["status"] == "ok"
    md = mpath.read_text(encoding="utf-8")
    assert "## Identidad Canónica y Fichas (E1.8)" in md
    assert "N1=1" in md and "N2=1" in md
    assert "equivalentes" in md and "5,557" in md


def test_summarize_day_tottus_prefix_match_no_like_wildcard_collision(tmp_path: Path) -> None:
    from datetime import date
    from scripts import daily_run
    import pyarrow as pa
    import pyarrow.parquet as pq

    dt = date(2026, 12, 3)
    date_str = dt.isoformat()
    run_id = "test_prefix"
    raw_dir = tmp_path / "data" / "bronze" / f"dt={date_str}" / "retailer=tottus"
    raw_dir.mkdir(parents=True)
    catalog_dir = tmp_path / "data" / "catalog" / f"dt={date_str}"
    catalog_dir.mkdir(parents=True)

    # Create a parquet with two queries: one matching check_prefix, one with _ or % collision
    table = pa.table(
        {
            "product_id": ["p1", "p2"],
            "query_term": [
                "/tottus-pe/category/cat1/A?sortBy=asc",
                "/tottus-pe/category/cat1_extra/A?sortBy=asc",
            ],
            "selling_price": [10.0, 20.0],
            "availability_status": ["in_stock", "in_stock"],
        }
    )
    pq.write_table(table, raw_dir / "part-0.parquet")

    plan = {
        "retailer": "tottus",
        "checks": [
            {"query": "/tottus-pe/category/cat1/A", "label": "Cat 1", "total": 10},
        ],
    }
    (catalog_dir / "tottus.json").write_text(json.dumps(plan), encoding="utf-8")

    # Also test _query_matches_check directly
    assert daily_run._query_matches_check("tottus", "/tottus-pe/category/cat1/A?sortBy=asc", "/tottus-pe/category/cat1/A")
    assert not daily_run._query_matches_check("tottus", "/tottus-pe/category/cat1_extra/A?sortBy=asc", "/tottus-pe/category/cat1/A")
    assert daily_run._query_matches_check("plazavea", "C:/1/2/", "C:/1/")

    summary = daily_run.summarize_day(
        tmp_path / "data" / "bronze",
        tmp_path / "data" / "catalog",
        dt,
        tottus_plan=catalog_dir / "tottus.json",
    )
    chks = summary["tottus"]["department_checks"]
    assert len(chks) == 1
    assert chks[0]["distinct_products"] == 1
    assert chks[0]["plan_total"] == 10


def test_evaluate_daily_d3_flags_vanished_tottus_category_zero_total() -> None:
    from scripts import daily_run
    summary = {
        "tottus": {
            "distinct_products": 100,
            "expected": 100,
            "collected": 100,
            "null_price_pct": 0.0,
            "price_null_rate": 0.0,
            "oos_pct": 0.0,
            "oos_rate": 0.0,
            "queries": {},
            "department_checks": [
                {
                    "query": "/tottus-pe/category/cat1/A",
                    "label": "Cat 1",
                    "total": 0,
                    "plan_total": 50,
                    "distinct_products": 0,
                }
            ],
        }
    }
    violations = daily_run.evaluate_daily(summary, None, {}, [], [])
    assert "D3_LOW_COVERAGE:tottus" in violations


def test_evaluate_daily_d3_flags_asymmetric_zero_collected_query() -> None:
    from scripts import daily_run
    summary = {
        "tottus": {
            "distinct_products": 100,
            "expected": 100,
            "collected": 100,
            "null_price_pct": 0.0,
            "price_null_rate": 0.0,
            "oos_pct": 0.0,
            "oos_rate": 0.0,
            "queries": {
                "q1": {"total_available": 500, "collected": 0, "stop_reason": "ok"},
            },
            "department_checks": [
                {
                    "query": "/tottus-pe/category/cat1/A",
                    "label": "Cat 1",
                    "total": 100,
                    "plan_total": 100,
                    "distinct_products": 100,
                }
            ],
        }
    }
    violations = daily_run.evaluate_daily(summary, None, {}, [], [])
    assert "D3_LOW_COVERAGE:tottus" in violations


def test_write_report_details_low_coverage_checks_in_markdown(tmp_path: Path) -> None:
    from scripts import daily_run
    summary = {
        "tottus": {
            "distinct_products": 50,
            "total_rows": 50,
            "expected": 100,
            "collected": 50,
            "null_price_pct": 0.0,
            "price_null_rate": 0.0,
            "oos_pct": 0.0,
            "oos_rate": 0.0,
            "declared_oos_count": 0,
            "queries": {},
            "department_checks": [
                {
                    "query": "/tottus-pe/category/cat1/A",
                    "label": "Cat 1",
                    "total": 100,
                    "plan_total": 100,
                    "distinct_products": 50,
                }
            ],
        }
    }
    from datetime import date
    jpath, mpath = daily_run.write_report(
        tmp_path,
        date(2026, 12, 3),
        summary,
        ["D3_LOW_COVERAGE:tottus"],
        {},
    )
    md = mpath.read_text(encoding="utf-8")
    assert "D3_LOW_COVERAGE:tottus" in md
    assert "Cat 1" in md
    assert "50/100" in md




