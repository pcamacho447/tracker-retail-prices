from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from scripts.kpis import (
    KPIS_DIARIOS_SCHEMA,
    backfill_kpis,
    compute_day_kpis,
    compute_sla_days,
    format_daily_kpis_markdown,
    format_kpis_summary,
    kpis_path,
    main,
    record_day_kpis,
)
from scripts.tables import PRECIOS_SCHEMA, PRODUCTOS_SCHEMA


def _make_dummy_env(repo: Path) -> None:
    # dt=2026-11-15: day 1
    # dt=2026-11-16: day 2
    for d in ("2026-11-15", "2026-11-16"):
        (repo / "data" / "reports").mkdir(parents=True, exist_ok=True)
        (repo / "data" / "tablas" / "precios").mkdir(parents=True, exist_ok=True)
        (repo / "data" / "tablas" / "productos").mkdir(parents=True, exist_ok=True)
        (repo / "data" / "bronze" / f"dt={d}" / "retailer=metro").mkdir(parents=True, exist_ok=True)

    # 1. Day 1 Bronze metrics (legacy, no p95_latency_ms)
    metrics_15 = {
        "extraction_run_id": "11111111-1111-1111-1111-111111111111",
        "retailer": "metro",
        "extractor_version": "v1",
        "bronze_contract_version": "2.0.0",
        "categories": [],
        "categories_detail": [],
        "started_at": "2026-11-15T11:00:00Z",
        "finished_at": "2026-11-15T11:02:00Z",
        "business_date": "2026-11-15",
        "requested_postal_code": None,
        "status": "success",
        "error": None,
        "products_recovered": 2,
        "skus_recovered": 2,
        "pages_fetched": 1,
        "duplicates_detected": 0,
        "requests_ok": 1,
        "requests_error": 0,
        "avg_latency_ms": 250.0,
        "mb_transferred": 1.5,
        "total_duration_secs": 10.0,
        "peak_ram_mb": 55.0,
        "parquet_path": "part.parquet",
    }
    (repo / "data" / "bronze" / "dt=2026-11-15" / "retailer=metro" / "metrics-1.json").write_text(
        json.dumps(metrics_15), encoding="utf-8"
    )
    (repo / "data" / "bronze" / "dt=2026-11-15" / "retailer=metro" / "part-1.parquet").write_bytes(b"dummy")

    # Day 1 daily report
    daily_15 = {
        "date": "2026-11-15",
        "violations": [],
        "summary": {
            "metro": {
                "expected": 2,
                "collected": 2,
                "distinct_products": 2,
                "total_rows": 2,
                "price_null_rate": 0.0,
                "out_of_stock_rate": 0.0,
            }
        },
        "step_results": {
            "metro:collect": {
                "returncode": 0,
                "attempts": 1,
                "log_path": "dummy.log",
                "fallback_plan": False,
                "blocked": False,
            }
        },
        "tables": {"status": "ok", "precios_rows": 2, "productos_rows": 2},
    }
    (repo / "data" / "reports" / "daily-2026-11-15.json").write_text(json.dumps(daily_15), encoding="utf-8")

    # Day 1 precios
    precios_15_data = {
        "dt": [date(2026, 11, 15), date(2026, 11, 15)],
        "retailer": ["metro", "metro"],
        "sku_id": ["SKU1", "SKU2"],
        "seller_name": ["Metro", "Metro"],
        "category_path": ["Abarrotes", "Abarrotes"],
        "list_price": [10.0, 20.0],
        "selling_price": [8.0, 18.0],
        "card_price": [7.0, None],
        "card_program": ["Cencosud", None],
        "promociones": [["Promo1"], []],
        "seller_id": ["1", "1"],
        "es_marketplace": [False, False],
        "departamento": ["Abarrotes", "Abarrotes"],
    }
    pq.write_table(
        pa.Table.from_pydict(precios_15_data, schema=PRECIOS_SCHEMA),
        repo / "data" / "tablas" / "precios" / "dt=2026-11-15.parquet",
    )

    # Catalogo bimestral
    prod_data = {
        "retailer": ["metro", "metro", "metro"],
        "sku_id": ["SKU1", "SKU2", "SKU3"],
        "product_id": ["P1", "P2", "P3"],
        "ean": ["7750123456789", "1234", "7759999999999"],
        "raw_name": ["Arroz 1kg", "Fideos 500g", "Aceite 1L"],
        "brand": ["Costeño", "Don Vittorio", ""],
        "category_path": ["Abarrotes", "Abarrotes", "Abarrotes"],
        "measurement_unit": ["kg", "g", None],
        "unit_multiplier": [1.0, 0.5, 1.0],
        "product_url": ["url1", "url2", "url3"],
        "first_seen": [date(2026, 11, 15), date(2026, 11, 15), date(2026, 11, 16)],
        "last_seen": [date(2026, 11, 15), date(2026, 11, 16), date(2026, 11, 16)],
        "gtin": ["07750123456789", None, "07759999999999"],
        "gtin_interno": [False, None, False],
        "last_seller_id": ["1", "1", "1"],
        "es_marketplace": [False, False, False],
        "departamento": ["Abarrotes", "Abarrotes", "Abarrotes"],
    }
    pq.write_table(
        pa.Table.from_pydict(prod_data, schema=PRODUCTOS_SCHEMA),
        repo / "data" / "tablas" / "productos" / "2026-11_2026-12.parquet",
    )


