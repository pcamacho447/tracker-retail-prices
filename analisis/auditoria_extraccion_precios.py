from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sys
from typing import Any

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from analisis.auditoria_extraccion_lib import (
    audit_bronze_vs_precios,
    build_today_review_list,
    compare_audit_snapshots,
    run_duckdb_forensics,
    write_review_list_csv,
    write_review_list_md,
)

RETAILER_PALETTE: dict[str, str] = {
    "plazavea": "#D62728",
    "metro": "#E69F00",
    "wong": "#2CA02C",
    "tottus": "#1F77B4",
}
RETAILER_ORDER = ["plazavea", "metro", "wong", "tottus"]
ROOT_CAUSES = [
    "typo_unidad_retailer",
    "bug_parser_multipack",
    "bug_parser_dosis_mg",
    "formato_pequeno_legitimo",
]


def _plot_fig01_distribucion_canal(
    db_path: Path, target_dt: str, out_path: Path
) -> None:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            """
            SELECT
                retailer,
                CASE
                    WHEN es_marketplace IS TRUE THEN 'marketplace'
                    WHEN es_marketplace IS FALSE THEN 'propio'
                    ELSE 'desconocido'
                END AS canal,
                LOG10(selling_price) AS log_p
            FROM precios
            WHERE dt = CAST(? AS DATE)
              AND selling_price IS NOT NULL
              AND selling_price > 0
            """,
            [target_dt],
        ).fetchall()
    finally:
        con.close()

    fig, axes = plt.subplots(1, 2, figsize=(12, 5), sharey=True)
    thresholds = [500.0, 1000.0, 3000.0]

    for ax, canal, title in zip(
        axes,
        ["propio", "marketplace"],
        ["Canal propio", "Marketplace"],
    ):
        for ret in RETAILER_ORDER:
            vals = [float(r[2]) for r in rows if r[0] == ret and r[1] == canal]
            if not vals:
                continue
            ax.hist(
                vals,
                bins=50,
                alpha=0.45,
                density=True,
                label=f"{ret} (n={len(vals):,})",
                color=RETAILER_PALETTE[ret],
                edgecolor="none",
            )
        for thr in thresholds:
            ax.axvline(
                math.log10(thr),
                color="#333333",
                linestyle="--",
                linewidth=1.0,
                alpha=0.8,
            )
            ax.text(
                math.log10(thr) + 0.03,
                ax.get_ylim()[1] * 0.9 if ax.get_ylim()[1] > 0 else 0.8,
                f"S/ {int(thr):,}",
                rotation=90,
                va="top",
                fontsize=8,
                color="#333333",
            )
        ax.set_title(title, fontsize=11, fontweight="bold")
        ax.set_xlabel("log10(selling_price [S/])", fontsize=10)
        ax.grid(alpha=0.25, linestyle=":")
        ax.legend(fontsize=8, frameon=False)

    axes[0].set_ylabel("Densidad", fontsize=10)
    fig.suptitle(
        f"Distribución log10(selling_price) por canal y cadena ({target_dt})",
        fontsize=12,
        fontweight="bold",
    )
    fig.tight_layout()
    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def extract_chart_series(forensics: dict[str, Any]) -> dict[str, Any]:
    """Extracts non-empty chart series from run_duckdb_forensics output."""
    pu = forensics.get("precio_unitario", {})
    by_cause_ret_list = pu.get("resumen_por_causa_retailer", [])
    counts_by_ret_cause: dict[str, dict[str, int]] = {
        ret: {cause: 0 for cause in ROOT_CAUSES}
        for ret in RETAILER_ORDER
    }
    for row in by_cause_ret_list:
        ret = row.get("retailer")
        cause = row.get("causa_code")
        if ret in counts_by_ret_cause and cause in counts_by_ret_cause[ret]:
            counts_by_ret_cause[ret][cause] += int(row.get("n_skus") or 0)

    por_medida = pu.get("sensibilidad", {}).get("por_medida_base", {})
    medida_key = "kg" if "kg" in por_medida else next(iter(por_medida), None)
    medida_stats = por_medida.get(medida_key, {}) if medida_key else {}
    before = medida_stats.get("antes", {})
    after = medida_stats.get("despues", {})

    din = forensics.get("dinamica_y_brechas", {})
    saltos_list = din.get("saltos_temporales", [])
    saltos_counter = Counter(s.get("retailer") for s in saltos_list if s.get("retailer"))
    saltos_por_cadena = {ret: int(saltos_counter.get(ret, 0)) for ret in RETAILER_ORDER}
    ofertas_30d = din.get("ofertas_30d_diario", [])

    return {
        "counts_by_ret_cause": counts_by_ret_cause,
        "medida_key": medida_key or "kg",
        "before_p95": float(before.get("p95") or 0.0),
        "before_p99": float(before.get("p99") or 0.0),
        "after_p95": float(after.get("p95") or 0.0),
        "after_p99": float(after.get("p99") or 0.0),
        "saltos_por_cadena": saltos_por_cadena,
        "ofertas_30d_diario": ofertas_30d,
    }


