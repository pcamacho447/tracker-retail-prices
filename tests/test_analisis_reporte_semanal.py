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
