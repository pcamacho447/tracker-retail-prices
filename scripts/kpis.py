#!/usr/bin/env python3
"""Daily Engineering and Data Quality KPIs Engine."""

from __future__ import annotations

import argparse
from dataclasses import asdict, is_dataclass
from datetime import date, timedelta
import json
import os
from pathlib import Path
import sys
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

if str(Path.cwd()) not in sys.path:
    sys.path.insert(0, str(Path.cwd()))

from scripts.tables import period_of

RETAILERS: tuple[str, ...] = ("plazavea", "metro", "wong", "tottus")

KPIS_DIARIOS_SCHEMA: pa.Schema = pa.schema([
    ("dt", pa.date32()),
    ("retailer", pa.string()),
    # 1. Ingesta Rust
    ("duration_secs", pa.float64()),
    ("skus_per_sec", pa.float64()),
    ("avg_latency_ms", pa.float64()),
    ("p95_latency_ms", pa.float64()),
    ("peak_ram_mb", pa.float64()),
    ("mb_transferred", pa.float64()),
    ("requests_ok", pa.int64()),
    ("requests_error", pa.int64()),
    ("http_error_rate", pa.float64()),
    ("products_rejected", pa.int64()),
    ("products_without_skus", pa.int64()),
    ("duplicates_detected", pa.int64()),
    # 2. Procesos / Orquestacion
    ("run_clean", pa.bool_()),
    ("violations_count", pa.int32()),
    ("collect_attempts", pa.int32()),
    ("plan_fallback", pa.bool_()),
    ("blocked", pa.bool_()),
    ("phase_discover_secs", pa.float64()),
    ("phase_collect_secs", pa.float64()),
    ("phase_tables_secs", pa.float64()),
    ("phase_prune_secs", pa.float64()),
    ("phase_identidad_secs", pa.float64()),
    ("run_total_secs", pa.float64()),
    # 3. Calidad del Dato
    ("expected_products", pa.int64()),
    ("collected_products", pa.int64()),
    ("coverage_rate", pa.float64()),
    ("coverage_raw_rate", pa.float64()),
    ("coverage_dept_min_rate", pa.float64()),
    ("distinct_products", pa.int64()),
    ("precios_rows", pa.int64()),
    ("price_null_rate", pa.float64()),
    ("out_of_stock_rate", pa.float64()),
    ("gtin_valid_rate", pa.float64()),
    ("brand_completeness", pa.float64()),
    ("unit_completeness", pa.float64()),
    ("card_price_rate", pa.float64()),
    ("sku_churn_new_rate", pa.float64()),
    ("sku_churn_gone_rate", pa.float64()),
    ("price_inversion_rate", pa.float64()),
    ("price_jump_50_rate", pa.float64()),
    # 4. Almacenamiento
    ("bronze_mb", pa.float64()),
    ("precios_mb", pa.float64()),
    ("compression_ratio", pa.float64()),
    ("disk_free_gib", pa.float64()),
])


def kpis_path(repo: Path) -> Path:
    return Path(repo) / "data" / "reports" / "kpis_diarios.parquet"


