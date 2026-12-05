"""Auditoría estadística robusta de outliers internos en grupos equivalentes."""

from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

import duckdb


def analyze_group_outliers(
    rows: list[dict[str, Any]],
    *,
    mad_floor: float = 0.05,
    min_group_size: int = 4,
) -> dict[str, Any]:
    """Detecta outliers en escala log10(pu) con piso MAD_eff, separando grupos vs SKUs."""
    by_group: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        pu = r.get("precio_por_unidad_base")
        if pu is None or float(pu) <= 0:
            continue
        by_group[str(r["group_code"])].append(r)

    group_reports: list[dict[str, Any]] = []
    outlier_skus: list[dict[str, Any]] = []
    groups_with_outliers: set[str] = set()

    for gcode, items in sorted(by_group.items()):
        if len(items) < min_group_size:
            continue
        pus = sorted(float(x["precio_por_unidad_base"]) for x in items)
        logs = [math.log10(p) for p in pus]
        med_log = statistics.median(logs)
        med_pu = 10.0 ** med_log
        abs_devs = [abs(x - med_log) for x in logs]
        mad = statistics.median(abs_devs)
        mad_eff = max(mad, mad_floor)

        p10 = pus[max(0, int(0.10 * (len(pus) - 1)))]
        p90 = pus[min(len(pus) - 1, int(0.90 * (len(pus) - 1)))]
        disp_p90_p10 = p90 / p10 if p10 > 0 else 1.0

        g_outliers = 0
        for it in items:
            pu = float(it["precio_por_unidad_base"])
            ratio = pu / med_pu if med_pu > 0 else 1.0
            z_rob = 0.6745 * (math.log10(pu) - med_log) / mad_eff
            severity: str | None = None
            if abs(z_rob) > 4.5 and (ratio >= 4.0 or ratio <= 0.25):
                severity = "CRITICAL"
            elif abs(z_rob) > 3.5 and (ratio >= 2.5 or ratio <= 0.40):
                severity = "INFO" if (bool(it.get("es_marca_propia")) and ratio >= 0.35 and ratio < 1.0) else "WARNING"

            if severity in ("CRITICAL", "WARNING"):
                g_outliers += 1
                groups_with_outliers.add(gcode)
                outlier_skus.append({
                    "group_code": gcode,
                    "retailer": it.get("retailer"),
                    "sku_id": it.get("sku_id"),
                    "raw_name": it.get("raw_name"),
                    "pu": round(pu, 4),
                    "med_pu": round(med_pu, 4),
                    "ratio_vs_med": round(ratio, 3),
                    "z_rob": round(z_rob, 3),
                    "severity": severity,
                })

        if g_outliers > 0 or disp_p90_p10 > 3.5:
            group_reports.append({
                "group_code": gcode,
                "n_skus": len(items),
                "med_pu": round(med_pu, 4),
                "disp_p90_p10": round(disp_p90_p10, 3),
                "n_outliers": g_outliers,
            })

    return {
        "n_groups_evaluated": len([g for g, it in by_group.items() if len(it) >= min_group_size]),
        "n_grupos_con_outliers": len(groups_with_outliers),
        "n_skus_outlier": len(outlier_skus),
        "n_critical": sum(1 for o in outlier_skus if o["severity"] == "CRITICAL"),
        "n_warning": sum(1 for o in outlier_skus if o["severity"] == "WARNING"),
        "n_high_dispersion_groups": sum(1 for g in group_reports if g["disp_p90_p10"] > 3.5),
        "groups": sorted(group_reports, key=lambda g: (-g["n_outliers"], -g["disp_p90_p10"])),
        "outliers": sorted(outlier_skus, key=lambda o: (0 if o["severity"] == "CRITICAL" else 1, -abs(o["z_rob"]))),
    }


def audit_equivalentes_duckdb(repo: Path, *, dt: str | None = None) -> dict[str, Any]:
    db_path = Path(repo) / "data" / "historial.duckdb"
    if not db_path.exists():
        raise FileNotFoundError(f"No existe {db_path}")
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        dt_clause = f"dt = DATE '{dt}'" if dt else "dt = (SELECT MAX(dt) FROM equivalentes)"
        rows = con.sql(
            f"""
            SELECT group_code, retailer, sku_id, descripcion_canonica AS raw_name,
                   precio_por_unidad_base, false AS es_marca_propia
            FROM equivalentes
            WHERE {dt_clause} AND precio_por_unidad_base > 0
            """
        ).fetchall()
    finally:
        con.close()

    dict_rows = [
        {
            "group_code": r[0],
            "retailer": r[1],
            "sku_id": r[2],
            "raw_name": r[3],
            "precio_por_unidad_base": float(r[4]),
            "es_marca_propia": bool(r[5]),
        }
        for r in rows
    ]
    return analyze_group_outliers(dict_rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Auditoría estadística de outliers en equivalentes.")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--dt", default=None)
    args = parser.parse_args(argv)

    res = audit_equivalentes_duckdb(Path(args.repo).resolve(), dt=args.dt)
    summary = {k: v for k, v in res.items() if k not in ("groups", "outliers")}
    summary["top_groups"] = res["groups"][:15]
    summary["top_outliers"] = res["outliers"][:25]
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
