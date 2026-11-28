"""Generador dominical de reporte HTML estático e interactivo ($0/mes)."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from string import Template
import sys
from typing import Any

import duckdb

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.analisis.canasta_ponderada import comparar_canasta_lider_vs_propia  # noqa: E402
from scripts.analisis.segmentacion_campana import classify_calendar_event  # noqa: E402
from scripts.analisis.shrinkflation import detect_shrinkflation_from_duckdb  # noqa: E402
DEFAULT_TEMPLATE = REPO_ROOT / "config" / "analisis" / "template_reporte.html"
DEFAULT_DB = REPO_ROOT / "data" / "historial.duckdb"
LIMA_TZ = timezone(timedelta(hours=-5))


def _safe_http_url(url: str | None) -> str | None:
    if not url or not isinstance(url, str):
        return None
    u = url.strip()
    if u.startswith(("https://", "http://")):
        return u
    return None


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
            {
                "dt": "2026-11-26",
                "retailer": "metro",
                "sku_id": "demo_1",
                "raw_name": "Aceite Demo 1L",
                "brand": "DemoBrand",
                "product_url": "https://www.metro.pe/aceite-demo/p",
                "list_price": 15.0,
                "selling_price": 11.0,
                "list_inflado": 50.0,
                "vs_med": 10.0,
            },
        ],
        "shrinkflation": [
            {"retailer": "plazavea", "sku_id": "demo_arroz", "raw_name": "Arroz Demo", "contenido_anterior": 1000.0, "contenido_actual": 900.0, "delta_contenido_pct": -10.0, "alza_precio_unitario_pct": 11.1},
        ],
        "sla_rows": [
            {"retailer": "plazavea", "corridas": 7, "limpias_pct": 85.7, "duracion_min": 11.2, "cobertura_pct": 99.4, "http_err_pct": 0.2},
            {"retailer": "metro", "corridas": 7, "limpias_pct": 100.0, "duracion_min": 3.1, "cobertura_pct": 99.9, "http_err_pct": 0.0},
        ],
        "sla_global_pct": 92.9,
        "campaign": classify_calendar_event("2026-11-26"),
        "promos": [
            {"retailer": "metro", "raw_name": "Leche Demo 1L", "product_url": "https://www.metro.pe/leche-demo/p", "promo_tipo": "2x1", "promo_unidades": 2, "selling_price": 10.0, "precio_efectivo_promo": 5.0, "ahorro_pct": 50.0},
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
            mp_cols = {str(r[0]) for r in con.execute("DESCRIBE mismo_producto").fetchall()}
            mp_desc_expr = "descripcion_canonica" if "descripcion_canonica" in mp_cols else "NULL AS descripcion_canonica"
            mp_marca_expr = "marca_norm" if "marca_norm" in mp_cols else "NULL AS marca_norm"
            mp_cnt_row = con.execute("SELECT COUNT(*) FROM mismo_producto WHERE dt = ?", [max_dt]).fetchone()
            mp_total = int(mp_cnt_row[0]) if mp_cnt_row and mp_cnt_row[0] is not None else 0
            for r in con.execute(
                f"""
                SELECT {mp_desc_expr}, {mp_marca_expr}, n_tiendas, precio_min, precio_max, brecha_pct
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
        has_productos = "productos" in tables
        prod_cols = (
            {str(r[0]) for r in con.execute("DESCRIBE productos").fetchall()}
            if has_productos
            else set()
        )
        p_raw_expr = "p.raw_name" if "raw_name" in prod_cols else "NULL AS raw_name"
        p_brand_expr = "p.brand" if "brand" in prod_cols else "NULL AS brand"
        p_url_expr = "p.product_url" if "product_url" in prod_cols else "NULL AS product_url"
        if "auditoria_ofertas_30d" in tables:
            desc_cnt_row = con.execute(
                "SELECT COUNT(*) FROM auditoria_ofertas_30d WHERE es_descuento_ficticio AND dt >= ?",
                [cutoff],
            ).fetchone()
            desc_total = int(desc_cnt_row[0]) if desc_cnt_row and desc_cnt_row[0] is not None else 0
            if has_productos:
                desc_sql = f"""
                    SELECT a.dt, a.retailer, a.sku_id, {p_raw_expr}, {p_brand_expr}, {p_url_expr},
                           a.list_price, a.selling_price, a.list_price_inflado_pct, a.selling_vs_mediana_30d_pct
                    FROM auditoria_ofertas_30d a
                    LEFT JOIN productos p USING (retailer, sku_id)
                    WHERE a.es_descuento_ficticio AND a.dt >= ?
                    ORDER BY a.dt DESC, coalesce(a.list_price_inflado_pct, 0) DESC
                    LIMIT 30
                """
            else:
                desc_sql = """
                    SELECT dt, retailer, sku_id, NULL AS raw_name, NULL AS brand, NULL AS product_url,
                           list_price, selling_price, list_price_inflado_pct, selling_vs_mediana_30d_pct
                    FROM auditoria_ofertas_30d
                    WHERE es_descuento_ficticio AND dt >= ?
                    ORDER BY dt DESC, coalesce(list_price_inflado_pct, 0) DESC
                    LIMIT 30
                """
            for r in con.execute(desc_sql, [cutoff]).fetchall():
                desc_rows.append(
                    {
                        "dt": str(r[0]),
                        "retailer": r[1],
                        "sku_id": r[2],
                        "raw_name": r[3] or r[2],
                        "brand": r[4] or "—",
                        "product_url": _safe_http_url(r[5]),
                        "list_price": float(r[6] or 0.0),
                        "selling_price": float(r[7] or 0.0),
                        "list_inflado": float(r[8] or 0.0) if r[8] is not None else 0.0,
                        "vs_med": float(r[9] or 0.0) if r[9] is not None else 0.0,
                    }
                )

        sla_rows = []
        sla_global_pct: float | None = None
        if "kpis_diarios" in tables:
            sla_q = con.execute(
                """
                SELECT
                    retailer,
                    count(*) AS corridas,
                    ROUND(100.0 * avg(CASE WHEN run_clean THEN 1.0 ELSE 0.0 END), 1) AS limpias_pct,
                    ROUND(avg(duration_secs) / 60.0, 2) AS duracion_min,
                    ROUND(avg(coverage_rate) * 100.0, 2) AS cobertura_pct,
                    ROUND(avg(http_error_rate) * 100.0, 3) AS http_err_pct
                FROM kpis_diarios
                WHERE dt >= ?
                GROUP BY retailer
                ORDER BY limpias_pct DESC, retailer
                """,
                [cutoff],
            ).fetchall()
            for r in sla_q:
                sla_rows.append(
                    {
                        "retailer": r[0],
                        "corridas": int(r[1] or 0),
                        "limpias_pct": float(r[2] or 0.0),
                        "duracion_min": float(r[3] or 0.0),
                        "cobertura_pct": float(r[4] or 0.0),
                        "http_err_pct": float(r[5] or 0.0),
                    }
                )
            tot_sla = con.execute(
                "SELECT ROUND(100.0 * avg(CASE WHEN run_clean THEN 1.0 ELSE 0.0 END), 1) FROM kpis_diarios WHERE dt >= ?",
                [cutoff],
            ).fetchone()
            if tot_sla and tot_sla[0] is not None:
                sla_global_pct = float(tot_sla[0])

        promo_rows = []
        if "precio_unitario" in tables:
            pu_cols = {str(r[0]) for r in con.execute("DESCRIBE precio_unitario").fetchall()}
            if {"promo_tipo", "promo_unidades", "precio_efectivo_promo"}.issubset(pu_cols):
                mkt_clause = "AND NOT COALESCE(pu.es_marketplace, false)" if "es_marketplace" in pu_cols else ""
                if has_productos:
                    promo_name_expr = "coalesce(p.raw_name, pu.sku_id) AS raw_name" if "raw_name" in prod_cols else "pu.sku_id AS raw_name"
                    promo_sql = f"""
                        SELECT pu.retailer, {promo_name_expr}, {p_url_expr},
                               pu.promo_tipo, pu.promo_unidades, pu.selling_price, pu.precio_efectivo_promo,
                               ROUND((pu.selling_price - pu.precio_efectivo_promo) / NULLIF(pu.selling_price, 0) * 100.0, 1) AS ahorro_pct
                        FROM precio_unitario pu
                        LEFT JOIN productos p USING (retailer, sku_id)
                        WHERE pu.dt = ?
                          AND pu.precio_efectivo_promo IS NOT NULL
                          AND pu.selling_price > pu.precio_efectivo_promo
                          {mkt_clause}
                        ORDER BY ahorro_pct DESC, pu.selling_price DESC
                        LIMIT 20
                    """
                else:
                    promo_sql = f"""
                        SELECT pu.retailer, pu.sku_id AS raw_name, NULL AS product_url,
                               pu.promo_tipo, pu.promo_unidades, pu.selling_price, pu.precio_efectivo_promo,
                               ROUND((pu.selling_price - pu.precio_efectivo_promo) / NULLIF(pu.selling_price, 0) * 100.0, 1) AS ahorro_pct
                        FROM precio_unitario pu
                        WHERE pu.dt = ?
                          AND pu.precio_efectivo_promo IS NOT NULL
                          AND pu.selling_price > pu.precio_efectivo_promo
                          {mkt_clause}
                        ORDER BY ahorro_pct DESC, pu.selling_price DESC
                        LIMIT 20
                    """
                for r in con.execute(promo_sql, [max_dt]).fetchall():
                    promo_rows.append(
                        {
                            "retailer": r[0],
                            "raw_name": r[1] or "—",
                            "product_url": _safe_http_url(r[2]),
                            "promo_tipo": r[3],
                            "promo_unidades": int(r[4] or 0),
                            "selling_price": float(r[5] or 0.0),
                            "precio_efectivo_promo": float(r[6] or 0.0),
                            "ahorro_pct": float(r[7] or 0.0),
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
            "sla_rows": sla_rows,
            "sla_global_pct": sla_global_pct,
            "campaign": classify_calendar_event(max_dt),
            "promos": promo_rows,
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

    def _prod_cell(name: str, url: str | None) -> str:
        safe_name = escape(name)
        safe_url = _safe_http_url(url)
        if safe_url:
            return f"<a class='prod-link' href=\"{escape(safe_url, quote=True)}\" target=\"_blank\" rel=\"noopener noreferrer\">{safe_name}</a>"
        return safe_name

    rows_desc = "".join(
        f"<tr><td>{escape(str(r['dt']))}</td><td>{escape(str(r['retailer']))}</td>"
        f"<td>{_prod_cell(str(r.get('raw_name') or r['sku_id']), r.get('product_url'))}</td>"
        f"<td>{escape(str(r.get('brand') or '—'))}</td>"
        f"<td class='num'>{float(r['list_price']):.2f}</td><td class='num'>{float(r['selling_price']):.2f}</td>"
        f"<td class='num badge-warn'>+{float(r['list_inflado']):.1f}%</td><td class='num'>+{float(r['vs_med']):.1f}%</td></tr>"
        for r in data["descuentos"]
    ) or "<tr><td colspan='8'>Sin descuentos ficticios detectados.</td></tr>"

    rows_sla = "".join(
        f"<tr><td>{escape(str(r['retailer']))}</td><td class='num'>{int(r['corridas'])}</td>"
        f"<td class='num badge-ok'>{float(r['limpias_pct']):.1f}%</td><td class='num'>{float(r['duracion_min']):.2f}</td>"
        f"<td class='num'>{float(r['cobertura_pct']):.2f}%</td><td class='num'>{float(r['http_err_pct']):.3f}%</td></tr>"
        for r in data.get("sla_rows", [])
    ) or "<tr><td colspan='6'>Sin métricas de SLA registradas en la ventana.</td></tr>"

    rows_promos = "".join(
        f"<tr><td>{escape(str(r['retailer']))}</td>"
        f"<td>{_prod_cell(str(r['raw_name']), r.get('product_url'))}</td>"
        f"<td>{escape(str(r['promo_tipo']))}</td><td class='num'>{int(r['promo_unidades'])}</td>"
        f"<td class='num'>{float(r['selling_price']):.2f}</td><td class='num badge-ok'>{float(r['precio_efectivo_promo']):.2f}</td>"
        f"<td class='num badge-ok'>-{float(r['ahorro_pct']):.1f}%</td></tr>"
        for r in data.get("promos", [])
    ) or "<tr><td colspan='7'>Sin promociones multicombo activas en el corte.</td></tr>"

    rows_shrink = "".join(
        f"<tr><td>{escape(str(r.get('retailer') or '—'))}</td>"
        f"<td>{escape(str(r.get('raw_name') or r.get('sku_id') or '—'))}</td>"
        f"<td class='num'>{float(r['contenido_anterior']):.1f}</td><td class='num'>{float(r['contenido_actual']):.1f}</td>"
        f"<td class='num badge-danger'>{float(r['delta_contenido_pct']):.1f}%</td>"
        f"<td class='num badge-danger'>+{float(r['alza_precio_unitario_pct']):.1f}%</td></tr>"
        for r in data["shrinkflation"]
    ) or "<tr><td colspan='6'>Sin alertas de shrinkflation detectadas.</td></tr>"

    camp = data.get("campaign") or {}
    camp_label = f"{escape(str(camp.get('campaign_name', 'Periodo Regular')))} — {escape(str(camp.get('phase', 'REGULAR')))}"
    camp_win = f"Ventana de fase: {escape(str(camp.get('start_date', rep_dt)))} → {escape(str(camp.get('end_date', rep_dt)))}"
    sla_val = f"{float(data['sla_global_pct']):.1f}%" if data.get("sla_global_pct") is not None else "—"

    tmpl = Template(Path(template_path).read_text(encoding="utf-8"))
    html_out = tmpl.safe_substitute(
        report_date=escape(str(rep_dt)),
        days=int(days),
        campaign_label=camp_label,
        campaign_window=camp_win,
        kpi_mismo_producto=f"{int(data['mismo_producto_total']):,}",
        kpi_ahorro_mp=avg_ahorro,
        kpi_descuentos_ficticios=str(data.get("descuentos_total", len(data["descuentos"]))),
        kpi_shrinkflation=str(data.get("shrinkflation_total", len(data["shrinkflation"]))),
        kpi_sla_7d=sla_val,
        svg_canasta=_render_canasta_svg(canasta),
        rows_sla=rows_sla,
        rows_canasta=rows_canasta,
        rows_promos=rows_promos,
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