def _read_rust_metrics(bronze_retailer_dir: Path) -> dict[str, Any]:
    """Aggregates metrics-*.json files for a given retailer directory."""
    res: dict[str, Any] = {
        "duration_secs": 0.0,
        "skus_recovered": 0,
        "avg_latency_ms": 0.0,
        "p95_latency_ms": None,
        "peak_ram_mb": 0.0,
        "mb_transferred": 0.0,
        "requests_ok": 0,
        "requests_error": 0,
        "products_rejected": 0,
        "products_without_skus": 0,
        "duplicates_detected": 0,
    }
    if not bronze_retailer_dir.exists():
        return res

    metric_files = sorted(bronze_retailer_dir.glob("metrics-*.json"))
    if not metric_files:
        return res

    total_requests = 0
    weighted_lat_sum = 0.0
    p95_values: list[float] = []

    for mf in metric_files:
        try:
            m = json.loads(mf.read_text(encoding="utf-8"))
        except Exception:
            continue

        res["duration_secs"] += float(m.get("total_duration_secs") or 0.0)
        res["skus_recovered"] += int(m.get("skus_recovered") or 0)
        res["mb_transferred"] += float(m.get("mb_transferred") or 0.0)
        req_ok = int(m.get("requests_ok") or 0)
        req_err = int(m.get("requests_error") or 0)
        res["requests_ok"] += req_ok
        res["requests_error"] += req_err
        total_reqs = req_ok + req_err
        total_requests += total_reqs
        weighted_lat_sum += float(m.get("avg_latency_ms") or 0.0) * total_reqs

        if "p95_latency_ms" in m and m["p95_latency_ms"] is not None:
            p95_values.append(float(m["p95_latency_ms"]))

        res["peak_ram_mb"] = max(res["peak_ram_mb"], float(m.get("peak_ram_mb") or 0.0))
        res["duplicates_detected"] += int(m.get("duplicates_detected") or 0)

        for cat in m.get("categories_detail", []):
            res["products_rejected"] += int(cat.get("products_rejected") or 0)
            res["products_without_skus"] += int(cat.get("products_without_skus") or 0)

    if total_requests > 0:
        res["avg_latency_ms"] = weighted_lat_sum / total_requests
    if p95_values:
        res["p95_latency_ms"] = max(p95_values)

    return res


def _normalize_step_results(step_results: dict[Any, Any] | None) -> dict[str, dict[str, Any]]:
    """Normalizes tuple-keyed / dataclass step_results into string-keyed dicts."""
    if not step_results:
        return {}
    normalized: dict[str, dict[str, Any]] = {}
    for key, val in step_results.items():
        str_key = f"{key[0]}:{key[1]}" if isinstance(key, tuple) and len(key) == 2 else str(key)
        if isinstance(val, dict):
            normalized[str_key] = val
        elif is_dataclass(val) and not isinstance(val, type):
            normalized[str_key] = asdict(val)
        else:
            normalized[str_key] = dict(vars(val)) if hasattr(val, "__dict__") else {}
    return normalized


