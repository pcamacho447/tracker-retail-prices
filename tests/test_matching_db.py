import csv
import io
import sys
from pathlib import Path
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching.db import (
    DEFAULT_MIGRATIONS_DIR,
    format_csv_rows,
    execute_transaction_with_csv,
    apply_migrations,
    PostgresError,
)


def test_migrations_exist_and_ordered():
    files = sorted(p.name for p in DEFAULT_MIGRATIONS_DIR.glob("*.sql"))
    assert files[:2] == ["001_base_schema.sql", "002_e183_identidad.sql"]
    sql2 = (DEFAULT_MIGRATIONS_DIR / "002_e183_identidad.sql").read_text(encoding="utf-8")
    for tbl in (
        "trade_item_gtin",
        "matching_version",
        "matching_run",
        "match_decision",
        "match_review_queue",
        "bridge_trade_item_comparison_group",
    ):
        assert tbl in sql2


def test_format_csv_rows_handles_special_chars_and_nulls():
    rows = [
        ["id1", 'Nombre con "comillas", coma\ny salto \\ barra', None, True, False, 12.5],
        ["id2", "Simple", "", False, True, 0],
    ]
    raw = format_csv_rows(rows)
    parsed = list(csv.reader(io.StringIO(raw)))
    assert len(parsed) == 2
    assert parsed[0][0] == "id1"
    assert parsed[0][1] == 'Nombre con "comillas", coma\ny salto \\ barra'
    assert parsed[0][2] == "__PG_NULL__"
    assert parsed[0][3] == "true"
    assert parsed[0][4] == "false"
    assert parsed[1][2] == ""


def test_execute_transaction_with_csv_renders_paths_and_cleans_up(monkeypatch):
    captured = {}

    def fake_run_sql_file(path: Path, *, database=None, env=None):
        captured["sql"] = path.read_text(encoding="utf-8")
        captured["tmp_dir"] = path.parent
        # Comprobar que el CSV temporal existe mientras corre psql
        csv_path = path.parent / "items.csv"
        assert csv_path.exists()
        captured["csv"] = csv_path.read_text(encoding="utf-8")
        return "OK"

    monkeypatch.setattr("scripts.matching.db.run_sql_file", fake_run_sql_file)

    res = execute_transaction_with_csv(
        "BEGIN;\n\\copy tmp_t FROM '{items}' WITH (FORMAT csv, NULL '__PG_NULL__');\nCOMMIT;\n",
        {"items": [["a", "b,c", None]]},
    )
    assert res == "OK"
    assert "items.csv" in captured["sql"]
    assert '"b,c"' in captured["csv"]
    # El directorio temporal se limpia al salir
    assert not captured["tmp_dir"].exists()


def test_apply_migrations_detects_modified_hash(tmp_path, monkeypatch):
    mdir = tmp_path / "migs"
    mdir.mkdir()
    (mdir / "001_init.sql").write_text("SELECT 1;", encoding="utf-8")

    monkeypatch.setattr("scripts.matching.db.run_sql", lambda *a, **k: "")
    monkeypatch.setattr(
        "scripts.matching.db.query_csv",
        lambda *a, **k: [{"filename": "001_init.sql", "sha256": "0" * 64}],
    )

    with pytest.raises(PostgresError, match="fue modificada"):
        apply_migrations(mdir)


def test_package_period_includes_latest_pg_dump_and_hashes_it(tmp_path):
    from datetime import date
    from scripts.tables import package_period
    from scripts.historial import verify_package

    backups_dir = tmp_path / "data" / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    (backups_dir / "retail_intel_2026-11-20.dump").write_bytes(b"old-dump")
    (backups_dir / "retail_intel_2026-11-25.dump").write_bytes(b"latest-pg-dump-content")

    pkg = package_period(tmp_path, "2026-11_2026-12")
    assert (pkg / "backups" / "retail_intel_2026-11-25.dump").exists()
    assert not (pkg / "backups" / "retail_intel_2026-11-20.dump").exists()
    sums = (pkg / "SHA256SUMS").read_text(encoding="utf-8")
    assert "backups/retail_intel_2026-11-25.dump" in sums
    assert verify_package(pkg) == []



def test_has_columns_validates_identifiers_and_queries_pg_attribute(monkeypatch):
    from scripts.matching.db import has_columns

    with pytest.raises(ValueError, match="tabla"):
        has_columns("bad-table; DROP TABLE x", ["col"])
    with pytest.raises(ValueError, match="columna"):
        has_columns("dim_trade_item", ["good_col", "bad col"])

    captured = {}

    def fake_query_csv(sql, *, database=None, env=None):
        captured["sql"] = sql
        return [{"cnt": "2"}]

    monkeypatch.setattr("scripts.matching.db.query_csv", fake_query_csv)
    assert has_columns("dim_trade_item", ["is_marketplace_only", "es_marca_propia"]) is True
    assert "to_regclass('dim_trade_item')" in captured["sql"]

    monkeypatch.setattr("scripts.matching.db.query_csv", lambda *a, **k: [{"cnt": "1"}])
    assert has_columns("dim_trade_item", ["is_marketplace_only", "es_marca_propia"]) is False