def test_compute_day_kpis_first_day_and_legacy_metrics(tmp_path: Path):
    repo = tmp_path
    _make_dummy_env(repo)

    rows = compute_day_kpis(
        repo,
        date(2026, 11, 15),
        phase_timings={
            "discover_secs": 1.0,
            "collect_secs": 10.0,
            "tables_secs": 0.5,
            "prune_secs": 0.1,
            "total_secs": 12.0,
        },
        disk_free_gib=50.0,
    )
    assert len(rows) == 1
    r = rows[0]
    assert r["retailer"] == "metro"
    assert r["dt"] == date(2026, 11, 15)
    assert r["p95_latency_ms"] is None  # legacy json had no p95
    assert r["avg_latency_ms"] == 250.0
    assert r["duration_secs"] == 10.0
    assert r["skus_per_sec"] == 0.2  # 2 skus / 10s
    assert r["run_clean"] is True
    assert r["violations_count"] == 0
    assert r["collect_attempts"] == 1
    assert r["plan_fallback"] is False
    assert r["blocked"] is False

    # Churn and jumps on first day must be None
    assert r["sku_churn_new_rate"] is None
    assert r["sku_churn_gone_rate"] is None
    assert r["price_jump_50_rate"] is None

    # Completeness (2 active SKUs: SKU1 has gtin, brand, unit; SKU2 has no gtin, has brand, has unit)
    assert r["gtin_valid_rate"] == 0.5
    assert r["brand_completeness"] == 1.0
    assert r["unit_completeness"] == 1.0
    assert r["card_price_rate"] == 0.5
    assert r["price_inversion_rate"] == 0.0

    # Storage
    assert r["bronze_mb"] > 0
    assert r["precios_mb"] > 0
    assert r["compression_ratio"] is not None
    assert r["disk_free_gib"] == 50.0


