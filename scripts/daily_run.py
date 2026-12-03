#!/usr/bin/env python3
"""Daily orchestrator for retail-intel-pe E1.7 full catalog coverage."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone, UTC
import fcntl
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any
from collections.abc import Callable

import duckdb

RETAILERS: tuple[str, ...] = ("plazavea", "metro", "wong", "tottus")
VTEX_RETAILERS: tuple[str, ...] = ("plazavea", "metro", "wong")
COVERAGE_MIN: float = 0.98
DROP_MAX: float = 0.15
PRICE_NULL_MAX: float = 0.05
MIN_FREE_GIB: int = 5
RETRY_DELAY_SECS: int = 600
VTEX_SUBSLICE_RETRY_DELAY_SECS: int = 120
MAX_VTEX_COLLECT_ATTEMPTS: int = 4
BLOCKED_EXIT: int = 3
LIMA: timezone = timezone(timedelta(hours=-5))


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
    blocked: bool = False
    duration_secs: float = 0.0


def lima_today(now: datetime | None = None) -> date:
    """Returns today's date in America/Lima (UTC-5 fixed)."""
    if now is None:
        now = datetime.now(UTC)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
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


def plan_is_fresh(plan_path: Path, dt: date) -> bool:
    """Returns True if plan exists, is readable, source starts with 'vtex-price-slices', and generated_at matches dt in Lima."""
    try:
        if not plan_path.exists():
            return False
        data = json.loads(plan_path.read_text(encoding="utf-8"))
        source = str(data.get("source", ""))
        if not source.startswith("vtex-price-slices"):
            return False
        gen_at_str = data.get("generated_at")
        if not gen_at_str:
            return False
        gen_dt = datetime.fromisoformat(gen_at_str)
        return lima_today(gen_dt) == dt
    except Exception:
        return False


_SLICE_QUERY_RE = re.compile(r"^(C:/\d+(?:/\d+)*/)\s+P:\[(\d+\.\d+)\s+TO\s+(\d+\.\d+)\]$")
_BARE_CAT_QUERY_RE = re.compile(r"^(C:/\d+(?:/\d+)*/)$")
_SUBTRAMO_SUFFIX_RE = re.compile(r"(?:\s*\(subtramo \d+\))+$")


def should_retry_subslice(error_msg: str, slice_def: dict[str, float]) -> list[dict[str, float]]:
    """Splits a VTEX price slice when HTTP 500 cancellation persists."""
    msg = error_msg.lower()
    if "500" not in msg and "the operation was canceled" not in msg:
        return []
    lo = float(slice_def["from"])
    hi = float(slice_def["to"])
    if hi - lo <= 0.02:
        return []
    if hi > 10_000.0:
        ga = max(lo, 1.0)
        gb = min(hi, 10_000.0)
        if ga < gb:
            mid = round(math.sqrt(ga * gb), 2)
            if not (lo < mid < hi):
                mid = round((lo + hi) / 2.0, 3)
        else:
            mid = round((lo + hi) / 2.0, 3)
    else:
        mid = round((lo + hi) / 2.0, 3)
    return [
        {"from": lo, "to": mid},
        {"from": mid, "to": hi},
    ]


def _collect_target_path(argv: list[str], repo: Path) -> Path | None:
    try:
        cat_idx = argv.index("--categories-file")
        return repo / argv[cat_idx + 1]
    except (ValueError, IndexError):
        return None


