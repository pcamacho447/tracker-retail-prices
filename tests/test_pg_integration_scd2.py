from __future__ import annotations

from datetime import date
import os
from pathlib import Path
import sys
import time

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching.db import (  # noqa: E402
    apply_migrations,
    backup_db,
    check_connection,
    query_csv,
    run_sql,
)
from scripts.matching.fichas import build_fichas  # noqa: E402
from scripts.matching.identidad import run_identity_sync  # noqa: E402
from scripts.tables import PRECIOS_SCHEMA, PRODUCTOS_SCHEMA  # noqa: E402

pytestmark = pytest.mark.pg_integration


def _pg_env_or_skip() -> dict[str, str]:
    env = dict(os.environ)
    if not env.get("PGDATABASE"):
        env_file = Path.home() / ".config" / "retail-intel-pe" / "env"
        if env_file.exists():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    if not env.get("PGDATABASE"):
        pytest.skip("PGDATABASE no configurado para pruebas de integración PostgreSQL")
    try:
        check_connection(env=env)
    except Exception as exc:
        pytest.skip(f"PostgreSQL no disponible: {exc}")
    return env


def _write_catalog(repo: Path, productos_rows: list[dict], precios_rows: list[dict]) -> None:
    prod_dir = repo / "data" / "tablas" / "productos"
    precios_dir = repo / "data" / "tablas" / "precios"
    prod_dir.mkdir(parents=True, exist_ok=True)
    precios_dir.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_pylist(productos_rows, schema=PRODUCTOS_SCHEMA),
        prod_dir / "2026-11_2026-12.parquet",
    )
    pq.write_table(
        pa.Table.from_pylist(precios_rows, schema=PRECIOS_SCHEMA),
        precios_dir / "dt=2026-11-27.parquet",
    )
    build_fichas(repo)


