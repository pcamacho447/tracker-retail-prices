"""Generador dominical de reporte HTML estático e interactivo ($0/mes)."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path
from string import Template
import sys
from typing import Any

import duckdb

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.analisis.canasta_ponderada import comparar_canasta_lider_vs_propia
from scripts.analisis.shrinkflation import detect_shrinkflation_from_duckdb
DEFAULT_TEMPLATE = REPO_ROOT / "config" / "analisis" / "template_reporte.html"
DEFAULT_DB = REPO_ROOT / "data" / "historial.duckdb"
LIMA_TZ = timezone(timedelta(hours=-5))


def _render_canasta_svg(canasta_rows: list[dict[str, Any]]) -> str:
    """Genera gráfico SVG vectorial ligero sin dependencias externas."""
    if not canasta_rows:
        return "<p class='meta'>Sin datos suficientes de canasta equivalente.</p>"
    width = 680
    bar_h = 22
    gap = 18
    height = 36 + len(canasta_rows) * (bar_h * 2 + gap)
    max_val = max(max(float(r["costo_lider"]), float(r["costo_propia"]), 1.0) for r in canasta_rows)
    scale = 420.0 / max_val
    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}" role="img" aria-label="Canasta Líder vs Marca Propia">']
    y = 20
    for r in canasta_rows:
        ret = escape(str(r["retailer"]))
        c_lid = float(r["costo_lider"])
        c_mp = float(r["costo_propia"])
        w_lid = max(4.0, c_lid * scale)
        w_mp = max(4.0, c_mp * scale)
        parts.append(f'<text x="8" y="{y + 16}" font-size="13" font-weight="600">{ret}</text>')
        parts.append(f'<rect x="110" y="{y}" width="{w_lid:.1f}" height="{bar_h}" rx="4" fill="#64748b" />')
        parts.append(f'<text x="{118 + w_lid:.1f}" y="{y + 16}" font-size="12">Líder S/ {c_lid:.2f}</text>')
        parts.append(f'<rect x="110" y="{y + bar_h + 4}" width="{w_mp:.1f}" height="{bar_h}" rx="4" fill="#0f766e" />')
        ahorro = float(r["ahorro_pct"])
        ahorro_str = f"-{ahorro:.1f}%" if ahorro >= 0 else f"+{abs(ahorro):.1f}%"
        parts.append(f'<text x="{118 + w_mp:.1f}" y="{y + bar_h + 20}" font-size="12">Propia S/ {c_mp:.2f} ({ahorro_str})</text>')
        y += bar_h * 2 + gap
    parts.append("</svg>")
    return "\n".join(parts)


def _collect_mock_data() -> dict[str, Any]:
    return {
        "report_date": "2026-11-26",
        "canasta": [
            {"retailer": "plazavea", "n_tipos_comparados": 18, "costo_lider": 510.4, "costo_propia": 401.2, "ahorro_pct": 21.4},
            {"retailer": "tottus", "n_tipos_comparados": 17, "costo_lider": 506.0, "costo_propia": 387.6, "ahorro_pct": 23.4},
            {"retailer": "metro", "n_tipos_comparados": 19, "costo_lider": 528.2, "costo_propia": 462.1, "ahorro_pct": 12.5},
            {"retailer": "wong", "n_tipos_comparados": 16, "costo_lider": 534.0, "costo_propia": 478.4, "ahorro_pct": 10.4},
        ],
        "mismo_producto": [
            {"descripcion": "Cava Gran Reserva 750ml", "marca": "juvecamps", "n_tiendas": 2, "precio_min": 104.9, "precio_max": 299.9, "brecha_pct": 185.9},
            {"descripcion": "Vinagre Balsámico 250ml", "marca": "carbonell", "n_tiendas": 3, "precio_min": 6.5, "precio_max": 13.9, "brecha_pct": 113.8},
        ],
        "descuentos": [
            {"dt": "2026-11-26", "retailer": "metro", "sku_id": "demo_1", "list_price": 15.0, "selling_price": 11.0, "list_inflado": 50.0, "vs_med": 10.0},
        ],
        "shrinkflation": [
            {"retailer": "plazavea", "sku_id": "demo_arroz", "raw_name": "Arroz Demo", "contenido_anterior": 1000.0, "contenido_actual": 900.0, "delta_contenido_pct": -10.0, "alza_precio_unitario_pct": 11.1},
        ],
        "mismo_producto_total": 8385,
        "descuentos_total": 1,
        "shrinkflation_total": 1,
    }


def _collect_duckdb_data(db_path: Path, days: int) -> dict[str, Any]:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        tables = {str(r[0]) for r in con.execute("SHOW TABLES").fetchall()}
        max_dt_row = con.execute("SELECT MAX(dt) FROM precios").fetchone() if "precios" in tables else None
        max_dt = max_dt_row[0] if max_dt_row and max_dt_row[0] is not None else datetime.now(LIMA_TZ).date()
        cutoff = max_dt - timedelta(days=max(1, days) - 1)

        canasta = comparar_canasta_lider_vs_propia(con, dt=max_dt) if "equivalentes" in tables else []

        mp_rows = []
        mp_total = 0
        if "mismo_producto" in tables:
            mp_total = int(
                con.execute("SELECT COUNT(*) FROM mismo_producto WHERE dt = ?", [max_dt]).fetchone()[0] or 0
            )
            for r in con.execute(
                """
                SELECT descripcion_canonica, marca_norm, n_tiendas, precio_min, precio_max, brecha_pct
                FROM mismo_producto
                WHERE dt = ?
                ORDER BY brecha_pct DESC NULLS LAST
                LIMIT 20
                """,
                [max_dt],
            ).fetchall():
                mp_rows.append(
                    {
                        "descripcion": r[0] or "—",
                        "marca": r[1] or "—",
                        "n_tiendas": int(r[2] or 0),
                        "precio_min": float(r[3] or 0.0),
                        "precio_max": float(r[4] or 0.0),
                        "brecha_pct": float(r[5] or 0.0),
                    }
                )

        desc_rows = []
        desc_total = 0
        if "auditoria_ofertas_30d" in tables:
            desc_total = int(
                con.execute(
                    "SELECT COUNT(*) FROM auditoria_ofertas_30d WHERE es_descuento_ficticio AND dt >= ?",
                    [cutoff],
                ).fetchone()[0]
                or 0
            )
            for r in con.execute(
                """
                SELECT dt, retailer, sku_id, list_price, selling_price, list_price_inflado_pct, selling_vs_mediana_30d_pct
                FROM auditoria_ofertas_30d
                WHERE es_descuento_ficticio AND dt >= ?
                ORDER BY dt DESC, coalesce(list_price_inflado_pct, 0) DESC
                LIMIT 30
                """,
                [cutoff],
            ).fetchall():
                desc_rows.append(
                    {
                        "dt": str(r[0]),
                        "retailer": r[1],
                        "sku_id": r[2],
                        "list_price": float(r[3] or 0.0),
                        "selling_price": float(r[4] or 0.0),
                        "list_inflado": float(r[5] or 0.0) if r[5] is not None else 0.0,
                        "vs_med": float(r[6] or 0.0) if r[6] is not None else 0.0,
                    }
                )

        all_shrink = detect_shrinkflation_from_duckdb(con)
        shrinkflation_total = len(all_shrink)
        shrink = all_shrink[:30]
        return {
            "report_date": str(max_dt),
            "canasta": canasta,
            "mismo_producto": mp_rows,
            "descuentos": desc_rows,
            "shrinkflation": shrink,
            "mismo_producto_total": mp_total,
            "descuentos_total": desc_total,
            "shrinkflation_total": shrinkflation_total,
        }
    finally:
        con.close()


def generate_weekly_report(
    *,
    output_path: Path | None = None,
    days: int = 7,
    db_path: Path = DEFAULT_DB,
    template_path: Path = DEFAULT_TEMPLATE,
    mock_data: bool = False,
) -> Path:
    """Compila el reporte HTML semanal autocontenido sin scripts externos."""
    data = _collect_mock_data() if mock_data else _collect_duckdb_data(Path(db_path), days=days)
    rep_dt = data["report_date"]
    out = Path(output_path) if output_path is not None else REPO_ROOT / "data" / "reports" / f"reporte_semanal_{rep_dt}.html"
    out.parent.mkdir(parents=True, exist_ok=True)

    canasta = data["canasta"]
    avg_ahorro = (
        f"{sum(float(r['ahorro_pct']) for r in canasta) / len(canasta):.1f}%"
        if canasta
        else "—"
    )

    rows_canasta = "".join(
        f"<tr><td>{escape(str(r['retailer']))}</td><td class='num'>{int(r['n_tipos_comparados'])}</td>"
        f"<td class='num'>{float(r['costo_lider']):.2f}</td><td class='num'>{float(r['costo_propia']):.2f}</td>"
        f"<td class='num'>{float(r['ahorro_pct']):.1f}%</td></tr>"
        for r in canasta
    ) or "<tr><td colspan='5'>Sin observaciones.</td></tr>"

    rows_mp = "".join(
        f"<tr><td>{escape(str(r['descripcion']))}</td><td>{escape(str(r['marca']))}</td>"
        f"<td class='num'>{int(r['n_tiendas'])}</td><td class='num'>{float(r['precio_min']):.2f}</td>"
        f"<td class='num'>{float(r['precio_max']):.2f}</td><td class='num'>{float(r['brecha_pct']):.1f}%</td></tr>"
        for r in data["mismo_producto"]
    ) or "<tr><td colspan='6'>Sin observaciones.</td></tr>"

    rows_desc = "".join(
        f"<tr><td>{escape(str(r['dt']))}</td><td>{escape(str(r['retailer']))}</td><td>{escape(str(r['sku_id']))}</td>"
        f"<td class='num'>{float(r['list_price']):.2f}</td><td class='num'>{float(r['selling_price']):.2f}</td>"
        f"<td class='num badge-warn'>+{float(r['list_inflado']):.1f}%</td><td class='num'>+{float(r['vs_med']):.1f}%</td></tr>"
        for r in data["descuentos"]
    ) or "<tr><td colspan='7'>Sin descuentos ficticios detectados.</td></tr>"

    rows_shrink = "".join(
        f"<tr><td>{escape(str(r.get('retailer') or '—'))}</td>"
        f"<td>{escape(str(r.get('raw_name') or r.get('sku_id') or '—'))}</td>"
        f"<td class='num'>{float(r['contenido_anterior']):.1f}</td><td class='num'>{float(r['contenido_actual']):.1f}</td>"
        f"<td class='num badge-danger'>{float(r['delta_contenido_pct']):.1f}%</td>"
        f"<td class='num badge-danger'>+{float(r['alza_precio_unitario_pct']):.1f}%</td></tr>"
        for r in data["shrinkflation"]
    ) or "<tr><td colspan='6'>Sin alertas de shrinkflation detectadas.</td></tr>"

    tmpl = Template(Path(template_path).read_text(encoding="utf-8"))
    html_out = tmpl.safe_substitute(
        report_date=escape(str(rep_dt)),
        days=int(days),
        kpi_mismo_producto=f"{int(data['mismo_producto_total']):,}",
        kpi_ahorro_mp=avg_ahorro,
        kpi_descuentos_ficticios=str(data.get("descuentos_total", len(data["descuentos"]))),
        kpi_shrinkflation=str(data.get("shrinkflation_total", len(data["shrinkflation"]))),
        svg_canasta=_render_canasta_svg(canasta),
        rows_canasta=rows_canasta,
        rows_mismo_producto=rows_mp,
        rows_descuentos=rows_desc,
        rows_shrinkflation=rows_shrink,
    )
    out.write_text(html_out, encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Genera el reporte semanal HTML estático ($0/mes).")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="Ruta a historial.duckdb")
    parser.add_argument("--output", type=Path, default=None, help="Archivo HTML de salida")
    parser.add_argument("--days", type=int, default=7, help="Ventana de días (default: 7)")
    parser.add_argument("--mock", action="store_true", help="Usar datos simulados")
    args = parser.parse_args(argv)

    out = generate_weekly_report(
        output_path=args.output,
        days=args.days,
        db_path=args.db,
        mock_data=args.mock,
    )
    print(f"Reporte semanal generado: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
