"""Reproducing tests (RED->GREEN) for post-v0.1.8 whole-branch review fixes."""

from __future__ import annotations

from datetime import date
import json
import os
from pathlib import Path
import subprocess
import sys

import duckdb

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.analisis.canasta_ponderada import (
    calcular_costo_canasta_ponderada,
    comparar_canasta_lider_vs_propia,
)
from scripts.analisis.shrinkflation import (
    detect_shrinkflation_events,
    detect_shrinkflation_from_duckdb,
)
from scripts.daily_run import StepResult, evaluate_daily, summarize_day
from scripts.historial import open_history
from scripts.matching.auditar_conflictos import format_conflicts_report, summarize_conflicts


def test_cli_scripts_run_directly_without_pythonpath(tmp_path: Path) -> None:
    """Fix 1: CLI scripts deben ejecutarse directamente sin PYTHONPATH=."""
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}

    out_html = tmp_path / "weekly.html"
    res_report = subprocess.run(
        [sys.executable, str(ROOT_DIR / "scripts" / "reporte_semanal.py"), "--mock", "--output", str(out_html)],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
    )
    assert res_report.returncode == 0, res_report.stderr
    assert out_html.exists()

    repo = tmp_path / "mini_repo"
    precios_dir = repo / "data" / "tablas" / "precios"
    precios_dir.mkdir(parents=True)
    con = duckdb.connect(":memory:")
    pq_path = precios_dir / "dt=2026-11-26.parquet"
    con.execute(
        f"""
        COPY (
            SELECT
                DATE '2026-11-26' AS dt,
                'tottus' AS retailer,
                'sku1' AS product_id,
                'sku1' AS sku_id,
                'Abarrotes' AS departamento,
                false AS es_marketplace,
                10.0::DOUBLE AS selling_price,
                12.0::DOUBLE AS list_price,
                NULL::DOUBLE AS card_price
        ) TO '{pq_path.as_posix()}' (FORMAT PARQUET)
        """
    )
    con.close()

    res_hist = subprocess.run(
        [sys.executable, str(ROOT_DIR / "scripts" / "historial.py"), "--repo", str(repo)],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
    )
    assert res_hist.returncode == 0, res_hist.stderr