def test_compute_day_kpis_second_day_churn_jumps_and_p95(tmp_path: Path):
    repo = tmp_path
    _make_dummy_env(repo)

    # Day 2: SKU1 disappeared, SKU3 is new, SKU2 had price jump from 18.0 to 40.0 (+122%) and inversion (list=30, selling=40)
    metrics_16 = {
        "extraction_run_id": "22222222-2222-2222-2222-222222222222",
        "retailer": "metro",
        "extractor_version": "v1",
        "bronze_contract_version": "2.0.0",
        "categories": [],
        "categories_detail": [],
        "started_at": "2026-11-16T11:00:00Z",
        "finished_at": "2026-11-16T11:02:00Z",
        "business_date": "2026-11-16",
        "requested_postal_code": None,
        "status": "success",
        "error": None,
        "products_recovered": 2,
        "skus_recovered": 2,
        "pages_fetched": 1,
        "duplicates_detected": 0,
        "requests_ok": 1,
        "requests_error": 0,
        "avg_latency_ms": 300.0,
        "p95_latency_ms": 820.0,
        "mb_transferred": 2.0,
        "total_duration_secs": 8.0,
        "peak_ram_mb": 60.0,
        "parquet_path": "part.parquet",
    }
    (repo / "data" / "bronze" / "dt=2026-11-16" / "retailer=metro" / "metrics-2.json").write_text(
        json.dumps(metrics_16), encoding="utf-8"
    )
    (repo / "data" / "bronze" / "dt=2026-11-16" / "retailer=metro" / "part-2.parquet").write_bytes(b"dummy123")

    daily_16 = {
        "date": "2026-11-16",
        "violations": ["D4_DROP:metro"],
        "summary": {
            "metro": {
                "expected": 2,
                "collected": 2,
                "distinct_products": 2,
                "total_rows": 2,
                "price_null_rate": 0.0,
                "out_of_stock_rate": 0.0,
            }
        },
        "step_results": {
            "metro:collect": {
                "returncode": 0,
                "attempts": 2,
                "log_path": "dummy.log",
                "fallback_plan": True,
                "blocked": False,
            }
        },
        "tables": {"status": "ok", "precios_rows": 2, "productos_rows": 3},
    }
    (repo / "data" / "reports" / "daily-2026-11-16.json").write_text(json.dumps(daily_16), encoding="utf-8")

    precios_16_data = {
        "dt": [date(2026, 11, 16), date(2026, 11, 16)],
        "retailer": ["metro", "metro"],
        "sku_id": ["SKU2", "SKU3"],
        "seller_name": ["Metro", "Metro"],
        "category_path": ["Abarrotes", "Abarrotes"],
        "list_price": [30.0, 15.0],
        "selling_price": [40.0, 15.0],  # SKU2 inverted
        "card_price": [None, None],
        "card_program": [None, None],
        "promociones": [[], []],
        "seller_id": ["1", "1"],
        "es_marketplace": [False, False],
        "departamento": ["Abarrotes", "Abarrotes"],
    }
    pq.write_table(
        pa.Table.from_pydict(precios_16_data, schema=PRECIOS_SCHEMA),
        repo / "data" / "tablas" / "precios" / "dt=2026-11-16.parquet",
    )

    rows = compute_day_kpis(repo, date(2026, 11, 16))
    assert len(rows) == 1
    r = rows[0]
    assert r["p95_latency_ms"] == 820.0
    assert r["run_clean"] is False
    assert r["violations_count"] == 1
    assert r["collect_attempts"] == 2
    assert r["plan_fallback"] is True

    # Churn: Day 1 had {SKU1, SKU2}. Day 2 has {SKU2, SKU3}.
    # New = SKU3 (1 / 2 = 0.5), Gone = SKU1 (1 / 2 = 0.5)
    assert r["sku_churn_new_rate"] == 0.5
    assert r["sku_churn_gone_rate"] == 0.5

    # Jump: SKU2 was 18.0, now 40.0. abs(40 - 18) / 18 = 1.22 > 0.5. 1 out of 1 shared = 1.0
    assert r["price_jump_50_rate"] == 1.0

    # Inversion: SKU2 has selling 40 > list 30. 1 out of 2 = 0.5
    assert r["price_inversion_rate"] == 0.5


def test_compute_day_kpis_handles_zero_denominators(tmp_path: Path):
    repo = tmp_path
    (repo / "data" / "reports").mkdir(parents=True, exist_ok=True)
    daily_empty = {
        "date": "2026-11-15",
        "violations": [],
        "summary": {
            "plazavea": {
                "expected": 0,
                "collected": 0,
                "distinct_products": 0,
                "total_rows": 0,
                "price_null_rate": 0.0,
                "out_of_stock_rate": 0.0,
            }
        },
        "step_results": {},
        "tables": {"status": "ok", "precios_rows": 0, "productos_rows": 0},
    }
    (repo / "data" / "reports" / "daily-2026-11-15.json").write_text(json.dumps(daily_empty), encoding="utf-8")

    rows = compute_day_kpis(repo, date(2026, 11, 15))
    assert len(rows) == 1
    r = rows[0]
    assert r["retailer"] == "plazavea"
    assert r["duration_secs"] == 0.0
    assert r["skus_per_sec"] == 0.0
    assert r["coverage_rate"] == 0.0
    assert r["compression_ratio"] is None


