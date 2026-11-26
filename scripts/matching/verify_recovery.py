"""Suite de verificación de persistencia, incrementalidad (D1-D4, C2, A5), rollback y pg_dump (E1.8.3)."""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from scripts.matching import load_rules
from scripts.matching.db import (
    PostgresError,
    _pg_bin,
    apply_migrations,
    backup_db,
    check_connection,
    query_csv,
    run_sql,
)
from scripts.matching.identidad import (
    apply_identity_plan,
    load_catalog_with_fichas,
    load_pg_state,
    plan_identity_updates,
)


def _table_counts(*, database: str | None = None, env: dict[str, str] | None = None) -> dict[str, int]:
    rows = query_csv(
        """
        SELECT 'dim_trade_item' AS tbl, count(*) AS cnt FROM dim_trade_item
        UNION ALL SELECT 'trade_item_gtin', count(*) FROM trade_item_gtin
        UNION ALL SELECT 'bridge_active', count(*) FROM bridge_sku_trade_item WHERE valid_to IS NULL
        UNION ALL SELECT 'bridge_closed', count(*) FROM bridge_sku_trade_item WHERE valid_to IS NOT NULL
        UNION ALL SELECT 'match_decision', count(*) FROM match_decision
        UNION ALL SELECT 'matching_run', count(*) FROM matching_run
        UNION ALL SELECT 'match_review_queue', count(*) FROM match_review_queue
        """,
        database=database,
        env=env,
    )
    return {r["tbl"]: int(r["cnt"]) for r in rows}


def verify_production_invariants(*, database: str | None = None, env: dict[str, str] | None = None) -> dict[str, Any]:
    """Comprueba D1 (trazabilidad 100%) y consistencia sobre la base real sin mutar datos."""
    d1_missing = query_csv(
        """
        SELECT count(*) AS cnt
        FROM bridge_sku_trade_item
        WHERE decision_id IS NULL
           OR rule_version IS NULL
           OR match_method IS NULL
           OR sku_fingerprint IS NULL
        """,
        database=database,
        env=env,
    )
    n_missing = int(d1_missing[0]["cnt"])
    if n_missing != 0:
        raise AssertionError(f"D1 FALLÓ: {n_missing} filas en bridge_sku_trade_item sin trazabilidad completa.")

    dup_active = query_csv(
        """
        SELECT count(*) AS cnt FROM (
            SELECT retailer, market_id, sku_id
            FROM bridge_sku_trade_item
            WHERE valid_to IS NULL
            GROUP BY retailer, market_id, sku_id
            HAVING count(*) > 1
        ) t
        """,
        database=database,
        env=env,
    )
    if int(dup_active[0]["cnt"]) != 0:
        raise AssertionError("SCD2 FALLÓ: existen múltiples vínculos activos para un mismo SKU.")

    return {
        "d1_missing_traceability": n_missing,
        "counts": _table_counts(database=database, env=env),
    }


