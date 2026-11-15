#!/usr/bin/env python3
"""Daily orchestrator for retail-intel-pe E1.7 full catalog coverage."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any, Callable

import duckdb

RETAILERS: tuple[str, ...] = ("plazavea", "metro", "wong", "tottus")
VTEX_RETAILERS: tuple[str, ...] = ("plazavea", "metro", "wong")
COVERAGE_MIN: float = 0.98
DROP_MAX: float = 0.15
PRICE_NULL_MAX: float = 0.05
MIN_FREE_GIB: int = 5
RETRY_DELAY_SECS: int = 600
LIMA: timezone = timezone(timedelta(hours=-5))
ARCHIVE_REMOTE_ENV: str = "RETAIL_INTEL_ARCHIVE_REMOTE"
LOCAL_RETENTION_DAYS: int = 30


@dataclass(frozen=True)
class Step:
    retailer: str
    kind: str  # "discover" | "collect"
    argv: list[str]


@dataclass
class StepResult:
    returncode: int
    attempts: int
    log_path: Path
    fallback_plan: bool = False


def lima_today(now: datetime | None = None) -> date:
    """Returns today's date in America/Lima (UTC-5 fixed)."""
    if now is None:
        now = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(LIMA).date()


def build_steps(
    repo: Path,
    dt: date,
    *,
    binary: Path,
    user_agent: str | None = None,
) -> list[Step]:
    """Builds the 7 daily ingestor steps in strict deterministic sequence."""
    steps: list[Step] = []

    for r in VTEX_RETAILERS:
        discover_argv = [
            str(binary),
            "--retailer",
            r,
            "--discover-categories",
            f"data/catalog/dt={dt}/{r}.json",
            "--scope-file",
            "config/catalog/scope.json",
        ]
        if user_agent is not None:
            discover_argv.extend(["--user-agent", user_agent])
        steps.append(Step(retailer=r, kind="discover", argv=discover_argv))

        collect_argv = [
            str(binary),
            "--retailer",
            r,
            "--categories-file",
            f"data/catalog/dt={dt}/{r}.json",
            "--page-size",
            "50",
            "--max-pages",
            "50",
            "--resume",
            "--output-dir",
            "data/bronze",
        ]
        if user_agent is not None:
            collect_argv.extend(["--user-agent", user_agent])
        steps.append(Step(retailer=r, kind="collect", argv=collect_argv))

    tottus_argv = [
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
    ]
    if user_agent is not None:
        tottus_argv.extend(["--user-agent", user_agent])
    steps.append(Step(retailer="tottus", kind="collect", argv=tottus_argv))

    return steps


