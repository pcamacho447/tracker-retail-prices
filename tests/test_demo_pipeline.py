from __future__ import annotations

from pathlib import Path
import sys
import time

import duckdb

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.demo import DEFAULT_FIXTURES_DIR, run_demo  # noqa: E402


def test_demo_fixtures_exist_and_compact() -> None:
    expected = ("precios.parquet", "productos.parquet", "fichas.parquet", "kpis_diarios.parquet")
    total_bytes = 0
    for name in expected:
        fp = DEFAULT_FIXTURES_DIR / name
        assert fp.exists(), f"Falta fixture demo: {fp}"
        total_bytes += fp.stat().st_size
    assert total_bytes < 200 * 1024, f"Fixtures demo demasiado pesados: {total_bytes} bytes"


def test_demo_pipeline_end_to_end_offline(tmp_path: Path) -> None:
    work_dir = tmp_path / "demo_work"
    output_html = tmp_path / "reporte_demo.html"

    t0 = time.monotonic()
    res = run_demo(
        fixtures_dir=DEFAULT_FIXTURES_DIR,
        work_dir=work_dir,
        output_path=output_html,
        days=7,
    )
    elapsed = time.monotonic() - t0
    assert elapsed < 15.0, f"Demo demasiado lenta: {elapsed:.2f}s"

    assert res["db_path"].exists()
    assert res["html_path"] == output_html
    assert output_html.exists()

    con = duckdb.connect(str(res["db_path"]), read_only=True)
    try:
        tables = {str(r[0]) for r in con.execute("SHOW TABLES").fetchall()}
        for required_view in (
            "precios",
            "productos",
            "fichas",
            "kpis_diarios",
            "precio_unitario",
            "mismo_producto",
            "equivalentes",
            "auditoria_ofertas_30d",
        ):
            assert required_view in tables, f"Falta vista Gold '{required_view}' en demo"

        retailers = {str(r[0]) for r in con.execute("SELECT DISTINCT retailer FROM precios").fetchall()}
        assert retailers == {"plazavea", "metro", "wong", "tottus"}

        fake_count = int(
            con.execute("SELECT COUNT(*) FROM auditoria_ofertas_30d WHERE es_descuento_ficticio").fetchone()[0]
        )
        assert fake_count >= 1, "La demo debe incluir al menos un descuento ficticio"

        promo_count = int(
            con.execute("SELECT COUNT(*) FROM precio_unitario WHERE precio_efectivo_promo IS NOT NULL").fetchone()[0]
        )
        assert promo_count >= 1, "La demo debe incluir al menos una promoción multicombo"

        mp_count = int(con.execute("SELECT COUNT(*) FROM mismo_producto").fetchone()[0])
        assert mp_count >= 1, "La demo debe poblar mismo_producto"

        eq_count = int(con.execute("SELECT COUNT(*) FROM equivalentes").fetchone()[0])
        assert eq_count >= 1, "La demo debe poblar equivalentes para Canasta INEI"
    finally:
        con.close()

    html = output_html.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in html
    assert "<svg" in html
    assert "<script src=" not in html
    assert "cdn.plot.ly" not in html
    assert output_html.stat().st_size < 3 * 1024 * 1024
    for retailer in ("plazavea", "metro", "wong", "tottus"):
        assert retailer in html
    assert "Sin alertas de shrinkflation detectadas." not in html
    assert "Sin descuentos ficticios detectados." not in html
    assert "Sin promociones multicombo activas" not in html


def test_makefile_defines_demo_target() -> None:
    mk = (ROOT_DIR / "Makefile").read_text(encoding="utf-8")
    assert "demo:" in mk
    assert "scripts/demo.py" in mk