def test_record_day_kpis_is_idempotent_and_backfill_works(tmp_path: Path):
    repo = tmp_path
    _make_dummy_env(repo)

    path, rows1 = record_day_kpis(repo, date(2026, 11, 15))
    assert path.exists()
    t1 = pq.read_table(path)
    assert t1.num_rows == 1

    # Record again same day -> must remain 1 row
    path, rows2 = record_day_kpis(repo, date(2026, 11, 15))
    t2 = pq.read_table(path)
    assert t2.num_rows == 1

    # Delete parquet and run backfill
    path.unlink()
    backfill_path, count = backfill_kpis(repo)
    assert backfill_path is not None
    assert backfill_path.exists()
    assert count == 1  # 1 day present in reports


def test_cli_show_outputs_all_four_sections(tmp_path: Path, capsys):
    repo = tmp_path
    _make_dummy_env(repo)
    record_day_kpis(repo, date(2026, 11, 15))

    code = main(["show", "--days", "7", "--repo", str(repo)])
    assert code == 0
    captured = capsys.readouterr().out
    assert "1. INGENIERÍA DE INGESTA" in captured
    assert "2. PROCESOS Y ORQUESTACIÓN" in captured
    assert "3. CALIDAD DEL DATO" in captured
    assert "4. ALMACENAMIENTO Y SOSTENIBILIDAD" in captured


def test_compute_day_kpis_uses_department_checks_union_capped_per_dept(tmp_path: Path):
    repo = tmp_path
    _make_dummy_env(repo)
    dt = date(2026, 11, 15)
    summary = {
        "tottus": {
            "expected": 200,
            "collected": 180,
            "distinct_products": 150,
            "total_rows": 180,
            "price_null_rate": 0.0,
            "out_of_stock_rate": 0.0,
            "department_checks": [
                {"query": "q1", "label": "D1", "total": 100, "distinct_products": 120},
                {"query": "q2", "label": "D2", "total": 100, "distinct_products": 80},
            ],
        }
    }
    rows = compute_day_kpis(repo, dt, summary=summary, violations=[], step_results={}, phase_timings={})
    tottus_row = next(r for r in rows if r["retailer"] == "tottus")
    # Capped per dept: min(120, 100) + min(80, 100) = 180 / 200 = 0.9
    assert abs(tottus_row["coverage_rate"] - 0.9) < 1e-9


def test_compute_day_kpis_records_raw_dept_min_and_identidad_secs(tmp_path: Path):
    repo = tmp_path
    _make_dummy_env(repo)
    dt = date(2026, 11, 15)
    summary = {
        "tottus": {
            "expected": 200,
            "collected": 150,
            "distinct_products": 150,
            "total_rows": 150,
            "price_null_rate": 0.0,
            "out_of_stock_rate": 0.0,
            "department_checks": [
                {"query": "q1", "label": "D1", "total": 100, "plan_total": 100, "distinct_products": 90},
                {"query": "q2", "label": "D2", "total": 0, "plan_total": 100, "distinct_products": 0},
            ],
        }
    }
    rows = compute_day_kpis(
        repo,
        dt,
        summary=summary,
        violations=[],
        step_results={},
        phase_timings={"identidad_secs": 12.5},
    )
    tottus_row = next(r for r in rows if r["retailer"] == "tottus")
    assert abs(tottus_row["coverage_raw_rate"] - 0.75) < 1e-9
    assert tottus_row["coverage_dept_min_rate"] == 0.0
    assert tottus_row["phase_identidad_secs"] == 12.5


def test_compute_day_kpis_fallback_when_no_department_checks(tmp_path: Path):
    repo = tmp_path
    _make_dummy_env(repo)
    dt = date(2026, 11, 15)
    summary = {
        "tottus": {
            "expected": 200,
            "collected": 160,
            "distinct_products": 150,
            "total_rows": 160,
            "price_null_rate": 0.0,
            "out_of_stock_rate": 0.0,
            "department_checks": [],
        }
    }
    rows = compute_day_kpis(repo, dt, summary=summary, violations=[], step_results={}, phase_timings={})
    tottus_row = next(r for r in rows if r["retailer"] == "tottus")
    assert abs(tottus_row["coverage_rate"] - 0.8) < 1e-9
    assert abs(tottus_row["coverage_raw_rate"] - 0.8) < 1e-9
    assert tottus_row["coverage_dept_min_rate"] is None
