from __future__ import annotations

from pathlib import Path
import sys

import duckdb

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.reporte_semanal import generate_weekly_report


def test_generate_weekly_report_creates_standalone_html(tmp_path: Path) -> None:
    output_html = tmp_path / "test_report.html"
    generate_weekly_report(output_path=output_html, days=7, mock_data=True)
    assert output_html.exists()
    content = output_html.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in content
    assert "Canasta Básica" in content
    assert "Descuentos Ficticios" in content
    assert "Shrinkflation" in content
    assert "<script src=" not in content
    assert "cdn.plot.ly" not in content
    assert output_html.stat().st_size < 3 * 1024 * 1024


def test_generate_weekly_report_reads_real_duckdb_views(tmp_path: Path) -> None:
    db_path = tmp_path / "historial.duckdb"
    con = duckdb.connect(str(db_path))
    con.execute(
        """
        CREATE TABLE precios (dt DATE, retailer VARCHAR, sku_id VARCHAR, list_price DOUBLE, selling_price DOUBLE, es_marketplace BOOLEAN);
        INSERT INTO precios VALUES
            ('2026-11-20', 'plazavea', 'pv1', 10.0, 9.0, false),
            ('2026-11-26', 'plazavea', 'pv1', 15.0, 11.0, false),
            ('2026-11-26', 'metro', 'm1', 12.0, 12.0, false);
        CREATE TABLE mismo_producto (dt DATE, trade_item_id VARCHAR, marca_norm VARCHAR, descripcion_canonica VARCHAR, n_tiendas BIGINT, precio_min DOUBLE, precio_max DOUBLE, brecha_pct DOUBLE);
        INSERT INTO mismo_producto VALUES ('2026-11-26', 'ti1', 'gloria', 'Leche Gloria 400g', 2, 4.10, 4.50, 9.76);
        CREATE TABLE equivalentes (dt DATE, retailer VARCHAR, group_code VARCHAR, marca_norm VARCHAR, precio_por_unidad_base DOUBLE);
        INSERT INTO equivalentes VALUES
            ('2026-11-26', 'plazavea', 'arroz:extra:750_1050g', 'costeno', 5.0),
            ('2026-11-26', 'plazavea', 'arroz:extra:750_1050g', 'bells', 3.8);
        """
    )
    from scripts.analisis.auditoria_descuentos import define_auditoria_ofertas_view
    define_auditoria_ofertas_view(con)
    con.close()

    output_html = tmp_path / "db_report.html"
    generate_weekly_report(output_path=output_html, days=7, db_path=db_path, mock_data=False)
    content = output_html.read_text(encoding="utf-8")
    assert "plazavea" in content
    assert "Leche Gloria 400g" in content


def test_generate_weekly_report_enriched_sections_links_and_js_filter(tmp_path: Path) -> None:
    db_path = tmp_path / "historial.duckdb"
    con = duckdb.connect(str(db_path))
    con.execute(
        """
        CREATE TABLE precios (
            dt DATE, retailer VARCHAR, sku_id VARCHAR, list_price DOUBLE, selling_price DOUBLE, es_marketplace BOOLEAN
        );
        INSERT INTO precios VALUES
            ('2026-11-20', 'plazavea', 'pv1', 10.0, 10.0, false),
            ('2026-11-27', 'plazavea', 'pv1', 16.0, 11.0, false),
            ('2026-11-27', 'metro', 'm1', 12.0, 12.0, false);
        CREATE TABLE productos (
            retailer VARCHAR, sku_id VARCHAR, raw_name VARCHAR, brand VARCHAR, product_url VARCHAR
        );
        INSERT INTO productos VALUES
            ('plazavea', 'pv1', 'Aceite Primor 1L', 'Primor', 'https://www.plazavea.com.pe/aceite-primor-1l/p'),
            ('metro', 'm1', 'Leche Gloria 400g', 'Gloria', 'https://www.metro.pe/leche-gloria/p');
        CREATE TABLE mismo_producto (
            dt DATE, trade_item_id VARCHAR, marca_norm VARCHAR, descripcion_canonica VARCHAR, n_tiendas BIGINT, precio_min DOUBLE, precio_max DOUBLE, brecha_pct DOUBLE
        );
        INSERT INTO mismo_producto VALUES ('2026-11-27', 'ti1', 'gloria', 'Leche Gloria 400g', 2, 4.10, 4.50, 9.76);
        CREATE TABLE equivalentes (
            dt DATE, retailer VARCHAR, group_code VARCHAR, marca_norm VARCHAR, precio_por_unidad_base DOUBLE
        );
        INSERT INTO equivalentes VALUES
            ('2026-11-27', 'plazavea', 'arroz:extra:750_1050g', 'costeno', 5.0),
            ('2026-11-27', 'plazavea', 'arroz:extra:750_1050g', 'bells', 3.8);
        CREATE TABLE kpis_diarios (
            dt DATE, retailer VARCHAR, run_clean BOOLEAN, duration_secs DOUBLE, coverage_rate DOUBLE, http_error_rate DOUBLE
        );
        INSERT INTO kpis_diarios VALUES
            ('2026-11-26', 'plazavea', true, 600.0, 0.995, 0.0),
            ('2026-11-27', 'plazavea', true, 580.0, 0.998, 0.001);
        CREATE TABLE precio_unitario (
            dt DATE, retailer VARCHAR, sku_id VARCHAR, selling_price DOUBLE, es_marketplace BOOLEAN,
            promo_tipo VARCHAR, promo_unidades INTEGER, precio_efectivo_promo DOUBLE
        );
        INSERT INTO precio_unitario VALUES
            ('2026-11-27', 'metro', 'm1', 12.0, false, '2x1', 2, 6.0);
        """
    )
    from scripts.analisis.auditoria_descuentos import define_auditoria_ofertas_view
    define_auditoria_ofertas_view(con)
    con.close()

    output_html = tmp_path / "enriched_report.html"
    generate_weekly_report(output_path=output_html, days=7, db_path=db_path, mock_data=False)
    content = output_html.read_text(encoding="utf-8")

    # Descuentos ficticios con raw_name, brand y URL clickeable
    assert "Aceite Primor 1L" in content
    assert "Primor" in content
    assert 'href="https://www.plazavea.com.pe/aceite-primor-1l/p"' in content

    # Salud operativa SLA 7d, campaña actual, top promos multicombo y filtro JS client-side
    assert "Salud Operativa" in content
    assert "100.0%" in content
    assert "Black Friday" in content
    assert "Promociones Multicombo" in content
    assert "2x1" in content
    assert 'id="table-filter"' in content
    assert "<script src=" not in content