def compute_day_kpis(
    repo: Path,
    dt: date,
    *,
    summary: dict[str, Any] | None = None,
    step_results: dict[Any, Any] | None = None,
    violations: list[str] | None = None,
    phase_timings: dict[str, float] | None = None,
    disk_free_gib: float | None = None,
) -> list[dict[str, Any]]:
    """Calculates all 12 KPIs for each retailer on the given date."""
    repo = Path(repo)
    reports_dir = repo / "data" / "reports"
    daily_file = reports_dir / f"daily-{dt}.json"

    daily_data: dict[str, Any] = {}
    if (
        summary is None
        or step_results is None
        or violations is None
        or phase_timings is None
        or disk_free_gib is None
    ) and daily_file.exists():
        try:
            daily_data = json.loads(daily_file.read_text(encoding="utf-8"))
        except Exception:
            daily_data = {}

    eff_summary = summary if summary is not None else daily_data.get("summary", {})
    eff_step_results = _normalize_step_results(
        step_results if step_results is not None else daily_data.get("step_results", {})
    )
    eff_violations = violations if violations is not None else daily_data.get("violations", [])
    if phase_timings is None:
        phase_timings = daily_data.get("phase_timings")
    if disk_free_gib is None:
        disk_free_gib = daily_data.get("disk_free_gib")

    # Determine present retailers
    retailers_to_process = [
        r for r in RETAILERS if r in eff_summary or any(k.startswith(f"{r}:") for k in eff_step_results)
    ]
    if not retailers_to_process:
        retailers_to_process = list(RETAILERS)

    precios_today_path = repo / "data" / "tablas" / "precios" / f"dt={dt}.parquet"
    period = period_of(dt)
    productos_path = repo / "data" / "tablas" / "productos" / f"{period}.parquet"

    # Locate latest previous precios parquet before dt
    prev_dates: list[date] = []
    precios_dir = repo / "data" / "tablas" / "precios"
    if precios_dir.exists():
        for p in precios_dir.glob("dt=*.parquet"):
            try:
                d = date.fromisoformat(p.stem.split("=")[1])
                if d < dt:
                    prev_dates.append(d)
            except Exception:
                pass
    latest_prev_date = max(prev_dates) if prev_dates else None
    precios_prev_path = (
        repo / "data" / "tablas" / "precios" / f"dt={latest_prev_date}.parquet"
        if latest_prev_date
        else None
    )

    # Size of today's precios parquet (shared across retailers on this day)
    precios_mb_val: float = 0.0
    if precios_today_path.exists():
        precios_mb_val = precios_today_path.stat().st_size / (1024.0 * 1024.0)

    # Total Bronze MB for the day
    total_bronze_bytes_day = 0
    bronze_day_dir = repo / "data" / "bronze" / f"dt={dt}"
    if bronze_day_dir.exists():
        for f in bronze_day_dir.rglob("*"):
            if f.is_file():
                total_bronze_bytes_day += f.stat().st_size
    total_bronze_mb_day = total_bronze_bytes_day / (1024.0 * 1024.0)

    rows: list[dict[str, Any]] = []

    for r in retailers_to_process:
        r_sum = eff_summary.get(r, {})
        r_bronze_dir = bronze_day_dir / f"retailer={r}"

        # 1. Rust metrics
        rust_m = _read_rust_metrics(r_bronze_dir)
        duration_secs = rust_m["duration_secs"]
        skus_recovered = rust_m["skus_recovered"]
        skus_per_sec = (skus_recovered / duration_secs) if duration_secs > 0 else 0.0
        req_total = rust_m["requests_ok"] + rust_m["requests_error"]
        http_error_rate = (rust_m["requests_error"] / req_total) if req_total > 0 else 0.0

        # 2. Process / Orchestration
        collect_res = eff_step_results.get(f"{r}:collect", {})
        discover_res = eff_step_results.get(f"{r}:discover", {})
        collect_attempts = int(collect_res.get("attempts", 1))
        plan_fallback = bool(discover_res.get("fallback_plan") or collect_res.get("fallback_plan"))
        blocked = bool(collect_res.get("blocked") or discover_res.get("blocked"))

        # 3. Data Quality in DuckDB
        expected = int(r_sum.get("expected") or 0)
        collected = int(r_sum.get("collected") or 0)
        coverage_raw_rate = (collected / expected) if expected > 0 else 0.0

        dept_checks = r_sum.get("department_checks", [])
        eff_num = 0
        eff_den = 0
        dept_rates: list[float] = []
        for chk in dept_checks:
            tot = int(chk.get("total") or 0)
            plan_tot = int(chk.get("plan_total") or 0)
            eff_tot = tot if tot > 0 else plan_tot
            if eff_tot <= 0:
                continue
            dp = int(chk.get("distinct_products") or 0)
            eff_num += min(dp, eff_tot)
            eff_den += eff_tot
            if tot == 0 and plan_tot > 0:
                dept_rates.append(0.0)
            else:
                dept_rates.append(dp / eff_tot)

        coverage_rate = (eff_num / eff_den) if eff_den > 0 else coverage_raw_rate
        coverage_dept_min_rate: float | None = min(dept_rates) if dept_rates else None
        distinct_p = int(r_sum.get("distinct_products") or 0)
        tot_rows = int(r_sum.get("total_rows") or 0)
        p_null_rate = float(r_sum.get("price_null_rate") or 0.0)
        oos_rate = float(r_sum.get("out_of_stock_rate") or 0.0)

        gtin_valid_rate = 0.0
        brand_comp = 0.0
        unit_comp = 0.0
        card_rate = 0.0
        price_inv_rate = 0.0
        precios_rows_cnt = 0
        sku_churn_new: float | None = None
        sku_churn_gone: float | None = None
        price_jump_50: float | None = None

        if precios_today_path.exists():
            with duckdb.connect(database=":memory:") as con:
                q_join = f"""
                    SELECT
                        COUNT(*) as cnt,
                        COUNT(CASE WHEN pr.gtin IS NOT NULL THEN 1 END) as gtin_cnt,
                        COUNT(CASE WHEN pr.brand IS NOT NULL AND TRIM(pr.brand) != '' THEN 1 END) as brand_cnt,
                        COUNT(CASE WHEN pr.measurement_unit IS NOT NULL AND TRIM(pr.measurement_unit) != '' THEN 1 END) as unit_cnt,
                        COUNT(CASE WHEN p.card_price IS NOT NULL THEN 1 END) as card_cnt,
                        COUNT(CASE WHEN p.list_price IS NOT NULL AND p.selling_price > p.list_price THEN 1 END) as inv_cnt
                    FROM read_parquet('{precios_today_path.as_posix()}') p
                """
                if productos_path.exists():
                    q_join += f"""
                        LEFT JOIN read_parquet('{productos_path.as_posix()}') pr
                        ON p.retailer = pr.retailer AND p.sku_id = pr.sku_id
                    """
                else:
                    q_join += """
                        LEFT JOIN (SELECT NULL as retailer, NULL as sku_id, NULL as gtin, NULL as brand, NULL as measurement_unit) pr
                        ON false
                    """
                q_join += f" WHERE p.retailer = '{r}'"

                res_q = con.execute(q_join).fetchone()
                if res_q and res_q[0] and res_q[0] > 0:
                    precios_rows_cnt = int(res_q[0])
                    gtin_valid_rate = float(res_q[1]) / precios_rows_cnt
                    brand_comp = float(res_q[2]) / precios_rows_cnt
                    unit_comp = float(res_q[3]) / precios_rows_cnt
                    card_rate = float(res_q[4]) / precios_rows_cnt
                    price_inv_rate = float(res_q[5]) / precios_rows_cnt

                # Churn & jumps against previous snapshot
                if precios_prev_path and precios_prev_path.exists():
                    q_prev = f"""
                        WITH curr AS (
                            SELECT sku_id, selling_price FROM read_parquet('{precios_today_path.as_posix()}') WHERE retailer = '{r}'
                        ),
                        prev AS (
                            SELECT sku_id, selling_price FROM read_parquet('{precios_prev_path.as_posix()}') WHERE retailer = '{r}'
                        )
                        SELECT
                            (SELECT COUNT(*) FROM curr) as curr_cnt,
                            (SELECT COUNT(*) FROM prev) as prev_cnt,
                            (SELECT COUNT(*) FROM curr c WHERE NOT EXISTS (SELECT 1 FROM prev p WHERE p.sku_id = c.sku_id)) as new_cnt,
                            (SELECT COUNT(*) FROM prev p WHERE NOT EXISTS (SELECT 1 FROM curr c WHERE c.sku_id = p.sku_id)) as gone_cnt,
                            COUNT(*) as shared_cnt,
                            COUNT(CASE WHEN p.selling_price > 0 AND (ABS(c.selling_price - p.selling_price) / p.selling_price) > 0.50 THEN 1 END) as jump_cnt
                        FROM curr c
                        JOIN prev p ON c.sku_id = p.sku_id
                    """
                    prev_res = con.execute(q_prev).fetchone()
                    if prev_res:
                        curr_cnt, prev_cnt, new_cnt, gone_cnt, shared_cnt, jump_cnt = prev_res
                        if curr_cnt and curr_cnt > 0:
                            sku_churn_new = float(new_cnt) / curr_cnt
                        if prev_cnt and prev_cnt > 0:
                            sku_churn_gone = float(gone_cnt) / prev_cnt
                        if shared_cnt and shared_cnt > 0:
                            price_jump_50 = float(jump_cnt) / shared_cnt

        # 4. Storage
        r_bronze_bytes = 0
        if r_bronze_dir.exists():
            for f in r_bronze_dir.rglob("*"):
                if f.is_file():
                    r_bronze_bytes += f.stat().st_size
        bronze_mb = r_bronze_bytes / (1024.0 * 1024.0)

        comp_ratio = (
            (1.0 - (precios_mb_val / total_bronze_mb_day))
            if total_bronze_mb_day > 0
            else None
        )

        pt = phase_timings or {}

        row: dict[str, Any] = {
            "dt": dt,
            "retailer": r,
            # Ingesta
            "duration_secs": duration_secs,
            "skus_per_sec": skus_per_sec,
            "avg_latency_ms": rust_m["avg_latency_ms"],
            "p95_latency_ms": rust_m["p95_latency_ms"],
            "peak_ram_mb": rust_m["peak_ram_mb"],
            "mb_transferred": rust_m["mb_transferred"],
            "requests_ok": rust_m["requests_ok"],
            "requests_error": rust_m["requests_error"],
            "http_error_rate": http_error_rate,
            "products_rejected": rust_m["products_rejected"],
            "products_without_skus": rust_m["products_without_skus"],
            "duplicates_detected": rust_m["duplicates_detected"],
            # Procesos
            "run_clean": len(eff_violations) == 0,
            "violations_count": len(eff_violations),
            "collect_attempts": collect_attempts,
            "plan_fallback": plan_fallback,
            "blocked": blocked,
            "phase_discover_secs": pt.get("discover_secs"),
            "phase_collect_secs": pt.get("collect_secs"),
            "phase_tables_secs": pt.get("tables_secs"),
            "phase_prune_secs": pt.get("prune_secs"),
            "phase_identidad_secs": pt.get("identidad_secs"),
            "run_total_secs": pt.get("total_secs"),
            # Calidad
            "expected_products": expected,
            "collected_products": collected,
            "coverage_rate": coverage_rate,
            "coverage_raw_rate": coverage_raw_rate,
            "coverage_dept_min_rate": coverage_dept_min_rate,
            "distinct_products": distinct_p,
            "precios_rows": precios_rows_cnt if precios_rows_cnt > 0 else tot_rows,
            "price_null_rate": p_null_rate,
            "out_of_stock_rate": oos_rate,
            "gtin_valid_rate": gtin_valid_rate,
            "brand_completeness": brand_comp,
            "unit_completeness": unit_comp,
            "card_price_rate": card_rate,
            "sku_churn_new_rate": sku_churn_new,
            "sku_churn_gone_rate": sku_churn_gone,
            "price_inversion_rate": price_inv_rate,
            "price_jump_50_rate": price_jump_50,
            # Almacenamiento
            "bronze_mb": bronze_mb,
            "precios_mb": precios_mb_val,
            "compression_ratio": comp_ratio,
            "disk_free_gib": disk_free_gib,
        }
        rows.append(row)

    return rows