def test_pg_migrations_identity_scd2_and_backup_rotation(tmp_path: Path) -> None:
    base_env = _pg_env_or_skip()
    schema = f"ci_scd2_test_{os.getpid()}_{int(time.time())}"
    run_sql(f"CREATE SCHEMA {schema};", env=base_env)
    sb_env = dict(base_env)
    sb_env["PGOPTIONS"] = f"-c search_path={schema}"

    try:
        # 1. Migraciones 001..003 limpias e idempotentes
        m1 = apply_migrations(env=sb_env)
        assert m1["applied"] == [
            "001_base_schema.sql",
            "002_e183_identidad.sql",
            "003_e185_align_varchar.sql",
            "004_er_channel_provisional_audit.sql",
        ]
        m2 = apply_migrations(env=sb_env)
        assert m2["applied"] == []
        assert len(m2["skipped"]) == 4

        repo = tmp_path / "repo"
        d = date(2026, 11, 27)
        prods = [
            {
                "retailer": "metro",
                "sku_id": "m_gloria_1",
                "product_id": "p1",
                "ean": "07751271001118",
                "raw_name": "Leche Evaporada Gloria Lata 400g",
                "brand": "GLORIA",
                "category_path": "Lacteos",
                "measurement_unit": "un",
                "unit_multiplier": 1.0,
                "product_url": "https://metro.pe/p1",
                "first_seen": d,
                "last_seen": d,
                "gtin": "07751271001118",
                "gtin_interno": False,
            },
            {
                "retailer": "tottus",
                "sku_id": "t_gloria_1",
                "product_id": "p2",
                "ean": "07751271001118",
                "raw_name": "Leche Evaporada Gloria Lata 400 g",
                "brand": "GLORIA",
                "category_path": "Lacteos",
                "measurement_unit": "un",
                "unit_multiplier": 1.0,
                "product_url": "https://tottus.com.pe/p2",
                "first_seen": d,
                "last_seen": d,
                "gtin": "07751271001118",
                "gtin_interno": False,
            },
            {
                "retailer": "plazavea",
                "sku_id": "pv_arroz_n2",
                "product_id": "p3",
                "ean": None,
                "raw_name": "Arroz Extra Costeno Bolsa 750g",
                "brand": "COSTENO",
                "category_path": "Abarrotes",
                "measurement_unit": "un",
                "unit_multiplier": 1.0,
                "product_url": "https://plazavea.com.pe/p3",
                "first_seen": d,
                "last_seen": d,
                "gtin": None,
                "gtin_interno": False,
            },
        ]
        precios = [
            {
                "dt": d,
                "retailer": p["retailer"],
                "sku_id": p["sku_id"],
                "seller_name": p["retailer"],
                "category_path": p["category_path"],
                "list_price": 5.0,
                "selling_price": 4.5,
                "card_price": None,
                "card_program": None,
                "promociones": None,
                "seller_id": "1",
                "es_marketplace": False,
                "departamento": p["category_path"],
            }
            for p in prods
        ]
        _write_catalog(repo, prods, precios)

        # 2. Primera sincronización (N1 + N2)
        st1 = run_identity_sync(repo, env=sb_env)
        assert st1["skus_total"] == 3
        assert st1["skus_processed"] == 3
        assert st1["decisions"]["N1"] >= 2
        assert (repo / "data" / "tablas" / "identidad" / "dim_trade_item.parquet").exists()

        # 3. Segunda sincronización idempotente
        st2 = run_identity_sync(repo, env=sb_env)
        assert st2["skus_processed"] == 0
        assert st2["skus_skipped"] == 3

        # 4. Cambio crítico en SKU sin GTIN -> cierre SCD2 + nuevo puente vigente
        prods[2]["raw_name"] = "Arroz Extra Costeno Bolsa 900g"
        _write_catalog(repo, prods, precios)
        st3 = run_identity_sync(repo, env=sb_env)
        assert st3["skus_processed"] == 1

        scd_rows = query_csv(
            """
            SELECT match_status, valid_to IS NULL AS is_active
            FROM bridge_sku_trade_item
            WHERE retailer = 'plazavea' AND sku_id = 'pv_arroz_n2'
            ORDER BY bridge_id ASC
            """,
            env=sb_env,
        )
        assert len(scd_rows) == 2
        assert scd_rows[0]["is_active"] == "f"
        assert scd_rows[1]["is_active"] == "t"

        # 5. Backup real con pg_dump y rotación keep=2
        bdir = tmp_path / "backups"
        for i in range(1, 4):
            dump_fp = bdir / f"retail_intel_2026-11-2{i}.dump"
            res = backup_db(dump_fp, env=sb_env, keep=2)
            assert Path(res["dump_path"]).exists()
            assert Path(res["sha256_path"]).exists()
            time.sleep(0.02)

        remaining_dumps = sorted(bdir.glob("retail_intel_*.dump"))
        assert len(remaining_dumps) == 2
        assert [p.name for p in remaining_dumps] == [
            "retail_intel_2026-11-22.dump",
            "retail_intel_2026-11-23.dump",
        ]
    finally:
        run_sql(f"DROP SCHEMA IF EXISTS {schema} CASCADE;", env=base_env)


