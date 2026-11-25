from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import duckdb


def verify_package(pkg_dir: Path) -> list[str]:
    """Verifies SHA256SUMS for a bimonthly package. Returns list of problems found, or [] if valid."""
    pkg_dir = Path(pkg_dir)
    if not pkg_dir.exists() or not pkg_dir.is_dir():
        return [f"Package directory does not exist: {pkg_dir}"]

    sums_file = pkg_dir / "SHA256SUMS"
    if not sums_file.exists():
        return ["SHA256SUMS missing"]

    lines = sums_file.read_text(encoding="utf-8").strip().splitlines()
    if not lines:
        return ["SHA256SUMS is empty"]

    problems: list[str] = []
    for line in lines:
        parts = line.split("  ", 1)
        if len(parts) != 2:
            problems.append(f"Invalid line format in SHA256SUMS: {line}")
            continue
        expected_hash, rel_path = parts
        target_file = pkg_dir / rel_path
        if not target_file.exists():
            problems.append(f"Missing file: {rel_path}")
            continue

        actual_hash = hashlib.sha256(target_file.read_bytes()).hexdigest()
        if actual_hash != expected_hash:
            problems.append(f"Checksum mismatch for {rel_path}: expected {expected_hash}, got {actual_hash}")

    return problems


def open_history(repo: Path) -> tuple[Path | None, list[str]]:
    """Combines downloaded packages in data/historial/ and local tables into data/historial.duckdb."""
    repo = Path(repo)
    historial_dir = repo / "data" / "historial"
    db_path = repo / "data" / "historial.duckdb"

    rejected: list[str] = []
    precios_files: list[Path] = []
    productos_files: list[Path] = []

    # 1. Scan downloaded packages
    if historial_dir.exists():
        for item in sorted(historial_dir.iterdir()):
            if item.is_dir():
                problems = verify_package(item)
                if problems:
                    for prob in problems:
                        rejected.append(f"{item.name}: {prob}")
                else:
                    precios_files.extend(sorted(item.glob("precios_*.parquet")))
                    productos_files.extend(sorted(item.glob("productos_*.parquet")))

    # 2. Scan local tables
    local_precios_dir = repo / "data" / "tablas" / "precios"
    if local_precios_dir.exists():
        precios_files.extend(sorted(local_precios_dir.glob("dt=*.parquet")))

    local_prod_dir = repo / "data" / "tablas" / "productos"
    if local_prod_dir.exists():
        productos_files.extend(sorted(local_prod_dir.glob("*.parquet")))

    kpis_file = repo / "data" / "reports" / "kpis_diarios.parquet"
    has_kpis = kpis_file.exists()

    fichas_file = repo / "data" / "tablas" / "fichas" / "fichas.parquet"
    has_fichas = fichas_file.exists()

    if not precios_files and not productos_files and not has_kpis and not has_fichas:
        if db_path.exists():
            db_path.unlink()
        return None, rejected

    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    con = duckdb.connect(str(db_path))

    if precios_files:
        p_paths = ", ".join(f"'{p.as_posix()}'" for p in precios_files)
        con.execute(
            f"""
            CREATE VIEW precios AS
            SELECT * EXCLUDE (rn) FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY dt, retailer, sku_id
                    ORDER BY dt
                ) as rn
                FROM read_parquet([{p_paths}], hive_partitioning=false, union_by_name=true)
            ) WHERE rn = 1
            """
        )

    if productos_files:
        prod_paths = ", ".join(f"'{p.as_posix()}'" for p in productos_files)
        con.execute(
            f"""
            CREATE VIEW productos AS
            SELECT * EXCLUDE (rn) FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY retailer, sku_id
                    ORDER BY last_seen DESC
                ) as rn
                FROM read_parquet([{prod_paths}], hive_partitioning=false, union_by_name=true)
            ) WHERE rn = 1
            """
        )

    if has_kpis:
        con.execute(
            f"""
            CREATE VIEW kpis_diarios AS
            SELECT * FROM read_parquet('{kpis_file.as_posix()}')
            """
        )

    if has_fichas:
        con.execute(
            f"""
            CREATE VIEW fichas AS
            SELECT * FROM read_parquet('{fichas_file.as_posix()}')
            """
        )

        if precios_files:
            con.execute(
                """
                CREATE VIEW precio_unitario AS
                SELECT
                    p.dt,
                    p.retailer,
                    p.sku_id,
                    p.departamento,
                    p.es_marketplace,
                    p.selling_price,
                    p.list_price,
                    p.card_price,
                    f.marca_norm,
                    f.combo,
                    f.al_peso,
                    f.unidades,
                    f.contenido_total,
                    f.contenido_unidad_base,
                    f.medida_base,
                    f.factor_base,
                    f.envase,
                    f.estado_ficha,
                    CASE
                        WHEN f.combo THEN NULL
                        WHEN p.selling_price IS NULL OR p.selling_price <= 0 THEN NULL
                        WHEN f.factor_base IS NULL OR f.factor_base <= 0 THEN NULL
                        ELSE ROUND(p.selling_price / f.factor_base, 4)
                    END AS precio_por_unidad_base
                FROM precios p
                LEFT JOIN fichas f USING (retailer, sku_id)
                """
            )

        if precios_files and productos_files:
            con.execute(
                """
                CREATE VIEW mismo_producto AS
                WITH base AS (
                    SELECT
                        p.dt,
                        CASE
                            WHEN coalesce(pr.gtin_interno, false) = false THEN 'gtin:' || pr.gtin
                            ELSE 'cencosud:' || pr.gtin
                        END AS grupo_codigo,
                        pr.gtin,
                        coalesce(pr.gtin_interno, false) AS gtin_interno,
                        p.retailer,
                        p.sku_id,
                        p.es_marketplace,
                        pr.raw_name,
                        p.selling_price,
                        f.marca_norm,
                        f.marca_madre,
                        f.combo,
                        f.al_peso,
                        f.unidades,
                        f.contenido_total,
                        f.contenido_unidad_base,
                        f.envase,
                        f.estado_ficha
                    FROM precios p
                    JOIN productos pr USING (retailer, sku_id)
                    LEFT JOIN fichas f USING (retailer, sku_id)
                    WHERE pr.gtin IS NOT NULL
                      AND p.selling_price IS NOT NULL
                      AND (
                          coalesce(pr.gtin_interno, false) = false
                          OR p.retailer IN ('metro', 'wong')
                      )
                ),
                agg AS (
                    SELECT
                        dt,
                        grupo_codigo,
                        any_value(gtin) AS gtin,
                        bool_or(gtin_interno) AS gtin_interno,
                        count(DISTINCT retailer) AS n_tiendas,
                        count(*) AS n_skus,
                        list(DISTINCT retailer ORDER BY retailer) AS tiendas,
                        min(selling_price) AS precio_min,
                        max(selling_price) AS precio_max,
                        ROUND((max(selling_price) - min(selling_price)) / NULLIF(min(selling_price), 0) * 100.0, 2) AS brecha_pct,
                        (
                            count(DISTINCT combo) > 1
                            OR count(DISTINCT al_peso) > 1
                            OR (count(DISTINCT contenido_unidad_base) > 1)
                            OR (
                                count(contenido_total) >= 2
                                AND (max(contenido_total) - min(contenido_total)) > 0.01 * greatest(max(contenido_total), 1.0)
                            )
                            OR (count(DISTINCT unidades) > 1)
                            OR (count(DISTINCT marca_madre) > 1)
                        ) AS tiene_conflicto_ficha
                    FROM base
                    GROUP BY dt, grupo_codigo
                    HAVING count(DISTINCT retailer) >= 2
                )
                SELECT * FROM agg
                """
            )

    con.close()
    return db_path, rejected


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verificar y abrir historial de datos en DuckDB")
    parser.add_argument("--repo", default=".", help="Ruta al repositorio (default: .)")
    args = parser.parse_args(argv)

    repo = Path(args.repo).resolve()
    db_path, rejected = open_history(repo)

    if rejected:
        print("Paquetes rechazados:", file=sys.stderr)
        for r in rejected:
            print(f"  - {r}", file=sys.stderr)

    if not db_path:
        print("No se encontraron datos en historial ni tablas locales.")
        return 1 if rejected else 0

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        tables = [r[0] for r in con.sql("SHOW TABLES").fetchall()]
        print(f"Historial abierto: {db_path.relative_to(repo) if db_path.is_relative_to(repo) else db_path}")

        if "precios" in tables:
            min_d, max_d, total = con.sql("SELECT min(dt), max(dt), count(*) FROM precios").fetchall()[0]
            print(f"Rango de fechas: {min_d} a {max_d} ({total} filas en precios)")
            print("Filas por retailer:")
            for ret, cnt in con.sql("SELECT retailer, count(*) FROM precios GROUP BY retailer ORDER BY retailer").fetchall():
                print(f"  - {ret}: {cnt}")

        if "productos" in tables:
            p_total = con.sql("SELECT count(*) FROM productos").fetchall()[0][0]
            print(f"Total productos únicos: {p_total}")

        print("\nEjemplo de consulta:")
        print('  duckdb.connect("data/historial.duckdb").sql("SELECT dt, retailer, sku_id, category_path, selling_price FROM precios WHERE selling_price IS NOT NULL LIMIT 5").show()')
    finally:
        con.close()

    return 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