def _split_failed_vtex_slices(plan_path: Path, log_path: Path, *, since_byte: int = 0) -> int:
    """Replaces VTEX queries that failed with HTTP 500 by finer price sub-ranges."""
    if not plan_path.exists() or not log_path.exists():
        return 0
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0

    with log_path.open("rb") as f:
        if since_byte > 0:
            f.seek(since_byte)
        log_text = f.read().decode("utf-8", errors="replace")

    failed_errors: dict[str, str] = {}
    for line in log_text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        fields = rec.get("fields") or {}
        cat = fields.get("category")
        err = fields.get("error") or ""
        if isinstance(cat, str) and isinstance(err, str) and ("500" in err or "canceled" in err.lower()):
            failed_errors[cat] = err

    if not failed_errors:
        return 0

    new_queries: list[dict[str, Any]] = []
    split_count = 0
    for q_obj in plan.get("queries", []):
        q_str = q_obj.get("query", "")
        err = failed_errors.get(q_str)
        m_slice = _SLICE_QUERY_RE.match(q_str) if err else None
        m_bare = _BARE_CAT_QUERY_RE.match(q_str) if (err and not m_slice) else None
        if err and (m_slice or m_bare):
            if m_slice:
                cat_prefix, lo_s, hi_s = m_slice.group(1), m_slice.group(2), m_slice.group(3)
            else:
                assert m_bare is not None
                cat_prefix, lo_s, hi_s = m_bare.group(1), "0.01", "999999.99"
            sub_slices = should_retry_subslice(err, {"from": float(lo_s), "to": float(hi_s)})
            if len(sub_slices) == 2:
                mid_cents = math.floor(sub_slices[0]["to"] * 100.0)
                lo_cents = round(float(lo_s) * 100.0)
                hi_cents = round(float(hi_s) * 100.0)
                if lo_cents <= mid_cents < hi_cents:
                    left_hi = mid_cents / 100.0
                    right_lo = (mid_cents + 1) / 100.0
                    raw_label = str(q_obj.get("label", cat_prefix))
                    clean_label = _SUBTRAMO_SUFFIX_RE.sub("", raw_label).strip()
                    dept_prefix = clean_label.split(" · S/ ", 1)[0]
                    has_price_label = " · S/ " in clean_label
                    new_queries.append({
                        "query": f"{cat_prefix} P:[{float(lo_s):.2f} TO {left_hi:.2f}]",
                        "label": (
                            f"{dept_prefix} · S/ {float(lo_s):.2f} a {left_hi:.2f} (subtramo 1)"
                            if has_price_label
                            else f"{clean_label} (subtramo 1)"
                        ),
                    })
                    new_queries.append({
                        "query": f"{cat_prefix} P:[{right_lo:.2f} TO {float(hi_s):.2f}]",
                        "label": (
                            f"{dept_prefix} · S/ {right_lo:.2f} a {float(hi_s):.2f} (subtramo 2)"
                            if has_price_label
                            else f"{clean_label} (subtramo 2)"
                        ),
                    })
                    split_count += 1
                    continue
        new_queries.append(q_obj)

    if split_count > 0:
        plan["queries"] = new_queries
        tmp_path = plan_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp_path, plan_path)
    return split_count


def _discover_target_path(argv: list[str], repo: Path) -> Path | None:
    try:
        disc_idx = argv.index("--discover-categories")
        return repo / argv[disc_idx + 1]
    except (ValueError, IndexError):
        return None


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

        if step.kind == "discover":
            target_path = _discover_target_path(step.argv, repo)
            if target_path is not None:
                try:
                    dt_str = target_path.parent.name.split("=")[1]
                    step_dt = date.fromisoformat(dt_str)
                except (ValueError, IndexError):
                    step_dt = None
                if step_dt is not None and plan_is_fresh(target_path, step_dt):
                    with log_path.open("a", encoding="utf-8") as log_file:
                        log_file.write(f"Plan is fresh ({target_path}); skipping discover\n")
                        log_file.flush()
                    results[key] = StepResult(returncode=0, attempts=0, log_path=log_path)
                    continue

        with log_path.open("a", encoding="utf-8") as log_file:
            log_file.flush()
            attempt_log_offset = log_file.tell()
            t0 = time.monotonic()
            res = runner(step.argv, cwd=repo, stdout=log_file, stderr=subprocess.STDOUT)
            dur = time.monotonic() - t0
            attempts = 1

            if res.returncode != 0:
                if step.kind == "discover":
                    if res.returncode == BLOCKED_EXIT:
                        failed_discover.add(step.retailer)
                        results[key] = StepResult(
                            returncode=res.returncode,
                            attempts=attempts,
                            log_path=log_path,
                            fallback_plan=False,
                            blocked=True,
                            duration_secs=dur,
                        )
                    else:
                        # Parse target plan path from discover arguments
                        target_path = _discover_target_path(step.argv, repo)
                        try:
                            if target_path is not None:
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
                            else:
                                prev_plan = Path("missing")
                        except (ValueError, IndexError):
                            prev_plan = Path("missing")

                        if target_path is not None and prev_plan.exists():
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
                                duration_secs=dur,
                            )
                        else:
                            failed_discover.add(step.retailer)
                            results[key] = StepResult(
                                returncode=res.returncode,
                                attempts=attempts,
                                log_path=log_path,
                                fallback_plan=False,
                                duration_secs=dur,
                            )
                elif step.kind == "collect":
                    if res.returncode == BLOCKED_EXIT:
                        results[key] = StepResult(
                            returncode=res.returncode,
                            attempts=attempts,
                            log_path=log_path,
                            blocked=True,
                            duration_secs=dur,
                        )
                    else:
                        cat_plan = (
                            _collect_target_path(step.argv, repo)
                            if step.retailer in VTEX_RETAILERS
                            else None
                        )
                        curr_res = res
                        curr_offset = attempt_log_offset
                        while curr_res.returncode != 0 and curr_res.returncode != BLOCKED_EXIT:
                            split_n = 0
                            if cat_plan is not None:
                                split_n = _split_failed_vtex_slices(
                                    cat_plan, log_path, since_byte=curr_offset
                                )
                                if split_n > 0:
                                    log_file.write(
                                        f"Split {split_n} failed VTEX 500 price slice(s) in {cat_plan} before retry\n"
                                    )
                                    log_file.flush()

                            if attempts == 1:
                                sleep(RETRY_DELAY_SECS)
                            elif (
                                step.retailer in VTEX_RETAILERS
                                and split_n > 0
                                and attempts < MAX_VTEX_COLLECT_ATTEMPTS
                            ):
                                sleep(VTEX_SUBSLICE_RETRY_DELAY_SECS)
                            else:
                                break

                            log_file.flush()
                            curr_offset = log_file.tell()
                            t_retry = time.monotonic()
                            curr_res = runner(
                                step.argv, cwd=repo, stdout=log_file, stderr=subprocess.STDOUT
                            )
                            dur += time.monotonic() - t_retry
                            attempts += 1

                        results[key] = StepResult(
                            returncode=curr_res.returncode,
                            attempts=attempts,
                            log_path=log_path,
                            blocked=(curr_res.returncode == BLOCKED_EXIT),
                            duration_secs=dur,
                        )
                else:
                    results[key] = StepResult(
                        returncode=res.returncode,
                        attempts=attempts,
                        log_path=log_path,
                        blocked=(res.returncode == BLOCKED_EXIT),
                        duration_secs=dur,
                    )
            else:
                results[key] = StepResult(
                    returncode=0, attempts=attempts, log_path=log_path, duration_secs=dur
                )

    return results