def record_day_kpis(
    repo: Path,
    dt: date,
    *,
    summary: dict[str, Any] | None = None,
    step_results: dict[Any, Any] | None = None,
    violations: list[str] | None = None,
    phase_timings: dict[str, float] | None = None,
    disk_free_gib: float | None = None,
) -> tuple[Path, list[dict[str, Any]]]:
    """Computes and atomically upserts KPIs for date dt into data/reports/kpis_diarios.parquet."""
    repo = Path(repo)
    out_path = kpis_path(repo)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    new_rows = compute_day_kpis(
        repo,
        dt,
        summary=summary,
        step_results=step_results,
        violations=violations,
        phase_timings=phase_timings,
        disk_free_gib=disk_free_gib,
    )
    if not new_rows:
        return out_path, []

    existing_rows: list[dict[str, Any]] = []
    if out_path.exists():
        try:
            t = pq.read_table(out_path)
            all_dict = t.to_pylist()
            # Keep rows with dt != target_dt
            for r in all_dict:
                r_dt = r.get("dt")
                if isinstance(r_dt, str):
                    r_dt = date.fromisoformat(r_dt)
                if r_dt != dt:
                    existing_rows.append(r)
        except Exception:
            existing_rows = []

    combined = existing_rows + new_rows
    combined.sort(key=lambda x: (str(x.get("dt", "")), str(x.get("retailer", ""))))

    # Build pyarrow table matching schema
    pydict: dict[str, list[Any]] = {name: [] for name in KPIS_DIARIOS_SCHEMA.names}
    for row in combined:
        for name in KPIS_DIARIOS_SCHEMA.names:
            pydict[name].append(row.get(name))

    table = pa.Table.from_pydict(pydict, schema=KPIS_DIARIOS_SCHEMA)
    tmp_path = out_path.with_suffix(".parquet.tmp")
    pq.write_table(table, tmp_path, compression="zstd")
    os.replace(tmp_path, out_path)

    return out_path, new_rows