def test_weekly_systemd_units_aligned_with_daily_and_env_file() -> None:
    svc = (ROOT_DIR / "ops" / "systemd" / "retail-intel-weekly.service").read_text(encoding="utf-8")
    assert "EnvironmentFile=-%h/.config/retail-intel-pe/env" in svc
    assert "Documentation=file://%h/projects/tracker_retail_prices/docs/operacion-diaria.md" in svc
    assert "After=network-online.target" in svc
    assert "Wants=network-online.target" in svc
    assert "Nice=10" in svc
    assert "TimeoutStartSec=" in svc
    assert "ExecStart=%h/projects/tracker_retail_prices/.venv/bin/python scripts/reporte_semanal.py" in svc
    assert "WantedBy=default.target" in svc

    tmr = (ROOT_DIR / "ops" / "systemd" / "retail-intel-weekly.timer").read_text(encoding="utf-8")
    assert "Documentation=file://%h/projects/tracker_retail_prices/docs/operacion-diaria.md" in tmr
    assert "OnCalendar=Sun *-*-* 23:00:00 America/Lima" in tmr
    assert "Persistent=true" in tmr
    assert "WantedBy=timers.target" in tmr


def test_root_readme_covers_architecture_commands_and_valid_links() -> None:
    import re

    readme_path = ROOT_DIR / "README.md"
    assert readme_path.exists(), "README.md raíz debe existir"
    text = readme_path.read_text(encoding="utf-8")
    assert not text.startswith("---\n"), "README.md no debe tener YAML frontmatter"

    for token in (
        "E1",
        "E1.6",
        "E1.7",
        "E1.8",
        "analisis/reporte_precios_retail_pe.py",
        "make release",
        "make daily",
        "make verify",
        "make historial",
        "make analisis",
        "make reporte-semanal",
        "make install-timer",
    ):
        assert token in text, f"Falta '{token}' en README.md"

    links = re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", text)
    assert links, "README.md debe incluir enlaces relativos"
    for target in links:
        if target.startswith(("http://", "https://", "#")):
            continue
        rel = target.split("#", 1)[0]
        assert not rel.endswith((".md", ".ipynb")), f"README.md no debe enlazar a .md/.ipynb no rastreado: {target}"
        assert (ROOT_DIR / rel).exists(), f"Enlace roto en README.md: {target}"

    mermaid_blocks = re.findall(r"```mermaid\n(.*?)```", text, flags=re.DOTALL)
    assert len(mermaid_blocks) >= 3, "README.md debe incluir los 3 diagramas Mermaid"
    joined_mermaid = "\n".join(mermaid_blocks)
    assert "flowchart TB" in joined_mermaid
    assert "sequenceDiagram" in joined_mermaid
    assert "erDiagram" in joined_mermaid

    flowchart_block = next(b for b in mermaid_blocks if b.lstrip().startswith("flowchart"))
    subgraph_count = len(re.findall(r"^\s*subgraph\b", flowchart_block, flags=re.MULTILINE))
    end_count = len(re.findall(r"^\s*end\s*$", flowchart_block, flags=re.MULTILINE))
    assert subgraph_count >= 4 and subgraph_count == end_count
