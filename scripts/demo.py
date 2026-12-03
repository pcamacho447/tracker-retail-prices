#!/usr/bin/env python3
"""Construye un Gold Lakehouse DuckDB temporal desde fixtures y genera el reporte HTML offline."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys
from typing import Any

import polars as pl

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.historial import open_history  # noqa: E402
from scripts.matching.equivalentes import classify_trade_item, load_comparison_rules  # noqa: E402
from scripts.matching.identidad import det_uuid  # noqa: E402
from scripts.reporte_semanal import generate_weekly_report  # noqa: E402

DEFAULT_FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures" / "demo_gold"
DEFAULT_WORK_DIR = REPO_ROOT / "data" / "demo"


def _build_demo_identity_tables(stage_repo: Path) -> None:
    """Deriva tablas de identidad y grupos equivalentes sin PostgreSQL para la demo."""
    prod_path = stage_repo / "data" / "tablas" / "productos" / "demo_2026-11_2026-12.parquet"
    fichas_path = stage_repo / "data" / "tablas" / "fichas" / "fichas.parquet"

    prods_df = pl.read_parquet(prod_path)
    fichas_df = pl.read_parquet(fichas_path)
    joined = prods_df.join(fichas_df, on=["retailer", "sku_id"], how="left")

    comp_rules = load_comparison_rules()

    trade_items: dict[str, dict[str, Any]] = {}
    bridges: list[dict[str, Any]] = []
    comp_groups: dict[str, dict[str, Any]] = {}
    bridge_cg: list[dict[str, Any]] = []
    seen_bcg: set[tuple[str, str]] = set()

    for idx, row in enumerate(joined.to_dicts(), start=1):
        gtin = row.get("gtin")
        retailer = str(row["retailer"])
        sku_id = str(row["sku_id"])
        seed = f"gtin:{gtin}" if gtin else f"sku:{retailer}:{sku_id}"
        ti_id = det_uuid(seed)

        if ti_id not in trade_items:
            ti_rec: dict[str, Any] = {
                "trade_item_id": ti_id,
                "brand": row.get("marca_norm"),
                "marca_madre": row.get("marca_madre"),
                "commercial_description": str(row.get("raw_name") or sku_id),
                "pack_units": int(row["unidades"]) if row.get("unidades") is not None else 1,
                "presentation": row.get("envase"),
                "product_type": row.get("orig_tipo_producto") or str(row.get("category_path") or ""),
                "variant": None,
                "estado": "confirmado",
                "rule_version": "demo-v0.2.0",
                "exact_key": seed,
                "combo": bool(row.get("combo") or False),
                "al_peso": bool(row.get("al_peso") or False),
                "contenido_total": float(row["contenido_total"]) if row.get("contenido_total") is not None else None,
                "contenido_unidad_base": row.get("contenido_unidad_base"),
                "core_key": str(row.get("raw_name") or "").lower(),
            }
            trade_items[ti_id] = ti_rec

            cg_match = classify_trade_item(ti_rec, comp_rules)
            if cg_match is not None:
                cg_id = cg_match["comparison_group_id"]
                if cg_id not in comp_groups:
                    comp_groups[cg_id] = {
                        "comparison_group_id": cg_id,
                        "group_code": cg_match["group_code"],
                        "category_id": cg_match["category_id"],
                        "comparison_unit": cg_match["comparison_unit"],
                        "comparability_rule": json.dumps(cg_match["comparability_rule"], ensure_ascii=False),
                        "group_description": cg_match["group_description"],
                    }
                pair = (ti_id, cg_id)
                if pair not in seen_bcg:
                    seen_bcg.add(pair)
                    bridge_cg.append(
                        {
                            "trade_item_id": ti_id,
                            "comparison_group_id": cg_id,
                            "rule_version": comp_rules.version,
                        }
                    )

        bridges.append(
            {
                "bridge_id": idx,
                "retailer": retailer,
                "market_id": "PE-LIM",
                "sku_id": sku_id,
                "trade_item_id": ti_id,
                "match_method": "N1" if gtin else "N2",
                "confidence_score": 1.0,
                "match_status": "matched",
                "rule_version": "demo-v0.2.0",
                "decision_id": det_uuid(f"dec:{retailer}:{sku_id}"),
                "sku_fingerprint": str(row.get("huella") or ""),
                "is_store_duplicate": False,
                "valid_from": "2026-11-16T00:00:00-05:00",
            }
        )

    id_dir = stage_repo / "data" / "tablas" / "identidad"
    id_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(list(trade_items.values())).write_parquet(id_dir / "dim_trade_item.parquet")
    pl.DataFrame(bridges).write_parquet(id_dir / "bridge_sku_trade_item_vigente.parquet")
    pl.DataFrame(list(comp_groups.values())).write_parquet(id_dir / "dim_comparison_group.parquet")
    pl.DataFrame(bridge_cg).write_parquet(id_dir / "bridge_trade_item_comparison_group.parquet")


def run_demo(
    *,
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR,
    work_dir: Path = DEFAULT_WORK_DIR,
    output_path: Path | None = None,
    days: int = 7,
) -> dict[str, Path]:
    """Ejecuta el pipeline Gold + Reporte Semanal sobre fixtures livianos sin red ni PostgreSQL."""
    fixtures_dir = Path(fixtures_dir)
    work_dir = Path(work_dir)
    stage_repo = work_dir / "_stage"
    if stage_repo.exists():
        shutil.rmtree(stage_repo)

    (stage_repo / "data" / "tablas" / "precios").mkdir(parents=True, exist_ok=True)
    (stage_repo / "data" / "tablas" / "productos").mkdir(parents=True, exist_ok=True)
    (stage_repo / "data" / "tablas" / "fichas").mkdir(parents=True, exist_ok=True)
    (stage_repo / "data" / "reports").mkdir(parents=True, exist_ok=True)

    shutil.copy2(fixtures_dir / "precios.parquet", stage_repo / "data" / "tablas" / "precios" / "dt=demo.parquet")
    shutil.copy2(
        fixtures_dir / "productos.parquet",
        stage_repo / "data" / "tablas" / "productos" / "demo_2026-11_2026-12.parquet",
    )
    shutil.copy2(fixtures_dir / "fichas.parquet", stage_repo / "data" / "tablas" / "fichas" / "fichas.parquet")
    shutil.copy2(
        fixtures_dir / "kpis_diarios.parquet",
        stage_repo / "data" / "reports" / "kpis_diarios.parquet",
    )

    _build_demo_identity_tables(stage_repo)

    db_built, rejected = open_history(stage_repo)
    if rejected or db_built is None:
        raise RuntimeError(f"Error al construir DuckDB demo: db={db_built}, rejected={rejected}")

    out_html = Path(output_path) if output_path is not None else work_dir / "reporte_semanal_demo.html"
    generate_weekly_report(output_path=out_html, days=days, db_path=db_built, mock_data=False)
    return {"db_path": db_built, "html_path": out_html}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Demo offline (<30s) de capa Gold y reporte semanal HTML.")
    parser.add_argument("--fixtures-dir", type=Path, default=DEFAULT_FIXTURES_DIR)
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--output", type=Path, default=None, help="Archivo HTML de salida")
    parser.add_argument("--days", type=int, default=7, help="Ventana de días para el reporte")
    args = parser.parse_args(argv)

    res = run_demo(
        fixtures_dir=args.fixtures_dir,
        work_dir=args.work_dir,
        output_path=args.output,
        days=args.days,
    )
    print(f"Demo DuckDB: {res['db_path']}")
    print(f"Demo HTML:   {res['html_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