def backfill_kpis(repo: Path) -> tuple[Path | None, int]:
    """Iterates over existing daily-*.json reports and records KPIs."""
    repo = Path(repo)
    reports_dir = repo / "data" / "reports"
    if not reports_dir.exists():
        return None, 0

    dates: list[date] = []
    for f in sorted(reports_dir.glob("daily-*.json")):
        stem = f.stem[len("daily-") :]
        try:
            dates.append(date.fromisoformat(stem))
        except ValueError:
            pass

    dates.sort()
    count = 0
    target_path = None
    for d in dates:
        target_path, _ = record_day_kpis(repo, d)
        count += 1

    return target_path, count


def compute_sla_days(repo: Path, dt: date, window_days: int = 7) -> float | None:
    """Computes % of clean runs in the last window_days ending on dt."""
    repo = Path(repo)
    path = kpis_path(repo)
    if not path.exists():
        return None

    cutoff = dt - timedelta(days=window_days - 1)
    try:
        with duckdb.connect(database=":memory:") as con:
            res = con.execute(
                f"""
                SELECT
                    COUNT(DISTINCT dt) as total_days,
                    COUNT(DISTINCT CASE WHEN run_clean THEN dt END) as clean_days
                FROM read_parquet('{path.as_posix()}')
                WHERE dt >= '{cutoff}' AND dt <= '{dt}'
                """
            ).fetchone()
            if res and res[0] and res[0] > 0:
                return float(res[1]) / float(res[0])
    except Exception:
        pass
    return None