def test_equivalentes_includes_gram_measured_pasta_dental_and_desodorante(tmp_path: Path) -> None:
    """Fix 2: `equivalentes` debe incluir `pasta_dental` y `desodorante` medidos en gramos."""
    repo = tmp_path / "repo_eq"
    precios_dir = repo / "data" / "tablas" / "precios"
    fichas_dir = repo / "data" / "tablas" / "fichas"
    ident_dir = repo / "data" / "tablas" / "identidad"
    precios_dir.mkdir(parents=True)
    fichas_dir.mkdir(parents=True)
    ident_dir.mkdir(parents=True)

    con = duckdb.connect(":memory:")
    con.execute(
        f"""
        COPY (
            SELECT
                DATE '2026-11-26' AS dt,
                'plazavea' AS retailer,
                'sku_pd' AS product_id,
                'sku_pd' AS sku_id,
                'Cuidado Personal' AS departamento,
                false AS es_marketplace,
                8.0::DOUBLE AS selling_price,
                10.0::DOUBLE AS list_price,
                NULL::DOUBLE AS card_price
            UNION ALL
            SELECT
                DATE '2026-11-26' AS dt,
                'plazavea' AS retailer,
                'sku_deo' AS product_id,
                'sku_deo' AS sku_id,
                'Cuidado Personal' AS departamento,
                false AS es_marketplace,
                12.0::DOUBLE AS selling_price,
                14.0::DOUBLE AS list_price,
                NULL::DOUBLE AS card_price
        ) TO '{(precios_dir / "dt=2026-11-26.parquet").as_posix()}' (FORMAT PARQUET);

        COPY (
            SELECT
                'plazavea' AS retailer,
                'sku_pd' AS sku_id,
                'colgate' AS marca_norm,
                false AS combo,
                false AS al_peso,
                1 AS unidades,
                100.0::DOUBLE AS contenido_total,
                'g' AS contenido_unidad_base,
                'kg' AS medida_base,
                0.1::DOUBLE AS factor_base,
                NULL::VARCHAR AS envase,
                'COMPLETA' AS estado_ficha
            UNION ALL
            SELECT
                'plazavea' AS retailer,
                'sku_deo' AS sku_id,
                'rexona' AS marca_norm,
                false AS combo,
                false AS al_peso,
                1 AS unidades,
                50.0::DOUBLE AS contenido_total,
                'g' AS contenido_unidad_base,
                'kg' AS medida_base,
                0.05::DOUBLE AS factor_base,
                NULL::VARCHAR AS envase,
                'COMPLETA' AS estado_ficha
        ) TO '{(fichas_dir / "fichas.parquet").as_posix()}' (FORMAT PARQUET);

        COPY (
            SELECT 'plazavea' AS retailer, 'sku_pd' AS sku_id, 'ti_pd' AS trade_item_id, 'N1' AS match_method
            UNION ALL
            SELECT 'plazavea' AS retailer, 'sku_deo' AS sku_id, 'ti_deo' AS trade_item_id, 'N1' AS match_method
        ) TO '{(ident_dir / "bridge_sku_trade_item_vigente.parquet").as_posix()}' (FORMAT PARQUET);

        COPY (
            SELECT
                'ti_pd' AS trade_item_id,
                'colgate' AS brand,
                'Colgate Triple Accion 100g' AS commercial_description,
                false AS combo,
                1 AS pack_units,
                100.0::DOUBLE AS contenido_total,
                'g' AS contenido_unidad_base,
                'VERIFICADO' AS estado
            UNION ALL
            SELECT
                'ti_deo' AS trade_item_id,
                'rexona' AS brand,
                'Rexona Barra 50g' AS commercial_description,
                false AS combo,
                1 AS pack_units,
                50.0::DOUBLE AS contenido_total,
                'g' AS contenido_unidad_base,
                'VERIFICADO' AS estado
        ) TO '{(ident_dir / "dim_trade_item.parquet").as_posix()}' (FORMAT PARQUET);

        COPY (
            SELECT
                'cg_pd' AS comparison_group_id,
                'pasta_dental:fluor:75_125ml' AS group_code,
                'pasta_dental' AS category_id,
                'Pasta dental 75-125ml/g' AS group_description,
                'L' AS comparison_unit
            UNION ALL
            SELECT
                'cg_deo' AS comparison_group_id,
                'desodorante:barra:40_70ml' AS group_code,
                'desodorante' AS category_id,
                'Desodorante barra 40-70ml/g' AS group_description,
                'L' AS comparison_unit
        ) TO '{(ident_dir / "dim_comparison_group.parquet").as_posix()}' (FORMAT PARQUET);

        COPY (
            SELECT 'ti_pd' AS trade_item_id, 'cg_pd' AS comparison_group_id
            UNION ALL
            SELECT 'ti_deo' AS trade_item_id, 'cg_deo' AS comparison_group_id
        ) TO '{(ident_dir / "bridge_trade_item_comparison_group.parquet").as_posix()}' (FORMAT PARQUET);
        """
    )
    con.close()

    db_path, rejected = open_history(repo)
    assert rejected == []
    assert db_path is not None

    hcon = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = hcon.execute(
            "SELECT trade_item_id, precio_por_unidad_base FROM equivalentes ORDER BY trade_item_id"
        ).fetchall()
    finally:
        hcon.close()

    assert rows == [("ti_deo", 240.0), ("ti_pd", 80.0)]