def _plot_fig02_causas_precio_unitario(
    forensics: dict[str, Any], out_path: Path
) -> None:
    series = extract_chart_series(forensics)
    by_ret_cause = series["counts_by_ret_cause"]

    fig, (ax_left, ax_right) = plt.subplots(1, 2, figsize=(13, 5))

    x = np.arange(len(ROOT_CAUSES))
    width = 0.18
    for idx, ret in enumerate(RETAILER_ORDER):
        counts = [int(by_ret_cause.get(ret, {}).get(c, 0)) for c in ROOT_CAUSES]
        ax_left.bar(
            x + (idx - 1.5) * width,
            counts,
            width=width,
            label=ret,
            color=RETAILER_PALETTE[ret],
        )
    ax_left.set_xticks(x)
    ax_left.set_xticklabels(
        [c.replace("_", "\n") for c in ROOT_CAUSES], fontsize=8
    )
    ax_left.set_ylabel("SKUs con precio_por_unidad_base >= S/ 500", fontsize=9)
    ax_left.set_title("Causas raíz por cadena", fontsize=11, fontweight="bold")
    ax_left.grid(axis="y", alpha=0.25, linestyle=":")
    ax_left.legend(fontsize=8, frameon=False)

    labels = ["P95", "P99"]
    before_vals = [series["before_p95"], series["before_p99"]]
    after_vals = [series["after_p95"], series["after_p99"]]

    x2 = np.arange(len(labels))
    w2 = 0.32
    ax_right.bar(
        x2 - w2 / 2, before_vals, width=w2, label="Antes de depurar", color="#7F7F7F"
    )
    ax_right.bar(
        x2 + w2 / 2, after_vals, width=w2, label="Después de depurar", color="#2CA02C"
    )
    for i, (b_v, a_v) in enumerate(zip(before_vals, after_vals)):
        ax_right.text(i - w2 / 2, b_v, f"S/ {b_v:,.1f}", ha="center", va="bottom", fontsize=8)
        ax_right.text(i + w2 / 2, a_v, f"S/ {a_v:,.1f}", ha="center", va="bottom", fontsize=8)
    ax_right.set_xticks(x2)
    ax_right.set_xticklabels(labels, fontsize=10)
    ax_right.set_ylabel(f"precio_por_unidad_base (S/{series['medida_key']})", fontsize=9)
    ax_right.set_title(
        f"Impacto en P95 / P99 ({series['medida_key']})", fontsize=11, fontweight="bold"
    )
    ax_right.grid(axis="y", alpha=0.25, linestyle=":")
    ax_right.legend(fontsize=8, frameon=False)

    fig.suptitle(
        "Anomalías de precio unitario (>= S/ 500): causas raíz y efecto en cuantiles",
        fontsize=12,
        fontweight="bold",
    )
    fig.tight_layout()
    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def _plot_fig03_al_peso_y_saltos(
    db_path: Path,
    forensics: dict[str, Any],
    target_dt: str,
    window_start: str,
    out_path: Path,
) -> None:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        al_peso_rows = con.execute(
            """
            SELECT p.retailer, CAST(pr.unit_multiplier AS DOUBLE), p.selling_price
            FROM precios p
            JOIN productos pr USING (retailer, sku_id)
            LEFT JOIN fichas f USING (retailer, sku_id)
            WHERE p.dt = CAST(? AS DATE)
              AND COALESCE(f.al_peso, false) IS TRUE
              AND p.selling_price IS NOT NULL
              AND p.selling_price > 0
              AND pr.unit_multiplier IS NOT NULL
            """,
            [target_dt],
        ).fetchall()
    finally:
        con.close()

    fig, (ax_left, ax_right) = plt.subplots(1, 2, figsize=(13, 5))

    for ret in RETAILER_ORDER:
        pts = [(float(r[1]), float(r[2])) for r in al_peso_rows if r[0] == ret]
        if not pts:
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ax_left.scatter(
            xs,
            ys,
            alpha=0.5,
            s=18,
            label=f"{ret} (n={len(pts):,})",
            color=RETAILER_PALETTE[ret],
        )
    ax_left.set_yscale("log")
    ax_left.set_xlabel("unit_multiplier", fontsize=10)
    ax_left.set_ylabel("selling_price [S/] (escala log)", fontsize=10)
    ax_left.set_title(f"Productos al_peso ({target_dt})", fontsize=11, fontweight="bold")
    ax_left.grid(alpha=0.25, linestyle=":")
    ax_left.legend(fontsize=8, frameon=False)

    series = extract_chart_series(forensics)
    saltos_por_cadena = series["saltos_por_cadena"]
    ofertas_days = len(series["ofertas_30d_diario"])
    x_ret = np.arange(len(RETAILER_ORDER))
    salto_counts = [int(saltos_por_cadena.get(r, 0)) for r in RETAILER_ORDER]
    ax_right.bar(
        x_ret,
        salto_counts,
        color=[RETAILER_PALETTE[r] for r in RETAILER_ORDER],
        alpha=0.85,
    )
    for i, cnt in enumerate(salto_counts):
        ax_right.text(i, cnt, f"{cnt:,}", ha="center", va="bottom", fontsize=8)
    ax_right.set_xticks(x_ret)
    ax_right.set_xticklabels(RETAILER_ORDER, fontsize=9)
    ax_right.set_ylabel("Saltos >= 2.0x", fontsize=10)
    ax_right.set_title(
        f"Saltos >= 2.0x ({window_start} a {target_dt} | {ofertas_days}d ofertas)",
        fontsize=11,
        fontweight="bold",
    )
    ax_right.grid(axis="y", alpha=0.25, linestyle=":")

    fig.suptitle(
        "Productos al_peso y saltos abruptos de precio",
        fontsize=12,
        fontweight="bold",
    )
    fig.tight_layout()
    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Orquestador CLI de auditoria forense de extraccion de precios."
    )
    parser.add_argument("--db", type=Path, default=Path("data/historial.duckdb"))
    parser.add_argument("--bronze-dir", type=Path, default=Path("data/bronze"))
    parser.add_argument("--target-dt", default="2026-12-01")
    parser.add_argument("--window-start", default="2026-11-26")
    parser.add_argument("--out-dir", type=Path, default=Path("docs/analisis"))
    parser.add_argument("--tag", default="", help="Sufijo opcional para no sobrescribir artefactos base.")
    parser.add_argument("--skip-review-list", action="store_true", help="Omite generar lista-revision-links CSV/MD.")
    parser.add_argument("--baseline-json", type=Path, default=None, help="JSON baseline para generar comparacion_impacto.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    assets_dir = args.out_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    tag_suffix = f"__{args.tag.strip()}" if args.tag.strip() else ""
    con = duckdb.connect(str(args.db), read_only=True)
    try:
        bronze_audit = audit_bronze_vs_precios(
            con=con,
            bronze_dt_dir=args.bronze_dir / f"dt={args.target_dt}",
            target_dt=args.target_dt,
        )
        forensics = run_duckdb_forensics(
            con=con,
            target_dt=args.target_dt,
            window_start=args.window_start,
        )
        review_rows = (
            []
            if args.skip_review_list
            else build_today_review_list(
                con=con,
                bronze_audit=bronze_audit,
                forensics=forensics,
                target_dt=args.target_dt,
            )
        )
        fichas_rule_versions = [
            str(r[0]) for r in con.execute("SELECT DISTINCT version_reglas FROM fichas ORDER BY 1").fetchall()
        ]
    finally:
        con.close()

    csv_path = assets_dir / f"lista-revision-links-{args.target_dt}{tag_suffix}.csv"
    md_path = args.out_dir / f"lista-revision-links-{args.target_dt}{tag_suffix}.md"
    if not args.skip_review_list:
        write_review_list_csv(review_rows, csv_path)
        write_review_list_md(review_rows, md_path, target_dt=args.target_dt)

    fig01_path = assets_dir / f"fig_aud01_distribucion_canal{tag_suffix}.png"
    fig02_path = assets_dir / f"fig_aud02_causas_precio_unitario{tag_suffix}.png"
    fig03_path = assets_dir / f"fig_aud03_al_peso_y_saltos{tag_suffix}.png"

    _plot_fig01_distribucion_canal(args.db, args.target_dt, fig01_path)
    _plot_fig02_causas_precio_unitario(forensics, fig02_path)
    _plot_fig03_al_peso_y_saltos(
        args.db, forensics, args.target_dt, args.window_start, fig03_path
    )

    priority_counts = dict(Counter(r.prioridad for r in review_rows))
    payload: dict[str, Any] = {
        "meta": {
            "tag": args.tag.strip() or None,
            "target_dt": args.target_dt,
            "fichas_rule_versions": fichas_rule_versions,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        },
        "target_dt": args.target_dt,
        "window_start": args.window_start,
        "bronze_vs_precios": bronze_audit,
        "duckdb_forensics": forensics,
        "review_list_summary": {
            "total_links": len(review_rows),
            "por_prioridad": priority_counts,
            "csv_path": csv_path.name if not args.skip_review_list else None,
            "md_path": md_path.name if not args.skip_review_list else None,
        },
    }
    json_path = assets_dir / f"auditoria_extraccion_{args.target_dt}{tag_suffix}.json"
    json_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )

    if args.baseline_json is not None and args.baseline_json.exists():
        b_bytes = args.baseline_json.read_bytes()
        b_sha = hashlib.sha256(b_bytes).hexdigest()
        b_payload = json.loads(b_bytes.decode("utf-8"))
        con_cmp = duckdb.connect(str(args.db), read_only=True)
        try:
            cmp_payload = compare_audit_snapshots(
                b_payload,
                payload,
                con=con_cmp,
                target_dt=args.target_dt,
                baseline_sha256=b_sha,
            )
        finally:
            con_cmp.close()
        cmp_path = assets_dir / f"comparacion_impacto_{args.target_dt}{tag_suffix}.json"
        cmp_path.write_text(
            json.dumps(cmp_payload, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )

    print("=== Auditoria de extraccion de precios ===")
    print(f"Fecha objetivo: {args.target_dt} (ventana desde {args.window_start})")
    total_disc = int(bronze_audit.get("payload_vs_bronze_mismatches", 0)) + int(
        bronze_audit.get("bronze_vs_precios_mismatches", 0)
    )
    print(
        f"Bronze auditado: {bronze_audit.get('total_audited', 0):,} filas | "
        f"Discrepancias: {total_disc:,}"
    )
    pu_causes = forensics.get("precio_unitario", {}).get("por_causa", {})
    print(f"Causas raiz precio_unitario >= S/ 500: {pu_causes}")
    if not args.skip_review_list:
        print(
            f"Links exportados: {len(review_rows)} "
            f"(por prioridad: {priority_counts}) -> {md_path} y {csv_path}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