def verify_sandbox_recovery(
    repo: Path,
    *,
    database: str | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Ejecuta pruebas destructivas controladas (D2/D3/D4, A5, rollback, pg_dump/pg_restore)
    en un esquema temporal aislado (o base temporal si existe permiso CREATEDB) sin tocar `public`.
    """
    sandbox_schema = "e183_recovery_sandbox"
    results: dict[str, Any] = {}

    # Crear esquema temporal limpio aislado de public
    run_sql(f"DROP SCHEMA IF EXISTS {sandbox_schema} CASCADE; CREATE SCHEMA {sandbox_schema};", database=database, env=env)
    sb_env = dict(env or {})
    sb_env["PGOPTIONS"] = f"-c search_path={sandbox_schema}"

    try:
        apply_migrations(database=database, env=sb_env)
        rules = load_rules()

        skus = [
            {
                "retailer": "metro", "sku_id": "sb_m1", "raw_name": "Leche Gloria Lata 390g",
                "brand": "GLORIA", "category_path": "/Lacteos", "gtin": "07750000000011",
                "gtin_interno": False, "measurement_unit": "un", "mkt": False,
            },
            {
                "retailer": "tottus", "sku_id": "sb_t1", "raw_name": "Leche Gloria Lata 390g",
                "brand": "GLORIA", "category_path": "/Lacteos", "gtin": None,
                "gtin_interno": False, "measurement_unit": "un", "mkt": False,
            },
            {
                "retailer": "wong", "sku_id": "sb_w1", "raw_name": "Aceite Primor Botella 1L",
                "brand": "PRIMOR", "category_path": "/Abarrotes", "gtin": "07750000000226",
                "gtin_interno": False, "measurement_unit": "un", "mkt": False,
            },
        ]

        # 1. Arranque en frío
        ab, tis, gts = load_pg_state(database=database, env=sb_env)
        p1 = plan_identity_updates(skus, active_bridges=ab, existing_trade_items=tis, existing_gtins=gts, rules=rules)
        apply_identity_plan(p1, database=database, env=sb_env)
        c1 = _table_counts(database=database, env=sb_env)
        assert c1["bridge_active"] == 3 and c1["bridge_closed"] == 0

        # 2. D3 / C2: repetición idempotente -> 0 escrituras
        t0 = time.perf_counter()
        ab, tis, gts = load_pg_state(database=database, env=sb_env)
        p2 = plan_identity_updates(skus, active_bridges=ab, existing_trade_items=tis, existing_gtins=gts, rules=rules)
        apply_identity_plan(p2, database=database, env=sb_env)
        t_noop = time.perf_counter() - t0
        c2 = _table_counts(database=database, env=sb_env)
        assert p2.skus_processed == 0 and c2 == c1
        results["idempotencia_d3_c2"] = {"ok": True, "skus_processed": 0, "secs": round(t_noop, 3)}

        # 3. Interrupción simulada a mitad de corrida -> rollback atómico completo
        skus_mut = [dict(s) for s in skus]
        skus_mut[0]["raw_name"] = "Leche Gloria Lata 900g"  # cambio crítico
        ab, tis, gts = load_pg_state(database=database, env=sb_env)
        p_fail = plan_identity_updates(skus_mut, active_bridges=ab, existing_trade_items=tis, existing_gtins=gts, rules=rules)
        failed_as_expected = False
        try:
            apply_identity_plan(p_fail, database=database, env=sb_env, fail_before_commit=True)
        except PostgresError:
            failed_as_expected = True
        assert failed_as_expected, "Se esperaba fallo controlado antes de COMMIT"
        c_after_fail = _table_counts(database=database, env=sb_env)
        assert c_after_fail == c1, f"Rollback incompleto: {c_after_fail} != {c1}"
        results["rollback_atómico"] = {"ok": True, "counts_preserved": c_after_fail}

        # 4. D4: cambio real de 1 SKU -> reprocesa exactamente 1 SKU y cierra solo 1 SCD2
        apply_identity_plan(p_fail, database=database, env=sb_env, fail_before_commit=False)
        c_d4 = _table_counts(database=database, env=sb_env)
        assert p_fail.skus_processed == 1 and c_d4["bridge_active"] == 3 and c_d4["bridge_closed"] == 1
        results["cambio_un_sku_d4"] = {"ok": True, "skus_processed": p_fail.skus_processed, "bridge_closed": c_d4["bridge_closed"]}

        # 5. A5: marcar wong/sb_w1 como decisión humana 'H' y cambiar su nombre -> NO cambia vínculo, entra a cola
        run_sql(
            "UPDATE bridge_sku_trade_item SET match_method = 'H' WHERE retailer = 'wong' AND sku_id = 'sb_w1' AND valid_to IS NULL;",
            database=database,
            env=sb_env,
        )
        orig_w1 = query_csv(
            "SELECT trade_item_id::text FROM bridge_sku_trade_item WHERE retailer='wong' AND sku_id='sb_w1' AND valid_to IS NULL",
            database=database,
            env=sb_env,
        )[0]["trade_item_id"]
        skus_a5 = [dict(s) for s in skus_mut]
        skus_a5[2]["raw_name"] = "Aceite Primor Botella 500ml"
        ab, tis, gts = load_pg_state(database=database, env=sb_env)
        p_a5 = plan_identity_updates(skus_a5, active_bridges=ab, existing_trade_items=tis, existing_gtins=gts, rules=rules)
        apply_identity_plan(p_a5, database=database, env=sb_env)
        after_w1 = query_csv(
            "SELECT trade_item_id::text FROM bridge_sku_trade_item WHERE retailer='wong' AND sku_id='sb_w1' AND valid_to IS NULL",
            database=database,
            env=sb_env,
        )[0]["trade_item_id"]
        assert orig_w1 == after_w1 and p_a5.decisions_keep_human == 1 and p_a5.queued_review == 1
        results["inviolabilidad_humana_a5"] = {"ok": True, "kept_trade_item_id": after_w1}

        # 6. Respaldo pg_dump del esquema sandbox y restauración real en esquema gemelo
        with tempfile.TemporaryDirectory(prefix="retail_restore_") as td:
            dump_p = Path(td) / "sandbox.dump"
            cmd_dump = [_pg_bin("pg_dump"), "--format=custom", "--no-owner", "--no-acl", "-n", sandbox_schema, "-f", str(dump_p)]
            if database:
                cmd_dump.extend(["-d", database])
            merged_env = dict(env or {})
            import os
            full_env = {**os.environ, **merged_env}
            pr = subprocess.run(cmd_dump, text=True, capture_output=True, env=full_env, check=False)
            if pr.returncode != 0:
                raise PostgresError(f"pg_dump sandbox falló: {pr.stderr}")

            sha = hashlib.sha256(dump_p.read_bytes()).hexdigest()
            # Restaurar: borrar sandbox_schema y restaurarlo desde dump_p con pg_restore
            before_restore = _table_counts(database=database, env=sb_env)
            run_sql(f"DROP SCHEMA {sandbox_schema} CASCADE;", database=database, env=env)
            cmd_rest = [_pg_bin("pg_restore"), "--no-owner", "--no-acl", "-d", database or full_env.get("PGDATABASE", "retail_intel"), str(dump_p)]
            pr2 = subprocess.run(cmd_rest, text=True, capture_output=True, env=full_env, check=False)
            if pr2.returncode != 0:
                raise PostgresError(f"pg_restore sandbox falló: {pr2.stderr}")
            after_restore = _table_counts(database=database, env=sb_env)
            assert before_restore == after_restore, f"Paridad fallida tras pg_restore: {before_restore} != {after_restore}"
            results["pg_dump_restore"] = {"ok": True, "sha256": sha[:16], "restored_counts": after_restore}
    finally:
        run_sql(f"DROP SCHEMA IF EXISTS {sandbox_schema} CASCADE;", database=database, env=env)

    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verifica trazabilidad, idempotencia, rollback y pg_restore en PostgreSQL.")
    parser.add_argument("--repo", default=".", help="Raíz del repositorio")
    parser.add_argument("--database", default=None, help="Base PostgreSQL opcional")
    args = parser.parse_args(argv)

    info = check_connection(database=args.database)
    print(f"Conexión OK: db={info['db']} user={info['usr']} ver={info['ver']}")
    prod_res = verify_production_invariants(database=args.database)
    print(f"Invariantes producción (D1 + SCD2): OK · {prod_res}")
    sb_res = verify_sandbox_recovery(Path(args.repo), database=args.database)
    print("Pruebas de recuperación en sandbox aislado: TODAS OK")
    for k, v in sb_res.items():
        print(f"  - {k}: {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