def test_pg_pilar2_marketplace_isolation_dismiss_and_toctou(tmp_path: Path) -> None:
    from scripts.matching.equivalentes import sync_comparison_groups
    from scripts.matching.identidad import apply_identity_plan, dismiss_marketplace_queue, plan_identity_updates

    base_env = _pg_env_or_skip()
    schema = f"ci_pilar2_test_{os.getpid()}_{int(time.time())}"
    run_sql(f"CREATE SCHEMA {schema};", env=base_env)
    sb_env = dict(base_env)
    sb_env["PGOPTIONS"] = f"-c search_path={schema}"

    try:
        apply_migrations(env=sb_env)
        repo = tmp_path / "repo"
        d = date(2026, 12, 3)
        prods = [
            {
                "retailer": "plazavea", "sku_id": "pv_mkt_1", "product_id": "p1",
                "ean": "7751271001118", "raw_name": "Leche Evaporada Gloria Lata 400g",
                "brand": "GLORIA", "category_path": "Lacteos", "measurement_unit": "un",
                "unit_multiplier": 1.0, "product_url": "https://pv/1", "first_seen": d, "last_seen": d,
                "gtin": "07751271001118", "gtin_interno": False,
                "last_seller_id": "3p_1", "es_marketplace": True, "departamento": "Lacteos",
            },
            {
                "retailer": "metro", "sku_id": "m_own_1", "product_id": "p2",
                "ean": "7751271001118", "raw_name": "Leche Evaporada Gloria Lata 400g",
                "brand": "GLORIA", "category_path": "Lacteos", "measurement_unit": "un",
                "unit_multiplier": 1.0, "product_url": "https://metro/2", "first_seen": d, "last_seen": d,
                "gtin": "07751271001118", "gtin_interno": False,
                "last_seller_id": "1", "es_marketplace": False, "departamento": "Lacteos",
            },
        ]
        precios = [
            {
                "dt": d, "retailer": "plazavea", "sku_id": "pv_mkt_1", "seller_name": "Seller 3P",
                "category_path": "Lacteos", "list_price": 5.0, "selling_price": 5.0,
                "card_price": None, "card_program": None, "promociones": [],
                "seller_id": "3p_1", "es_marketplace": True, "departamento": "Lacteos",
            },
            {
                "dt": d, "retailer": "metro", "sku_id": "m_own_1", "seller_name": "Metro",
                "category_path": "Lacteos", "list_price": 4.5, "selling_price": 4.5,
                "card_price": None, "card_program": None, "promociones": [],
                "seller_id": "1", "es_marketplace": False, "departamento": "Lacteos",
            },
        ]
        _write_catalog(repo, prods, precios)
        st = run_identity_sync(repo, env=sb_env)
        assert st["decisions"]["N1"] == 1
        assert st["decisions"]["provisional"] == 1

        br_rows = query_csv(
            "SELECT retailer, match_method, channel, provisional_reason FROM bridge_sku_trade_item WHERE valid_to IS NULL ORDER BY retailer",
            env=sb_env,
        )
        by_ret = {r["retailer"]: r for r in br_rows}
        assert by_ret["plazavea"]["channel"] == "marketplace"
        assert by_ret["plazavea"]["provisional_reason"] == "marketplace_isolated"
        assert by_ret["metro"]["channel"] == "own"
        assert by_ret["metro"]["match_method"] == "N1"

        ti_mkt = query_csv("SELECT is_marketplace_only FROM dim_trade_item WHERE is_marketplace_only = TRUE", env=sb_env)
        assert len(ti_mkt) == 1

        sync_comparison_groups(repo, env=sb_env)
        bcg_rows = query_csv("SELECT trade_item_id FROM bridge_trade_item_comparison_group", env=sb_env)
        assert len(bcg_rows) <= 1

        run_sql(
            """
            INSERT INTO match_review_queue (retailer, sku_id, candidate_trade_item_id, reason, priority, evidence, status)
            VALUES
              ('plazavea', 'pv_mkt_1', NULL, 'codigo_con_conflicto', 0.90, '{}'::jsonb, 'pending'),
              ('metro', 'm_own_1', NULL, 'abstencion_n3', 0.85, '{}'::jsonb, 'pending');
            """,
            env=sb_env,
        )
        n_dismissed = dismiss_marketplace_queue(env=sb_env)
        assert n_dismissed == 1
        rem = query_csv("SELECT retailer, status FROM match_review_queue WHERE status = 'pending'", env=sb_env)
        assert len(rem) == 1 and rem[0]["retailer"] == "metro"

        run_sql(
            "UPDATE bridge_sku_trade_item SET match_method = 'H' WHERE retailer = 'metro' AND sku_id = 'm_own_1' AND valid_to IS NULL;",
            env=sb_env,
        )
        plan = plan_identity_updates([], active_bridges={}, existing_trade_items={}, existing_gtins={})
        plan.close_bridge_ids.append(1)
        apply_identity_plan(plan, env=sb_env)
        h_check = query_csv(
            "SELECT match_method FROM bridge_sku_trade_item WHERE retailer = 'metro' AND sku_id = 'm_own_1' AND valid_to IS NULL",
            env=sb_env,
        )
        assert len(h_check) == 1 and h_check[0]["match_method"] == "H"
    finally:
        run_sql(f"DROP SCHEMA IF EXISTS {schema} CASCADE;", env=base_env)