def _query_matches_check(retailer: str, query: str, check_prefix: str) -> bool:
    if not check_prefix:
        return False
    if retailer == "tottus":
        return (
            query == check_prefix
            or query.startswith(f"{check_prefix}?")
            or query.startswith(f"{check_prefix}&")
        )
    return query.startswith(check_prefix)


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
        oos_count = 0
        instock_count = 0
        null_prices = 0

        if parquet_files:
            file_args = [str(p) for p in parquet_files]
            with duckdb.connect(database=":memory:") as con:
                overall = con.execute(
                    """
                    SELECT
                        COUNT(DISTINCT product_id) as dist_p,
                        COUNT(*) as cnt,
                        COUNT(CASE WHEN availability_status = 'out_of_stock' THEN 1 END) as oos_cnt,
                        COUNT(CASE WHEN availability_status IS DISTINCT FROM 'out_of_stock' THEN 1 END) as instock_cnt,
                        COUNT(CASE WHEN availability_status IS DISTINCT FROM 'out_of_stock' AND selling_price IS NULL THEN 1 END) as null_p
                    FROM read_parquet(?, hive_partitioning=false, union_by_name=true)
                    """,
                    [file_args],
                ).fetchone()
                if overall:
                    distinct_products = int(overall[0])
                    total_rows = int(overall[1])
                    oos_count = int(overall[2])
                    instock_count = int(overall[3])
                    null_prices = int(overall[4])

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
                    if r == "tottus":
                        res = con.execute(
                            """
                            SELECT COUNT(DISTINCT product_id)
                            FROM read_parquet(?, hive_partitioning=false, union_by_name=true)
                            WHERE (
                                query_term = ?
                                OR starts_with(query_term, ? || '?')
                                OR starts_with(query_term, ? || '&')
                            )
                            """,
                            [[str(p) for p in parquet_files], q_prefix, q_prefix, q_prefix],
                        ).fetchone()
                    else:
                        res = con.execute(
                            """
                            SELECT COUNT(DISTINCT product_id)
                            FROM read_parquet(?, hive_partitioning=false, union_by_name=true)
                            WHERE starts_with(query_term, ?)
                            """,
                            [[str(p) for p in parquet_files], q_prefix],
                        ).fetchone()
                    if res and res[0] is not None:
                        dept_distinct = int(res[0])

            if r == "tottus" and q_prefix:
                matching_tots = [
                    tot
                    for q_name, tot in max_total_available.items()
                    if _query_matches_check(r, q_name, q_prefix) and tot is not None
                ]
                dept_total = max(matching_tots) if matching_tots else chk.get("total")
            else:
                dept_total = chk.get("total")

            dept_checks.append(
                {
                    "query": q_prefix,
                    "label": chk.get("label", ""),
                    "total": dept_total,
                    "plan_total": chk.get("total"),
                    "total_all": chk.get("total_all"),
                    "distinct_products": dept_distinct,
                }
            )

        declared_oos_sum = 0
        has_declared_oos = False
        for chk in dept_checks:
            t_all = chk.get("total_all")
            t_priced = chk.get("total")
            if t_all is not None and t_priced is not None:
                declared_oos_sum += max(0, t_all - t_priced)
                has_declared_oos = True
        declared_out_of_stock = declared_oos_sum if has_declared_oos else None

        queries_summary: dict[str, Any] = {}
        expected = 0
        collected = 0

        all_queries = set(latest_stop_reason.keys()) | set(max_total_available.keys())
        # Excluir subtramos padre VTEX reemplazados tras split en subtramos hijo más finos
        parsed_slices: list[tuple[str, str, float, float]] = []
        for q_name in all_queries:
            m_slice = _SLICE_QUERY_RE.match(q_name)
            if m_slice:
                parsed_slices.append(
                    (q_name, m_slice.group(1), float(m_slice.group(2)), float(m_slice.group(3)))
                )
            else:
                m_bare = _BARE_CAT_QUERY_RE.match(q_name)
                if m_bare:
                    parsed_slices.append((q_name, m_bare.group(1), 0.01, 999999.99))
        superseded_parents = {
            q_parent
            for q_parent, cat_p, lo_p, hi_p in parsed_slices
            if any(
                q_child != q_parent
                and cat_c == cat_p
                and lo_p - 1e-9 <= lo_c
                and hi_c <= hi_p + 1e-9
                and (hi_c - lo_c) < (hi_p - lo_p) - 1e-9
                for q_child, cat_c, lo_c, hi_c in parsed_slices
            )
        }
        all_queries -= superseded_parents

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

        price_null_rate = (null_prices / instock_count) if instock_count > 0 else 0.0
        out_of_stock_rate = (oos_count / total_rows) if total_rows > 0 else 0.0

        summary[r] = {
            "queries": queries_summary,
            "expected": expected,
            "collected": collected,
            "distinct_products": distinct_products,
            "total_rows": total_rows,
            "price_null_rate": price_null_rate,
            "out_of_stock_rate": out_of_stock_rate,
            "department_checks": dept_checks,
            "declared_out_of_stock": declared_out_of_stock,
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


def finalize_day(repo: Path, today: date) -> dict[str, Any]:
    """Builds day tables, packages any closed periods, and prunes expired raw data."""
    repo = Path(repo)
    if str(repo) not in sys.path:
        sys.path.insert(0, str(repo))
    from scripts.tables import (
        build_day_tables,
        pending_packages,
        package_period,
        prune_raw,
    )

    tables_secs = 0.0
    try:
        t0_tab = time.monotonic()
        res = build_day_tables(repo, today)
        tables_secs = time.monotonic() - t0_tab
        precios_rows = res["precios_rows"]
        productos_rows = res["productos_rows"]
    except Exception as e:
        return {
            "status": "failed",
            "precios_rows": 0,
            "productos_rows": 0,
            "packages": [],
            "pruned": [],
            "package_error": None,
            "prune_error": None,
            "tables_secs": tables_secs,
            "prune_secs": 0.0,
            "error": str(e),
        }

    packages: list[str] = []
    package_error: str | None = None
    try:
        for period in pending_packages(repo, today):
            pkg_path = package_period(repo, period)
            packages.append(str(pkg_path))
    except Exception as e:
        package_error = str(e)

    pruned_dates: list[str] = []
    prune_error: str | None = None
    prune_secs = 0.0
    try:
        t0_prune = time.monotonic()
        pruned = prune_raw(repo, today)
        prune_secs = time.monotonic() - t0_prune
        pruned_dates = [d.isoformat() for d in pruned]
    except Exception as e:
        prune_error = str(e)

    return {
        "status": "ok",
        "precios_rows": precios_rows,
        "productos_rows": productos_rows,
        "packages": packages,
        "pruned": pruned_dates,
        "package_error": package_error,
        "prune_error": prune_error,
        "tables_secs": tables_secs,
        "prune_secs": prune_secs,
        "error": None,
    }


def run_identity_step(repo: Path, today: date) -> dict[str, Any]:
    """Actualiza fichas Silver, identidades en PostgreSQL y vistas Gold fail-safely (§ 7.9).

    Si PGDATABASE no está definido en el entorno, actualiza fichas Silver y omite PostgreSQL sin fallar.
    Nunca lanza excepción hacia el llamador: si algo falla devuelve status='failed' para marcar D13_IDENTIDAD_FAILED.
    """
    t0 = time.monotonic()
    repo = Path(repo)
    if str(repo) not in sys.path:
        sys.path.insert(0, str(repo))

    if not os.environ.get("PGDATABASE"):
        # Contrato: actualizar fichas Silver e historial local cuando existan productos, omitiendo solo PostgreSQL
        fichas_updated = False
        try:
            from scripts.matching.fichas import build_fichas
            from scripts.historial import open_history

            prod_dir = repo / "data" / "tablas" / "productos"
            if prod_dir.exists() and any(prod_dir.glob("*.parquet")):
                build_fichas(repo, dt=today.isoformat())
                fichas_updated = True
            open_history(repo)
        except Exception as exc:
            return {
                "status": "failed",
                "duration_secs": round(time.monotonic() - t0, 3),
                "error": str(exc),
            }
        return {
            "status": "skipped",
            "reason": "PGDATABASE not configured",
            "fichas_updated": fichas_updated,
            "duration_secs": round(time.monotonic() - t0, 3),
            "error": None,
        }

    try:
        from scripts.matching.fichas import build_fichas
        from scripts.matching.identidad import run_identity_sync
        from scripts.matching.equivalentes import load_comparison_rules, sync_comparison_groups
        from scripts.historial import open_history

        fichas_stats = build_fichas(repo, dt=today.isoformat())
        id_stats = run_identity_sync(repo, dry_run=False, export_parquet=True)

        # Omitir reescritura completa de equivalentes si no hubo cambios de SKUs y Parquet ya está en la versión vigente
        cg_rules = load_comparison_rules()
        id_dir = repo / "data" / "tablas" / "identidad"
        cg_pq = id_dir / "dim_comparison_group.parquet"
        bcg_pq = id_dir / "bridge_trade_item_comparison_group.parquet"
        skip_cg = False
        if id_stats.get("skus_processed", 0) == 0 and cg_pq.exists() and bcg_pq.exists():
            try:
                import polars as pl
                existing_ver = pl.read_parquet(cg_pq, columns=["rule_version"]).get_column("rule_version").to_list()
                if existing_ver and existing_ver[0] == cg_rules.version:
                    skip_cg = True
                    cg_stats = {
                        "groups_active": len(existing_ver),
                        "trade_items_assigned": pl.scan_parquet(bcg_pq).select(pl.len()).collect().item(),
                    }
            except Exception:
                skip_cg = False

        if not skip_cg:
            cg_stats = sync_comparison_groups(repo, dry_run=False)
        open_history(repo)

        from scripts.matching.probabilistico import enqueue_probabilistic_candidates

        daily_cand_limit = 500
        daily_cand_max_pending = 500
        cand_fields: dict[str, Any] = {}
        try:
            cand_stats = enqueue_probabilistic_candidates(
                repo,
                retailer=None,
                limit=daily_cand_limit,
                max_pending=daily_cand_max_pending,
                dry_run=False,
            )
            cand_fields = {
                "candidatos_status": "ok",
                "candidatos_encolados": int(cand_stats.get("candidates_generated", 0)),
                "candidatos_pendientes": int(cand_stats.get("pending_after", 0)),
                "candidatos_tope": daily_cand_max_pending,
                "candidatos_omitido_por_tope": bool(cand_stats.get("skipped_at_cap", False)),
                "candidatos_error": None,
            }
        except Exception as cand_exc:
            cand_fields = {
                "candidatos_status": "failed",
                "candidatos_encolados": 0,
                "candidatos_pendientes": 0,
                "candidatos_tope": daily_cand_max_pending,
                "candidatos_omitido_por_tope": False,
                "candidatos_error": str(cand_exc),
            }

        dur = round(time.monotonic() - t0, 3)
        return {
            "status": "ok",
            "duration_secs": dur,
            "rule_version": id_stats.get("rule_version"),
            "fichas_nuevos": fichas_stats.get("nuevos", 0),
            "fichas_reprocesados": fichas_stats.get("reprocesados", 0),
            "skus_total": id_stats.get("skus_total", 0),
            "skus_skipped": id_stats.get("skus_skipped", 0),
            "skus_processed": id_stats.get("skus_processed", 0),
            "decisions": id_stats.get("decisions", {}),
            "queued_review": id_stats.get("queued_review", 0),
            "equivalentes_grupos": cg_stats.get("groups_active", 0),
            "equivalentes_asignados": cg_stats.get("trade_items_assigned", 0),
            **cand_fields,
            "error": None,
        }
    except Exception as exc:
        return {
            "status": "failed",
            "duration_secs": round(time.monotonic() - t0, 3),
            "error": str(exc),
        }


def evaluate_daily(
    summary: dict[str, Any],
    previous: dict[str, Any] | None,
    step_results: dict[tuple[str, str], StepResult],
    missing_days: list[str],
    gate_violations: list[str],
    tables: dict[str, Any] | None = None,
    identidad: dict[str, Any] | None = None,
) -> list[str]:
    """Evaluates business and operational rules D0-D6, D7, D9."""
    violations: list[str] = []

    if missing_days:
        violations.append("D0_MISSING_DAYS")

    for r in RETAILERS:
        if r not in summary and not any(k[0] == r for k in step_results):
            continue

        if any(
            res.blocked
            for (step_r, _), res in step_results.items()
            if step_r == r
        ):
            violations.append(f"D12_BLOCKED:{r}")

        discover_res = step_results.get((r, "discover"))
        if discover_res is not None and discover_res.fallback_plan:
            violations.append(f"D7_PLAN_FALLBACK:{r}")

        collect_res = step_results.get((r, "collect"))
        if collect_res is not None and collect_res.returncode != 0:
            violations.append(f"D1_RETAILER_FAILED:{r}")

        r_sum = summary.get(r, {})
        queries = r_sum.get("queries", {})
        if any(
            q_info.get("stop_reason") in ("max_pages", "query_cap", "error", "blocked")
            for q_info in queries.values()
        ):
            violations.append(f"D2_INCOMPLETE:{r}")

        all_dept_checks = r_sum.get("department_checks", [])
        dept_checks_with_total = [
            chk
            for chk in all_dept_checks
            if chk.get("total") is not None and chk.get("total", 0) > 0
        ]
        is_low = False
        if dept_checks_with_total:
            for chk in dept_checks_with_total:
                chk_tot = chk["total"]
                chk_dp = chk.get("distinct_products", 0)
                if (chk_dp / chk_tot) < COVERAGE_MIN:
                    is_low = True
                    break
        else:
            expected = r_sum.get("expected", 0)
            collected = r_sum.get("collected", 0)
            if expected > 0 and (collected / expected) < COVERAGE_MIN:
                is_low = True

        if not is_low:
            for chk in all_dept_checks:
                if (chk.get("total") or 0) == 0 and (chk.get("plan_total") or 0) > 0:
                    is_low = True
                    break

        if not is_low:
            for q_info in queries.values():
                if (q_info.get("total_available") or 0) > 0 and q_info.get("collected", 0) == 0:
                    is_low = True
                    break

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

    if tables:
        if tables.get("status") == "failed":
            violations.append("D9_TABLES_FAILED")
        if tables.get("package_error") is not None:
            violations.append("D10_PACKAGE_FAILED")
        if tables.get("prune_error") is not None:
            violations.append("D11_PRUNE_FAILED")

    if identidad and identidad.get("status") == "failed":
        violations.append("D13_IDENTIDAD_FAILED")

    return violations


def write_report(
    report_dir: Path,
    dt: date,
    summary: dict[str, Any],
    violations: list[str],
    step_results: dict[tuple[str, str], StepResult],
    tables: dict[str, Any] | None = None,
    phase_timings: dict[str, float] | None = None,
    disk_free_gib: float | None = None,
    kpi_rows: list[dict[str, Any]] | None = None,
    sla_7d: float | None = None,
    kpi_error: str | None = None,
    identidad: dict[str, Any] | None = None,
) -> tuple[Path, Path]:
    """Writes JSON and Markdown daily run reports."""
    report_dir.mkdir(parents=True, exist_ok=True)
    json_path = report_dir / f"daily-{dt}.json"
    md_path = report_dir / f"daily-{dt}.md"

    serialized_steps = {
        f"{k[0]}:{k[1]}": asdict(v) | {"log_path": str(v.log_path)}
        for k, v in step_results.items()
    }

    report_data: dict[str, Any] = {
        "date": dt.isoformat(),
        "violations": violations,
        "summary": summary,
        "step_results": serialized_steps,
        "tables": tables or {"status": "not_run"},
    }
    if phase_timings is not None:
        report_data["phase_timings"] = phase_timings
    if disk_free_gib is not None:
        report_data["disk_free_gib"] = disk_free_gib
    if identidad is not None:
        report_data["identidad"] = identidad

    json_path.write_text(json.dumps(report_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    tables_status = tables.get("status", "not_run") if tables else "not_run"
    p_rows = tables.get("precios_rows", 0) if tables else 0
    prod_rows = tables.get("productos_rows", 0) if tables else 0
    md_lines = [
        f"# Reporte Diario de Ingestión Bronze ({dt})",
        "",
        f"**Estado General:** {'CON OBSERVACIONES' if violations else 'LIMPIO'}",
        f"**Tablas:** `{tables_status}` · precios {p_rows:,} filas · productos {prod_rows:,} filas",
    ]
    maint_errors: list[str] = []
    if tables:
        if tables.get("package_error"):
            maint_errors.append(f"paquete falló ({tables['package_error']})")
        if tables.get("prune_error"):
            maint_errors.append(f"limpieza falló ({tables['prune_error']})")
    if maint_errors:
        md_lines.append(f"**Mantenimiento:** {'; '.join(maint_errors)}")

    md_lines.extend(
        [
            "",
            "## Violaciones Detectadas",
        ]
    )
    if violations:
        for v in violations:
            md_lines.append(f"- `{v}`")
            if v.startswith("D3_LOW_COVERAGE:"):
                r_name = v.split(":", 1)[1]
                r_sum = summary.get(r_name, {})
                for chk in r_sum.get("department_checks", []):
                    tot = chk.get("total") or 0
                    plan_tot = chk.get("plan_total") or 0
                    dp = chk.get("distinct_products", 0)
                    lbl = chk.get("label") or chk.get("query", "")
                    if tot == 0 and plan_tot > 0:
                        md_lines.append(
                            f"  - {lbl}: total=0 (plan_total={plan_tot}, posible desaparición)"
                        )
                    elif tot > 0 and (dp / tot) < COVERAGE_MIN:
                        md_lines.append(
                            f"  - {lbl}: {dp}/{tot} ({(dp / tot):.1%})"
                        )
                for q_name, q_info in r_sum.get("queries", {}).items():
                    t_avail = q_info.get("total_available") or 0
                    if t_avail > 0 and q_info.get("collected", 0) == 0:
                        md_lines.append(
                            f"  - Query `{q_name}`: collected=0 con total_available={t_avail}"
                        )
    else:
        md_lines.append("- Ninguna.")

    md_lines.extend(
        [
            "",
            "## Resumen por Retailer",
            "",
            "| Retailer | Productos Distintos | Filas Totales | Esperado | Recolectado | Precios Nulos (%) | Agotados (%) | Agotados declarados |",
            "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
        ]
    )
    for r in RETAILERS:
        if r in summary:
            s = summary[r]
            p_null = f"{s['price_null_rate'] * 100:.2f}%"
            oos = f"{s.get('out_of_stock_rate', 0.0) * 100:.2f}%"
            decl_oos = s.get("declared_out_of_stock")
            decl_oos_str = f"{decl_oos:,}" if decl_oos is not None else "—"
            md_lines.append(
                f"| {r} | {s['distinct_products']:,} | {s['total_rows']:,} | {s['expected']:,} | {s['collected']:,} | {p_null} | {oos} | {decl_oos_str} |"
            )

    # KPIs Section
    if kpi_rows:
        if str(repo_global := Path.cwd()) not in sys.path:
            sys.path.insert(0, str(repo_global))
        try:
            from scripts.kpis import format_daily_kpis_markdown
            md_lines.append("")
            md_lines.extend(format_daily_kpis_markdown(kpi_rows, sla_7d=sla_7d))
        except Exception:
            pass
    elif kpi_error:
        md_lines.extend([
            "",
            "## KPIs de Ingeniería y Calidad",
            "",
            f"> [!WARNING] No fue posible registrar los KPIs diarios ({kpi_error}).",
        ])

    if identidad is not None:
        md_lines.extend(["", "## Identidad Canónica y Fichas (E1.8)", ""])
        id_st = identidad.get("status")
        if id_st == "ok":
            decs = identidad.get("decisions") or {}
            md_lines.append(
                f"- **Estado:** `ok` · Reglas `{identidad.get('rule_version')}` · Tiempo `{identidad.get('duration_secs', 0.0):.2f} s`"
            )
            md_lines.append(
                f"- **SKUs:** totales `{identidad.get('skus_total', 0):,}` · procesados `{identidad.get('skus_processed', 0):,}` · omitidos `{identidad.get('skus_skipped', 0):,}`"
            )
            md_lines.append(
                f"- **Decisiones del día:** N1={decs.get('N1', 0)} · N1b={decs.get('N1b', 0)} · N2={decs.get('N2', 0)} · provisional={decs.get('provisional', 0)} · cola revisión nueva={identidad.get('queued_review', 0)}"
            )
            if "equivalentes_grupos" in identidad:
                md_lines.append(
                    f"- **Grupos de comparación (`equivalentes`):** grupos `{identidad.get('equivalentes_grupos', 0):,}` · productos asignados `{identidad.get('equivalentes_asignados', 0):,}`"
                )
            if identidad.get("candidatos_status") == "ok":
                cap_note = " (en tope, omitido)" if identidad.get("candidatos_omitido_por_tope") else ""
                md_lines.append(
                    f"- **Candidatos probabilísticos (FS v1):** nuevos `{identidad.get('candidatos_encolados', 0)}` · pendientes `{identidad.get('candidatos_pendientes', 0)} / {identidad.get('candidatos_tope', 500)}`{cap_note}"
                )
            elif identidad.get("candidatos_status") == "failed":
                md_lines.append(
                    f"- **Candidatos probabilísticos (FS v1):** `failed` ({identidad.get('candidatos_error')})"
                )
        elif id_st == "skipped":
            md_lines.append(f"- **Estado:** `skipped` ({identidad.get('reason', 'no configurado')})")
        else:
            md_lines.append(f"- **Estado:** `failed` (`D13_IDENTIDAD_FAILED`): {identidad.get('error')}")

    md_lines.extend(["", "## Para subir a Drive", ""])
    packages = tables.get("packages", []) if tables else []
    if packages:
        for pkg_str in packages:
            pkg_p = Path(pkg_str)
            if pkg_p.exists():
                sz_bytes = sum(f.stat().st_size for f in pkg_p.rglob("*") if f.is_file())
            else:
                sz_bytes = 0
            sz_mb = sz_bytes / (1024 * 1024)
            md_lines.append(f"- `{pkg_p.name}` ({sz_mb:.2f} MB)")
    else:
        md_lines.append("Nada pendiente.")

    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return json_path, md_path


def notify(message: str) -> None:
    """Sends notification via remote channels (ntfy/Telegram) and local notify-send fail-safely."""
    try:
        from scripts.notificador import send_notification

        send_notification("retail-intel-pe daily run", message, severity="INFO")
    except Exception:
        if shutil.which("notify-send"):
            try:
                subprocess.run(["notify-send", "retail-intel-pe daily run", message], check=False)
            except Exception:
                pass


_DEFAULT_NOTIFY = notify


def _dispatch_notify(message: str, *, severity: str = "INFO") -> None:
    if notify is not _DEFAULT_NOTIFY:
        notify(message)
        return
    try:
        from scripts.notificador import send_notification

        send_notification("retail-intel-pe daily run", message, severity=severity)
    except Exception:
        notify(message)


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
        _dispatch_notify(msg, severity="CRITICAL")
        print(msg, file=sys.stderr)
        return 3

    # 3. Binary check
    binary = repo / "rust-ingestor" / "target" / "release" / "ingestor"
    if not args.dry_run and not binary.exists():
        msg = f"Ingestor binary not found at {binary}"
        _dispatch_notify(msg, severity="CRITICAL")
        print(msg, file=sys.stderr)
        return 4

    today = lima_today()
    steps = build_steps(repo, today, binary=binary, user_agent=args.user_agent)

    if args.dry_run:
        print(f"Planned steps for {today}:")
        for s in steps:
            print(f"- [{s.retailer}] ({s.kind}) {' '.join(s.argv)}")
        return 0

    run_started_t = time.monotonic()
    log_dir = data_dir / "logs" / f"dt={today}"
    step_results = run_steps(steps, repo=repo, log_dir=log_dir, runner=runner, sleep=sleep)
    collect_secs_total = sum(
        res.duration_secs for (r, kind), res in step_results.items() if kind == "collect"
    )
    discover_secs_total = sum(
        res.duration_secs for (r, kind), res in step_results.items() if kind == "discover"
    )

    blocked_retailers = sorted({k[0] for k, res in step_results.items() if res.blocked})
    for r in blocked_retailers:
        _dispatch_notify(f"{r}: la tienda respondió 403/429; se dejó por hoy", severity="CRITICAL")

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

    # 5. Build tables, packages and prune raw data
    tables = finalize_day(repo, today)
    for pkg in tables.get("packages", []):
        notify(f"Paquete {Path(pkg).name} listo para subir a Drive")

    # 5b. Fail-safe identity sync (fichas Silver + PostgreSQL + Gold DuckDB, § 7.9)
    identidad: dict[str, Any] | None = None
    if tables.get("status") == "ok":
        identidad = run_identity_step(repo, today)
    else:
        identidad = {"status": "skipped", "reason": "tables step failed", "duration_secs": 0.0, "error": None}

    # Post-prune disk free GiB
    post_free_gib = shutil.disk_usage(data_dir if data_dir.exists() else repo).free / (1024**3)
    run_total_secs = time.monotonic() - run_started_t

    phase_timings = {
        "discover_secs": discover_secs_total,
        "collect_secs": collect_secs_total,
        "tables_secs": float(tables.get("tables_secs") or 0.0),
        "identidad_secs": float(identidad.get("duration_secs") or 0.0),
        "prune_secs": float(tables.get("prune_secs") or 0.0),
        "total_secs": run_total_secs,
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
        tables=tables,
        identidad=identidad,
    )

    # Compute & record daily KPIs fail-safely
    kpi_rows: list[dict[str, Any]] | None = None
    kpi_error: str | None = None
    sla_7d: float | None = None
    try:
        from scripts.kpis import compute_sla_days, record_day_kpis
        _, kpi_rows = record_day_kpis(
            repo,
            today,
            summary=summary,
            step_results=step_results,
            violations=violations,
            phase_timings=phase_timings,
            disk_free_gib=post_free_gib,
        )
        sla_7d = compute_sla_days(repo, today, window_days=7)
    except Exception as exc:
        kpi_error = str(exc)

    write_report(
        report_dir,
        today,
        summary,
        violations,
        step_results,
        tables=tables,
        phase_timings=phase_timings,
        disk_free_gib=post_free_gib,
        kpi_rows=kpi_rows,
        sla_7d=sla_7d,
        kpi_error=kpi_error,
        identidad=identidad,
    )

    # 6. Clean old seen_hashes older than 7 days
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

    # 7. Exit code
    if violations:
        from scripts.notificador import classify_violation_severity

        sev = classify_violation_severity(violations)
        _dispatch_notify(f"Daily run finished with {len(violations)} violations: {', '.join(violations)}", severity=sev)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