def format_daily_kpis_markdown(
    rows: list[dict[str, Any]], *, sla_7d: float | None = None
) -> list[str]:
    """Formats a compact daily KPI Markdown table."""
    lines: list[str] = [
        "## KPIs de Ingeniería y Calidad",
        "",
    ]
    if sla_7d is not None:
        lines.append(f"**SLA Corrida Limpia (7 días):** `{sla_7d * 100:.1f}%`")
        lines.append("")

    lines.extend([
        "| Retailer | Duración | Throughput | Latencia p95 | RAM Pico | Cobertura | % Con EAN/GTIN | Churn Diario | Precios > Lista |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ])
    for r in rows:
        name = r.get("retailer", "")
        dur = f"{r.get('duration_secs', 0.0):.1f}s"
        th = f"{r.get('skus_per_sec', 0.0):.0f} SKU/s"
        p95 = r.get("p95_latency_ms")
        p95_str = f"{p95:.0f}ms" if p95 is not None else "—"
        ram = f"{r.get('peak_ram_mb', 0.0):.1f}MB"
        cov = f"{r.get('coverage_rate', 0.0) * 100:.1f}%"
        gtin = f"{r.get('gtin_valid_rate', 0.0) * 100:.1f}%"
        c_new = r.get("sku_churn_new_rate")
        churn_str = f"{c_new * 100:.1f}%" if c_new is not None else "—"
        inv = f"{r.get('price_inversion_rate', 0.0) * 100:.2f}%"
        lines.append(f"| {name} | {dur} | {th} | {p95_str} | {ram} | {cov} | {gtin} | {churn_str} | {inv} |")

    return lines


def format_kpis_summary(repo: Path, days: int = 7) -> str:
    """Produces terminal summary text for `scripts/kpis.py show`."""
    repo = Path(repo)
    path = kpis_path(repo)
    if not path.exists():
        return f"No se encontró el archivo de KPIs en {path}. Ejecute `make kpis-backfill` primero."

    with duckdb.connect(database=":memory:") as con:
        con.execute(f"CREATE VIEW kpis AS SELECT * FROM read_parquet('{path.as_posix()}')")
        latest_dt_row = con.execute("SELECT MAX(dt) FROM kpis").fetchone()
        latest_dt = latest_dt_row[0] if latest_dt_row else None
        if not latest_dt:
            return "No hay datos de KPIs registrados."

        cutoff = latest_dt - timedelta(days=days - 1)

        out: list[str] = [
            "================================================================================",
            f"       RETAIL PRICING INTELLIGENCE — KPIs DE INGENIERÍA Y CALIDAD ({latest_dt})",
            "================================================================================",
            "",
            "1. INGENIERÍA DE INGESTA (RUST — RENDIMIENTO Y RESILIENCIA):",
            "--------------------------------------------------------------------------------",
            "Retailer   | Duración | Throughput | Lat Media | Lat p95 | RAM Pico | Err HTTP | Descartados",
            "-----------+----------+------------+-----------+---------+----------+----------+------------",
        ]
        r_rows = con.execute(f"SELECT * FROM kpis WHERE dt = '{latest_dt}' ORDER BY retailer").fetchall()
        cols = [d[0] for d in con.execute("SELECT * FROM kpis LIMIT 0").description]
        col_idx = {name: i for i, name in enumerate(cols)}

        for row in r_rows:
            ret = row[col_idx["retailer"]]
            dur = f"{row[col_idx['duration_secs']]:.1f}s"
            th = f"{row[col_idx['skus_per_sec']]:.0f}/s"
            lat_avg = f"{row[col_idx['avg_latency_ms']]:.0f}ms"
            p95 = row[col_idx["p95_latency_ms"]]
            lat_p95 = f"{p95:.0f}ms" if p95 is not None else "—"
            ram = f"{row[col_idx['peak_ram_mb']]:.1f}MB"
            err = f"{row[col_idx['http_error_rate']] * 100:.1f}%"
            rej = row[col_idx["products_rejected"]] + row[col_idx["duplicates_detected"]]
            out.append(f"{ret:<10} | {dur:<8} | {th:<10} | {lat_avg:<9} | {lat_p95:<7} | {ram:<8} | {err:<8} | {rej:<10}")

        out.extend([
            "",
            "2. PROCESOS Y ORQUESTACIÓN (SRE / SLA):",
            "--------------------------------------------------------------------------------",
        ])
        sla = con.execute(
            f"SELECT COUNT(DISTINCT dt), COUNT(DISTINCT CASE WHEN run_clean THEN dt END) FROM kpis WHERE dt >= '{cutoff}'"
        ).fetchone()
        tot_d = sla[0] if sla else 0
        cln_d = sla[1] if sla else 0
        sla_pct = (cln_d / tot_d * 100.0) if tot_d > 0 else 0.0
        cal_pct = (cln_d / days * 100.0) if days > 0 else 0.0
        out.append(
            f"- SLA Corrida Limpia ({days} días): {cln_d}/{tot_d} días registrados ({sla_pct:.1f}%) | {cln_d}/{days} calendario ({cal_pct:.1f}%)"
        )

        first_r = r_rows[0]
        p_disc = first_r[col_idx["phase_discover_secs"]]
        p_coll = first_r[col_idx["phase_collect_secs"]]
        p_tabl = first_r[col_idx["phase_tables_secs"]]
        p_prun = first_r[col_idx["phase_prune_secs"]]
        p_tot = first_r[col_idx["run_total_secs"]]
        disc_str = f"{p_disc:.1f}s" if p_disc is not None else "—"
        coll_str = f"{p_coll:.1f}s" if p_coll is not None else "—"
        tabl_str = f"{p_tabl:.1f}s" if p_tabl is not None else "—"
        prun_str = f"{p_prun:.1f}s" if p_prun is not None else "—"
        tot_str = f"{p_tot:.1f}s" if p_tot is not None else "—"
        out.append(f"- Tiempos por Fase: Discover={disc_str} | Collect={coll_str} | Tablas={tabl_str} | Poda={prun_str} | Total={tot_str}")

        out.extend([
            "",
            "3. CALIDAD DEL DATO (QA & CONSISTENCIA):",
            "--------------------------------------------------------------------------------",
            "Retailer   | Cobertura | % GTIN | % Brand | % Unit | % Card | Churn Nuevos | Churn Bajas | Precios > Lista",
            "-----------+-----------+--------+---------+--------+--------+--------------+-------------+----------------",
        ])
        for row in r_rows:
            ret = row[col_idx["retailer"]]
            cov = f"{row[col_idx['coverage_rate']] * 100:.1f}%"
            gtin = f"{row[col_idx['gtin_valid_rate']] * 100:.1f}%"
            brand = f"{row[col_idx['brand_completeness']] * 100:.1f}%"
            unit = f"{row[col_idx['unit_completeness']] * 100:.1f}%"
            card = f"{row[col_idx['card_price_rate']] * 100:.1f}%"
            c_new = row[col_idx["sku_churn_new_rate"]]
            c_gone = row[col_idx["sku_churn_gone_rate"]]
            c_new_str = f"{c_new * 100:.1f}%" if c_new is not None else "—"
            c_gone_str = f"{c_gone * 100:.1f}%" if c_gone is not None else "—"
            inv = f"{row[col_idx['price_inversion_rate']] * 100:.2f}%"
            out.append(f"{ret:<10} | {cov:<9} | {gtin:<6} | {brand:<7} | {unit:<6} | {card:<6} | {c_new_str:<12} | {c_gone_str:<11} | {inv:<15}")

        out.extend([
            "",
            "4. ALMACENAMIENTO Y SOSTENIBILIDAD:",
            "--------------------------------------------------------------------------------",
        ])
        p_mb = first_r[col_idx["precios_mb"]]
        c_ratio = first_r[col_idx["compression_ratio"]]
        df_gib = first_r[col_idx["disk_free_gib"]]
        tot_bronze_mb = sum(r[col_idx["bronze_mb"]] for r in r_rows)
        ratio_str = f"{c_ratio * 100:.1f}%" if c_ratio is not None else "—"
        df_str = f"{df_gib:.1f} GiB" if df_gib is not None else "—"
        out.append(f"- Bronze crudo día: {tot_bronze_mb:.2f} MB | Tabla precios: {p_mb:.2f} MB (Ahorro/Compresión: {ratio_str})")
        out.append(f"- Espacio libre en disco post-poda: {df_str}")
        out.append("================================================================================")

        return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Retail Intel Daily KPIs Engine")
    subparsers = parser.add_subparsers(dest="command", required=True)

    record_p = subparsers.add_parser("record", help="Record KPIs for a specific day")
    record_p.add_argument("--dt", required=True, help="Business date YYYY-MM-DD")
    record_p.add_argument("--repo", type=Path, default=Path.cwd(), help="Repository root")

    backfill_p = subparsers.add_parser("backfill", help="Backfill KPIs for all reports")
    backfill_p.add_argument("--repo", type=Path, default=Path.cwd(), help="Repository root")

    show_p = subparsers.add_parser("show", help="Show summary in terminal")
    show_p.add_argument("--days", type=int, default=7, help="Window days (default 7)")
    show_p.add_argument("--repo", type=Path, default=Path.cwd(), help="Repository root")

    args = parser.parse_args(argv)
    repo = args.repo.resolve()

    if args.command == "record":
        d = date.fromisoformat(args.dt)
        p, rows = record_day_kpis(repo, d)
        print(f"Recorded {len(rows)} KPI rows to {p}")
        return 0

    if args.command == "backfill":
        backfill_path, cnt = backfill_kpis(repo)
        print(f"Backfilled KPIs for {cnt} dates into {backfill_path}")
        return 0

    if args.command == "show":
        print(format_kpis_summary(repo, days=args.days))
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