def test_canasta_no_double_weighting_and_no_fake_100pct_savings() -> None:
    """Fix 3: No doble-ponderar `qty * w` ni reportar 100% ahorro cuando falta marca propia."""
    cfg = json.loads((ROOT_DIR / "config" / "analisis" / "canasta_inei.json").read_text(encoding="utf-8"))
    # Con todos los ítems a S/ 1.00, el costo mensual de la canasta debe ser sum(1.0 * cantidad_mensual_hogar)
    all_one = {it["type_id"]: 1.0 for it in cfg["items"]}
    expected_total = round(sum(float(it["cantidad_mensual_hogar"]) for it in cfg["items"]), 4)
    assert calcular_costo_canasta_ponderada(all_one, cfg) == expected_total

    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE equivalentes (
            dt DATE, retailer VARCHAR, group_code VARCHAR, marca_norm VARCHAR, precio_por_unidad_base DOUBLE
        );
        INSERT INTO equivalentes VALUES
            ('2026-11-26', 'wong', 'arroz:extra:750_1050g', 'costeno', 5.40),
            ('2026-11-26', 'plazavea', 'arroz:extra:750_1050g', 'costeno', 5.00),
            ('2026-11-26', 'plazavea', 'arroz:extra:750_1050g', 'bells', 3.80);
        """
    )
    res = comparar_canasta_lider_vs_propia(con, dt=date(2026, 11, 26), config=cfg)
    assert [r["retailer"] for r in res] == ["plazavea"]
    assert all(r["ahorro_pct"] != 100.0 for r in res)


def test_summarize_day_excludes_superseded_split_vtex_parent_slice(tmp_path: Path) -> None:
    """Fix 4: Subtramo padre VTEX reintentado tras split no debe disparar D2_INCOMPLETE ni duplicar expected."""
    bronze = tmp_path / "bronze"
    catalog = tmp_path / "catalog"
    dt = date(2026, 11, 26)
    pv_dir = bronze / f"dt={dt}" / "retailer=plazavea"
    pv_dir.mkdir(parents=True)
    cat_dt_dir = catalog / f"dt={dt}"
    cat_dt_dir.mkdir(parents=True)

    parent_q = "C:/297/ P:[23.75 TO 31.64]"
    child_1 = "C:/297/ P:[23.75 TO 27.69]"
    child_2 = "C:/297/ P:[27.70 TO 31.64]"

    (cat_dt_dir / "plazavea.json").write_text(
        json.dumps(
            {
                "retailer": "plazavea",
                "queries": [
                    {"query": child_1, "label": "Cuidado (subtramo 1)"},
                    {"query": child_2, "label": "Cuidado (subtramo 2)"},
                ],
                "checks": [],
            }
        ),
        encoding="utf-8",
    )

    (pv_dir / "metrics-001.json").write_text(
        json.dumps(
            {
                "finished_at": "2026-11-26T05:00:00Z",
                "categories_detail": [
                    {"category": parent_q, "stop_reason": "error", "total_available": 100},
                ],
            }
        ),
        encoding="utf-8",
    )
    (pv_dir / "metrics-002.json").write_text(
        json.dumps(
            {
                "finished_at": "2026-11-26T05:05:00Z",
                "categories_detail": [
                    {"category": child_1, "stop_reason": "exhausted", "total_available": 50},
                    {"category": child_2, "stop_reason": "exhausted", "total_available": 50},
                ],
            }
        ),
        encoding="utf-8",
    )

    con = duckdb.connect(":memory:")
    con.execute(
        f"""
        COPY (
            SELECT 'p' || i AS product_id, '{child_1}' AS query_term, 'ok' AS availability_status, 25.0 AS selling_price
            FROM range(1, 51) tbl(i)
            UNION ALL
            SELECT 'q' || i AS product_id, '{child_2}' AS query_term, 'ok' AS availability_status, 29.0 AS selling_price
            FROM range(1, 51) tbl(i)
        ) TO '{(pv_dir / "part-000.parquet").as_posix()}' (FORMAT PARQUET)
        """
    )
    con.close()

    tottus_plan = tmp_path / "tottus.json"
    tottus_plan.write_text(json.dumps({"retailer": "tottus", "queries": [], "checks": []}), encoding="utf-8")

    summary = summarize_day(bronze, catalog, dt, tottus_plan=tottus_plan)
    assert parent_q not in summary["plazavea"]["queries"]
    assert summary["plazavea"]["expected"] == 100

    violations = evaluate_daily(
        summary,
        previous=None,
        step_results={("plazavea", "collect"): StepResult(returncode=0, attempts=2, log_path=tmp_path / "run.log")},
        missing_days=[],
        gate_violations=[],
    )
    assert "D2_INCOMPLETE:plazavea" not in violations


def test_shrinkflation_handles_missing_productos_units_and_overlapping_skus() -> None:
    """Fix 5: No fallar sin `productos`, ignorar unidades distintas y evitar falsas alertas por SKUs simultáneos."""
    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE precios (
            dt DATE, retailer VARCHAR, sku_id VARCHAR, selling_price DOUBLE, es_marketplace BOOLEAN
        );
        CREATE TABLE fichas (
            retailer VARCHAR, sku_id VARCHAR, combo BOOLEAN, al_peso BOOLEAN,
            contenido_total DOUBLE, contenido_unidad_base VARCHAR
        );
        INSERT INTO fichas VALUES ('plazavea', 's1', false, false, 1000.0, 'g');
        INSERT INTO precios VALUES ('2026-11-26', 'plazavea', 's1', 5.0, false);
        """
    )
    assert detect_shrinkflation_from_duckdb(con) == []
    con.close()

    # Dos SKUs distintos con el mismo GTIN coexistiendo en los mismos días NO deben emitir alertas diarias repetidas
    coexisting = [
        {"dt": "2026-11-01", "retailer": "metro", "sku_id": "a", "gtin": "7750001", "contenido_total": 1000.0, "contenido_unidad_base": "g", "precio": 10.0},
        {"dt": "2026-11-01", "retailer": "metro", "sku_id": "b", "gtin": "7750001", "contenido_total": 900.0, "contenido_unidad_base": "g", "precio": 10.0},
        {"dt": "2026-11-02", "retailer": "metro", "sku_id": "a", "gtin": "7750001", "contenido_total": 1000.0, "contenido_unidad_base": "g", "precio": 10.0},
        {"dt": "2026-11-02", "retailer": "metro", "sku_id": "b", "gtin": "7750001", "contenido_total": 900.0, "contenido_unidad_base": "g", "precio": 10.0},
        # Unidades incompatibles (g vs ml) dentro del mismo SKU tampoco deben disparar alerta
        {"dt": "2026-11-01", "retailer": "wong", "sku_id": "u1", "contenido_total": 1000.0, "contenido_unidad_base": "g", "precio": 10.0},
        {"dt": "2026-11-10", "retailer": "wong", "sku_id": "u1", "contenido_total": 900.0, "contenido_unidad_base": "ml", "precio": 10.0},
    ]
    assert detect_shrinkflation_events(coexisting) == []

    # Reemplazo secuencial no solapado bajo el mismo GTIN: exactamente 1 transición
    sequential = [
        {"dt": "2026-11-01", "retailer": "tottus", "sku_id": "old", "gtin": "7750002", "contenido_total": 1000.0, "contenido_unidad_base": "g", "precio": 10.0},
        {"dt": "2026-11-05", "retailer": "tottus", "sku_id": "old", "gtin": "7750002", "contenido_total": 1000.0, "contenido_unidad_base": "g", "precio": 10.0},
        {"dt": "2026-11-06", "retailer": "tottus", "sku_id": "new", "gtin": "7750002", "contenido_total": 900.0, "contenido_unidad_base": "g", "precio": 10.0},
        {"dt": "2026-11-10", "retailer": "tottus", "sku_id": "new", "gtin": "7750002", "contenido_total": 900.0, "contenido_unidad_base": "g", "precio": 10.0},
    ]
    seq_alerts = detect_shrinkflation_events(sequential)
    assert len(seq_alerts) == 1
    assert seq_alerts[0]["sku_id"] == "new"
    assert seq_alerts[0]["dt_anterior"] == "2026-11-05"
    assert seq_alerts[0]["dt_actual"] == "2026-11-06"


def test_auditar_conflictos_normalizes_brands() -> None:
    """Fix 6: `auditar_conflictos` debe normalizar marcas antes de contar divergencias."""
    rows = [
        {
            "queue_id": 1,
            "retailer": "tottus",
            "sku_id": "11",
            "sku_brand": "Coca-Cola",
            "cand_brand": "cocacola",
            "gtin": "77501",
            "cand_description": "Gaseosa Coca Cola 1.5L",
        },
        {
            "queue_id": 2,
            "retailer": "plazavea",
            "sku_id": "22",
            "sku_brand": "Bell's",
            "cand_brand": "bells",
            "gtin": "77502",
            "cand_description": "Arroz Bells 1kg",
        },
    ]
    stats = summarize_conflicts(rows)
    assert stats["brand_divergences"] == 0
    rep = format_conflicts_report(rows)
    assert "divergencia_marca=0" in rep
    assert not any(line.startswith("* ") for line in rep.splitlines())