def run_steps(
    steps: list[Step],
    *,
    repo: Path,
    log_dir: Path,
    runner: Callable[..., Any] = subprocess.run,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[tuple[str, str], StepResult]:
    """Runs steps sequentially with log redirection, retry and plan fallback."""
    log_dir.mkdir(parents=True, exist_ok=True)
    results: dict[tuple[str, str], StepResult] = {}
    failed_discover: set[str] = set()

    for step in steps:
        key = (step.retailer, step.kind)
        log_path = log_dir / f"{step.retailer}-{step.kind}.log"

        if step.kind == "collect" and step.retailer in failed_discover:
            results[key] = StepResult(returncode=1, attempts=0, log_path=log_path)
            continue

        with log_path.open("a", encoding="utf-8") as log_file:
            res = runner(step.argv, cwd=repo, stdout=log_file, stderr=subprocess.STDOUT)
            attempts = 1

            if res.returncode != 0:
                if step.kind == "discover":
                    # Parse target plan path from discover arguments
                    try:
                        disc_idx = step.argv.index("--discover-categories")
                        target_path = repo / step.argv[disc_idx + 1]
                        dt_str = target_path.parent.name.split("=")[1]
                        dt = date.fromisoformat(dt_str)
                        prev_dt = dt - timedelta(days=1)
                        prev_plan = (
                            repo
                            / "data"
                            / "catalog"
                            / f"dt={prev_dt}"
                            / f"{step.retailer}.json"
                        )
                    except (ValueError, IndexError):
                        prev_plan = Path("missing")

                    if prev_plan.exists():
                        target_path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(prev_plan, target_path)
                        log_file.write(
                            f"Discover failed; copied previous plan from {prev_plan} to {target_path}\n"
                        )
                        log_file.flush()
                        results[key] = StepResult(
                            returncode=res.returncode,
                            attempts=attempts,
                            log_path=log_path,
                            fallback_plan=True,
                        )
                    else:
                        failed_discover.add(step.retailer)
                        results[key] = StepResult(
                            returncode=res.returncode,
                            attempts=attempts,
                            log_path=log_path,
                            fallback_plan=False,
                        )
                elif step.kind == "collect":
                    sleep(RETRY_DELAY_SECS)
                    res_retry = runner(
                        step.argv, cwd=repo, stdout=log_file, stderr=subprocess.STDOUT
                    )
                    attempts = 2
                    results[key] = StepResult(
                        returncode=res_retry.returncode,
                        attempts=attempts,
                        log_path=log_path,
                    )
                else:
                    results[key] = StepResult(
                        returncode=res.returncode,
                        attempts=attempts,
                        log_path=log_path,
                    )
            else:
                results[key] = StepResult(
                    returncode=0, attempts=attempts, log_path=log_path
                )

    return results


def summarize_day(
    bronze_dir: Path,
    catalog_dir: Path,
    dt: date,
    *,
    tottus_plan: Path,
) -> dict[str, Any]:
    """Summarizes collection results, totals and department coverage per retailer."""
    summary: dict[str, Any] = {}

    for r in RETAILERS:
        retailer_dir = bronze_dir / f"dt={dt}" / f"retailer={r}"
        metrics_files = (
            sorted(retailer_dir.glob("metrics-*.json")) if retailer_dir.exists() else []
        )

        manifests: list[dict[str, Any]] = []
        for mf in metrics_files:
            try:
                manifests.append(json.loads(mf.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                pass

        manifests.sort(key=lambda m: str(m.get("finished_at", "")))

        latest_stop_reason: dict[str, str] = {}
        max_total_available: dict[str, int] = {}

        for m in manifests:
            for cat in m.get("categories_detail", []):
                q = cat.get("category", "")
                if not q:
                    continue
                if cat.get("stop_reason"):
                    latest_stop_reason[q] = cat["stop_reason"]
                tot = cat.get("total_available")
                if tot is not None:
                    prev_tot = max_total_available.get(q)
                    if prev_tot is None or tot > prev_tot:
                        max_total_available[q] = tot

        parquet_files = (
            sorted(retailer_dir.glob("part-*.parquet")) if retailer_dir.exists() else []
        )
        distinct_by_query: dict[str, int] = {}
        distinct_products = 0
        total_rows = 0
        null_prices = 0

        if parquet_files:
            file_args = [str(p) for p in parquet_files]
            with duckdb.connect(database=":memory:") as con:
                overall = con.execute(
                    """
                    SELECT 
                        COUNT(DISTINCT product_id) as dist_p,
                        COUNT(*) as cnt,
                        COUNT(CASE WHEN selling_price IS NULL THEN 1 END) as null_p
                    FROM read_parquet(?, hive_partitioning=false, union_by_name=true)
                    """,
                    [file_args],
                ).fetchone()
                if overall:
                    distinct_products = int(overall[0])
                    total_rows = int(overall[1])
                    null_prices = int(overall[2])

                q_rows = con.execute(
                    """
                    SELECT 
                        query_term,
                        COUNT(DISTINCT product_id) as dist_p
                    FROM read_parquet(?, hive_partitioning=false, union_by_name=true)
                    WHERE query_term IS NOT NULL
                    GROUP BY query_term
                    """,
                    [file_args],
                ).fetchall()
                for q_term, q_count in q_rows:
                    distinct_by_query[str(q_term)] = int(q_count)

        if r in VTEX_RETAILERS:
            plan_file = catalog_dir / f"dt={dt}" / f"{r}.json"
        else:
            plan_file = tottus_plan

        plan_checks: list[dict[str, Any]] = []
        if plan_file.exists():
            try:
                plan_data = json.loads(plan_file.read_text(encoding="utf-8"))
                plan_checks = plan_data.get("checks", [])
            except (OSError, json.JSONDecodeError):
                pass

        dept_checks: list[dict[str, Any]] = []
        for chk in plan_checks:
            q_prefix = chk.get("query", "")
            dept_distinct = 0
            if parquet_files and q_prefix:
                with duckdb.connect(database=":memory:") as con:
                    res = con.execute(
                        """
                        SELECT COUNT(DISTINCT product_id) 
                        FROM read_parquet(?, hive_partitioning=false, union_by_name=true)
                        WHERE query_term LIKE ?
                        """,
                        [[str(p) for p in parquet_files], f"{q_prefix}%"],
                    ).fetchone()
                    if res and res[0] is not None:
                        dept_distinct = int(res[0])
            dept_checks.append(
                {
                    "query": q_prefix,
                    "label": chk.get("label", ""),
                    "total": chk.get("total"),
                    "distinct_products": dept_distinct,
                }
            )

        queries_summary: dict[str, Any] = {}
        expected = 0
        collected = 0

        all_queries = set(latest_stop_reason.keys()) | set(max_total_available.keys())
        for q in sorted(all_queries):
            tot = max_total_available.get(q)
            coll = distinct_by_query.get(q, 0)
            if tot is not None:
                expected += tot
                collected += coll
            queries_summary[q] = {
                "stop_reason": latest_stop_reason.get(q),
                "total_available": tot,
                "collected": coll,
            }

        price_null_rate = (null_prices / total_rows) if total_rows > 0 else 0.0

        summary[r] = {
            "queries": queries_summary,
            "expected": expected,
            "collected": collected,
            "distinct_products": distinct_products,
            "total_rows": total_rows,
            "price_null_rate": price_null_rate,
            "department_checks": dept_checks,
        }

    return summary


def find_missing_days(report_dir: Path, today: date) -> list[str]:
    """Finds missing report days between the latest report and today."""
    if not report_dir.exists():
        return []

    dates: list[date] = []
    for p in report_dir.glob("daily-*.json"):
        stem = p.stem[len("daily-") :]
        try:
            d = date.fromisoformat(stem)
            if d < today:
                dates.append(d)
        except ValueError:
            pass

    if not dates:
        return []

    last_date = max(dates)
    missing: list[str] = []
    curr = last_date + timedelta(days=1)
    while curr < today:
        if not (report_dir / f"daily-{curr}.json").exists():
            missing.append(curr.isoformat())
        curr += timedelta(days=1)

    return missing


def archive_targets(repo: Path, dt: date) -> list[tuple[Path, str]]:
    """Returns pairs of (existing local path, relative destination path) for a day."""
    candidates = [
        (repo / "data" / "bronze" / f"dt={dt}", f"bronze/dt={dt}"),
        (repo / "data" / "catalog" / f"dt={dt}", f"catalog/dt={dt}"),
        (repo / "data" / "logs" / f"dt={dt}", f"logs/dt={dt}"),
    ]
    return [(path, rel) for path, rel in candidates if path.exists()]


def archive_day(
    repo: Path,
    dt: date,
    remote: str,
    *,
    runner: Callable[..., Any] = subprocess.run,
) -> bool:
    """Copies and verifies all targets for a day to remote using rclone."""
    targets = archive_targets(repo, dt)
    if not targets:
        return False

    for local, rel in targets:
        res_copy = runner(["rclone", "copy", str(local), f"{remote}/{rel}", "--checksum"])
        if res_copy.returncode != 0:
            return False
        res_check = runner(["rclone", "check", str(local), f"{remote}/{rel}", "--one-way"])
        if res_check.returncode != 0:
            return False

    marker_dir = repo / "data" / "archive_state"
    marker_dir.mkdir(parents=True, exist_ok=True)
    marker_file = marker_dir / f"dt={dt}.json"
    marker_data = {
        "remote": remote,
        "verified_at": datetime.now(timezone.utc).isoformat(),
    }
    marker_file.write_text(json.dumps(marker_data, indent=2), encoding="utf-8")
    return True


def pending_archive_days(repo: Path, today: date) -> list[date]:
    """Finds unarchived days (<= today) with local bronze data."""
    bronze_dir = repo / "data" / "bronze"
    if not bronze_dir.exists():
        return []

    archive_state_dir = repo / "data" / "archive_state"
    pending: list[date] = []

    for p in bronze_dir.glob("dt=*"):
        if not p.is_dir():
            continue
        stem = p.name[len("dt=") :]
        try:
            d = date.fromisoformat(stem)
        except ValueError:
            continue

        if d <= today:
            marker = archive_state_dir / f"dt={d}.json"
            if not marker.exists():
                pending.append(d)

    return sorted(pending)


def prune_local(
    repo: Path,
    today: date,
    remote: str,
    *,
    retention_days: int = LOCAL_RETENTION_DAYS,
    runner: Callable[..., Any] = subprocess.run,
) -> list[date]:
    """Prunes local bronze, catalog and logs older than retention_days if verified in Drive."""
    bronze_dir = repo / "data" / "bronze"
    if not bronze_dir.exists():
        return []

    cutoff = today - timedelta(days=retention_days)
    archive_state_dir = repo / "data" / "archive_state"
    pruned: list[date] = []

    for p in sorted(bronze_dir.glob("dt=*")):
        if not p.is_dir():
            continue
        stem = p.name[len("dt=") :]
        try:
            d = date.fromisoformat(stem)
        except ValueError:
            continue

        if d < cutoff:
            marker = archive_state_dir / f"dt={d}.json"
            if not marker.exists():
                continue

            targets = archive_targets(repo, d)
            if not targets:
                continue

            all_ok = True
            for local, rel in targets:
                res_check = runner(
                    ["rclone", "check", str(local), f"{remote}/{rel}", "--one-way"]
                )
                if res_check.returncode != 0:
                    all_ok = False
                    break

            if all_ok:
                for local, _ in targets:
                    if local.is_dir():
                        shutil.rmtree(local)
                    elif local.is_file():
                        local.unlink()
                pruned.append(d)

    return sorted(pruned)


def evaluate_daily(
    summary: dict[str, Any],
    previous: dict[str, Any] | None,
    step_results: dict[tuple[str, str], StepResult],
    missing_days: list[str],
    gate_violations: list[str],
    archive: dict[str, Any] | None = None,
) -> list[str]:
    """Evaluates business and operational rules D0-D6."""
    violations: list[str] = []

    if missing_days:
        violations.append("D0_MISSING_DAYS")

    for r in RETAILERS:
        if r not in summary and (r, "collect") not in step_results:
            continue

        discover_res = step_results.get((r, "discover"))
        if discover_res is not None and discover_res.fallback_plan:
            violations.append(f"D7_PLAN_FALLBACK:{r}")

        collect_res = step_results.get((r, "collect"))
        if collect_res is not None and collect_res.returncode != 0:
            violations.append(f"D1_RETAILER_FAILED:{r}")

        r_sum = summary.get(r, {})
        queries = r_sum.get("queries", {})
        if any(
            q_info.get("stop_reason") in ("max_pages", "query_cap", "error")
            for q_info in queries.values()
        ):
            violations.append(f"D2_INCOMPLETE:{r}")

        expected = r_sum.get("expected", 0)
        collected = r_sum.get("collected", 0)
        is_low = False
        if expected > 0 and (collected / expected) < COVERAGE_MIN:
            is_low = True

        for chk in r_sum.get("department_checks", []):
            chk_tot = chk.get("total")
            chk_dp = chk.get("distinct_products", 0)
            if (
                chk_tot is not None
                and chk_tot > 0
                and (chk_dp / chk_tot) < COVERAGE_MIN
            ):
                is_low = True

        if is_low:
            violations.append(f"D3_LOW_COVERAGE:{r}")

        if previous and r in previous:
            prev_dp = previous[r].get("distinct_products", 0)
            curr_dp = r_sum.get("distinct_products", 0)
            if prev_dp > 0 and ((prev_dp - curr_dp) / prev_dp) > DROP_MAX:
                violations.append(f"D4_DROP:{r}")

        if r_sum.get("price_null_rate", 0.0) > PRICE_NULL_MAX:
            violations.append(f"D5_PRICE_NULLS:{r}")

    if gate_violations:
        violations.append("D6_GATE")

    if archive and archive.get("status") == "failed":
        violations.append("D8_ARCHIVE_FAILED")

    return violations


def write_report(
    report_dir: Path,
    dt: date,
    summary: dict[str, Any],
    violations: list[str],
    step_results: dict[tuple[str, str], StepResult],
    archive: dict[str, Any] | None = None,
) -> tuple[Path, Path]:
    """Writes JSON and Markdown daily run reports."""
    report_dir.mkdir(parents=True, exist_ok=True)
    json_path = report_dir / f"daily-{dt}.json"
    md_path = report_dir / f"daily-{dt}.md"

    serialized_steps = {
        f"{k[0]}:{k[1]}": asdict(v) | {"log_path": str(v.log_path)}
        for k, v in step_results.items()
    }

    report_data = {
        "date": dt.isoformat(),
        "violations": violations,
        "summary": summary,
        "step_results": serialized_steps,
        "archive": archive or {"status": "not_configured"},
    }
    json_path.write_text(json.dumps(report_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    archive_status = archive.get("status", "not_configured") if archive else "not_configured"
    md_lines = [
        f"# Reporte Diario de Ingestión Bronze ({dt})",
        "",
        f"**Estado General:** {'CON OBSERVACIONES' if violations else 'LIMPIO'}",
        f"**Archivo Google Drive:** `{archive_status}`",
        "",
        "## Violaciones Detectadas",
    ]
    if violations:
        for v in violations:
            md_lines.append(f"- `{v}`")
    else:
        md_lines.append("- Ninguna.")

    md_lines.extend(
        [
            "",
            "## Resumen por Retailer",
            "",
            "| Retailer | Productos Distintos | Filas Totales | Esperado | Recolectado | Precios Nulos (%) |",
            "| :--- | :--- | :--- | :--- | :--- | :--- |",
        ]
    )
    for r in RETAILERS:
        if r in summary:
            s = summary[r]
            p_null = f"{s['price_null_rate'] * 100:.2f}%"
            md_lines.append(
                f"| {r} | {s['distinct_products']:,} | {s['total_rows']:,} | {s['expected']:,} | {s['collected']:,} | {p_null} |"
            )

    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return json_path, md_path


def notify(message: str) -> None:
    """Sends desktop notification via notify-send if available."""
    if shutil.which("notify-send"):
        try:
            subprocess.run(["notify-send", "retail-intel-pe daily run", message], check=False)
        except Exception:
            pass


def main(
    argv: list[str] | None = None,
    *,
    runner: Callable[..., Any] = subprocess.run,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    parser = argparse.ArgumentParser(description="Daily Bronze ingestion orchestrator")
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="Path to repository root")
    parser.add_argument("--dry-run", action="store_true", help="Print planned steps without running")
    parser.add_argument("--user-agent", default=os.environ.get("INGESTOR_USER_AGENT"), help="Custom User-Agent header")
    args = parser.parse_args(argv)

    repo: Path = args.repo.resolve()
    data_dir = repo / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    # 1. Non-blocking lock
    lock_path = data_dir / ".daily_run.lock"
    lock_file = lock_path.open("w")
    try:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (BlockingIOError, OSError):
        print("another daily run is in progress")
        return 2

    # 2. Disk space check
    free_gib = shutil.disk_usage(data_dir if data_dir.exists() else repo).free / (1024**3)
    if free_gib < MIN_FREE_GIB:
        msg = f"Insufficient disk space: {free_gib:.1f} GiB free, need {MIN_FREE_GIB} GiB"
        notify(msg)
        print(msg, file=sys.stderr)
        return 3

    # 3. Binary check
    binary = repo / "rust-ingestor" / "target" / "release" / "ingestor"
    if not args.dry_run and not binary.exists():
        msg = f"Ingestor binary not found at {binary}"
        notify(msg)
        print(msg, file=sys.stderr)
        return 4

    today = lima_today()
    steps = build_steps(repo, today, binary=binary, user_agent=args.user_agent)

    if args.dry_run:
        print(f"Planned steps for {today}:")
        for s in steps:
            print(f"- [{s.retailer}] ({s.kind}) {' '.join(s.argv)}")
        return 0

    log_dir = data_dir / "logs" / f"dt={today}"
    step_results = run_steps(steps, repo=repo, log_dir=log_dir, runner=runner, sleep=sleep)

    # 4. In-process gate evaluation
    if str(repo) not in sys.path:
        sys.path.insert(0, str(repo))
    from scripts.inspect_bronze import audit_bronze, evaluate_gate

    bronze_dir = data_dir / "bronze"
    catalog_dir = data_dir / "catalog"
    report_dir = data_dir / "reports"

    raw_audit = audit_bronze(bronze_dir, dt=str(today))
    raw_gate = evaluate_gate(raw_audit, allow_truncated=True)
    gate_violations = [v for v in raw_gate if v != "G5_RUN_STATUS"]

    summary = summarize_day(
        bronze_dir,
        catalog_dir,
        today,
        tottus_plan=repo / "config" / "catalog" / "tottus.json",
    )

    # Archive handling
    archive_remote = os.environ.get(ARCHIVE_REMOTE_ENV)
    rclone_bin = shutil.which("rclone")
    archive_info: dict[str, Any]

    if not archive_remote or not rclone_bin:
        archive_info = {"status": "not_configured"}
    else:
        pending = pending_archive_days(repo, today)
        archived_days: list[str] = []
        failed_days: list[str] = []
        for d in pending:
            ok = archive_day(repo, d, archive_remote, runner=runner)
            if ok:
                archived_days.append(d.isoformat())
            else:
                failed_days.append(d.isoformat())

        archive_status = "failed" if failed_days else "ok"
        archive_info = {
            "status": archive_status,
            "days": archived_days,
            "failed": failed_days,
        }

    # Find previous report
    prev_dates: list[date] = []
    if report_dir.exists():
        for p in report_dir.glob("daily-*.json"):
            stem = p.stem[len("daily-") :]
            try:
                d = date.fromisoformat(stem)
                if d < today:
                    prev_dates.append(d)
            except ValueError:
                pass
    previous: dict[str, Any] | None = None
    if prev_dates:
        latest_prev = max(prev_dates)
        try:
            prev_json = json.loads(
                (report_dir / f"daily-{latest_prev}.json").read_text(encoding="utf-8")
            )
            previous = prev_json.get("summary")
        except Exception:
            previous = None

    missing_days = find_missing_days(report_dir, today)
    violations = evaluate_daily(
        summary,
        previous,
        step_results,
        missing_days,
        gate_violations,
        archive=archive_info,
    )
    write_report(
        report_dir, today, summary, violations, step_results, archive=archive_info
    )

    if archive_remote and rclone_bin:
        rep_copy = runner(
            ["rclone", "copy", str(report_dir), f"{archive_remote}/reports", "--checksum"]
        )
        if rep_copy.returncode != 0:
            msg = f"Failed to sync reports to {archive_remote}/reports"
            notify(msg)
            print(msg, file=sys.stderr)
            return 1
        pruned = prune_local(repo, today, archive_remote, runner=runner)
        if pruned:
            pruned_str = ", ".join(d.isoformat() for d in pruned)
            print(f"Pruned local days: {pruned_str}")

    # 5. Clean old seen_hashes older than 7 days
    cutoff = today - timedelta(days=7)
    seen_hashes_dir = bronze_dir / "blobs" / "seen_hashes"
    if seen_hashes_dir.exists():
        for p in seen_hashes_dir.glob("dt=*.json"):
            try:
                dt_part = p.stem.split("=")[1]
                if date.fromisoformat(dt_part) < cutoff:
                    p.unlink()
            except Exception:
                pass

    # 6. Exit code
    if violations:
        notify(f"Daily run finished with {len(violations)} violations: {', '.join(violations)}")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
