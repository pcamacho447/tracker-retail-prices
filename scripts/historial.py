from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import duckdb

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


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


def _extract_best_promo(
    promos: list[str] | tuple[str, ...] | None,
    selling_price: float | None,
) -> tuple[str | None, int | None, float | None]:
    """Evalúa la lista de textos promocionales y devuelve la mejor promo multicombo."""
    if not promos or selling_price is None or selling_price <= 0:
        return None, None, None
    from scripts.matching.promociones import parse_promocion_texto

    best = None
    for txt in promos:
        parsed = parse_promocion_texto(txt, float(selling_price))
        if parsed is not None:
            if best is None or parsed.precio_unitario_efectivo < best.precio_unitario_efectivo:
                best = parsed
    if best is None:
        return None, None, None
    return best.tipo_promo, int(best.unidades), float(best.precio_unitario_efectivo)


def build_promo_lookup_table(con: duckdb.DuckDBPyConnection) -> bool:
    """Materializa `_promo_lookup` desde `precios.promociones` usando `parse_promocion_texto`."""
    cols = {str(r[0]) for r in con.execute("DESCRIBE precios").fetchall()}
    if "promociones" not in cols:
        return False

    import pyarrow as pa

    distinct_rows = con.execute(
        """
        SELECT DISTINCT promociones, selling_price
        FROM precios
        WHERE promociones IS NOT NULL
          AND len(promociones) > 0
          AND selling_price IS NOT NULL
          AND selling_price > 0
        """
    ).fetchall()

    p_lists: list[list[str]] = []
    s_prices: list[float] = []
    tipos: list[str | None] = []
    unidades: list[int | None] = []
    eff_prices: list[float | None] = []

    for promos, sp in distinct_rows:
        tipo, unid, eff = _extract_best_promo(promos, sp)
        if tipo is not None:
            p_lists.append(list(promos))
            s_prices.append(float(sp))
            tipos.append(tipo)
            unidades.append(unid)
            eff_prices.append(eff)

    tbl = pa.Table.from_arrays(
        [
            pa.array(p_lists, type=pa.list_(pa.string())),
            pa.array(s_prices, type=pa.float64()),
            pa.array(tipos, type=pa.string()),
            pa.array(unidades, type=pa.int32()),
            pa.array(eff_prices, type=pa.float64()),
        ],
        names=["promociones", "selling_price", "promo_tipo", "promo_unidades", "precio_efectivo_promo"],
    )
    con.register("_tmp_promo_arrow", tbl)
    try:
        con.execute("CREATE OR REPLACE TABLE _promo_lookup AS SELECT * FROM _tmp_promo_arrow")
    finally:
        con.unregister("_tmp_promo_arrow")
    return True


def define_mismo_producto_view(con: duckdb.DuckDBPyConnection) -> None:
    """Define la vista Gold mismo_producto excluyendo marketplace y deduplicando por tienda."""
    cols = {str(r[0]) for r in con.execute("DESCRIBE precios").fetchall()}
    tables = {str(r[0]) for r in con.execute("SHOW TABLES").fetchall()}
    has_promo = "_promo_lookup" in tables or build_promo_lookup_table(con)
    mkt_clause = "AND NOT COALESCE(p.es_marketplace, false)" if "es_marketplace" in cols else ""
    promo_join = (
        "LEFT JOIN _promo_lookup pl ON p.promociones = pl.promociones AND p.selling_price = pl.selling_price"
        if has_promo and "promociones" in cols
        else ""
    )
    promo_inner_sel = (
        """
                min(pl.precio_efectivo_promo) AS retailer_promo_price,
                arg_min(pl.promo_tipo, pl.precio_efectivo_promo) AS retailer_promo_tipo,
                arg_min(pl.promo_unidades, pl.precio_efectivo_promo) AS retailer_promo_unidades,"""
        if promo_join
        else """
                CAST(NULL AS DOUBLE) AS retailer_promo_price,
                CAST(NULL AS VARCHAR) AS retailer_promo_tipo,
                CAST(NULL AS INTEGER) AS retailer_promo_unidades,"""
    )
    con.execute(
        f"""
        CREATE OR REPLACE VIEW mismo_producto AS
        WITH per_retailer AS (
            SELECT
                p.dt,
                b.trade_item_id,
                any_value(ti.brand) AS marca_norm,
                any_value(ti.commercial_description) AS commercial_description,
                any_value(ti.estado) AS estado_trade_item,
                p.retailer,
                min(p.selling_price) AS retailer_price,
                count(*) AS skus_tienda,
                list(DISTINCT b.match_method) AS metodos_tienda,{promo_inner_sel}
            FROM precios p
            JOIN bridge_sku_trade_item b USING (retailer, sku_id)
            JOIN dim_trade_item ti ON ti.trade_item_id = b.trade_item_id
            {promo_join}
            WHERE p.selling_price IS NOT NULL
              AND p.selling_price > 0
              {mkt_clause}
            GROUP BY p.dt, b.trade_item_id, p.retailer
        )
        SELECT
            dt,
            trade_item_id,
            any_value(marca_norm) AS marca_norm,
            any_value(commercial_description) AS descripcion_canonica,
            any_value(estado_trade_item) AS estado_trade_item,
            count(DISTINCT retailer) AS n_tiendas,
            CAST(sum(skus_tienda) AS BIGINT) AS n_skus,
            list(DISTINCT retailer ORDER BY retailer) AS tiendas,
            list_sort(list_distinct(flatten(list(metodos_tienda)))) AS niveles_match,
            min(retailer_price) AS precio_min,
            max(retailer_price) AS precio_max,
            ROUND((max(retailer_price) - min(retailer_price)) / NULLIF(min(retailer_price), 0) * 100.0, 2) AS brecha_pct,
            false AS tiene_conflicto_ficha,
            arg_min(retailer_promo_tipo, retailer_promo_price) AS promo_tipo,
            arg_min(retailer_promo_unidades, retailer_promo_price) AS promo_unidades,
            min(retailer_promo_price) AS precio_efectivo_promo
        FROM per_retailer
        GROUP BY dt, trade_item_id
        HAVING count(DISTINCT retailer) >= 2
        """
    )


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

    id_dir = repo / "data" / "tablas" / "identidad"
    ti_file = id_dir / "dim_trade_item.parquet"
    br_file = id_dir / "bridge_sku_trade_item_vigente.parquet"
    gtin_id_file = id_dir / "trade_item_gtin.parquet"
    cg_file = id_dir / "dim_comparison_group.parquet"
    bcg_file = id_dir / "bridge_trade_item_comparison_group.parquet"
    has_identidad = ti_file.exists() and br_file.exists()
    has_comparison_groups = cg_file.exists() and bcg_file.exists()

    if not precios_files and not productos_files and not has_kpis and not has_fichas and not has_identidad:
        if db_path.exists():
            db_path.unlink()
        return None, rejected

    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_db_path = db_path.with_suffix(".duckdb.tmp")
    if tmp_db_path.exists():
        tmp_db_path.unlink()

    con = duckdb.connect(str(tmp_db_path))

    has_promo_lookup = False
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
        has_promo_lookup = build_promo_lookup_table(con)
        from scripts.analisis.segmentacion_campana import define_campaign_views
        from scripts.analisis.auditoria_descuentos import define_auditoria_ofertas_view
        define_campaign_views(con)
        define_auditoria_ofertas_view(con)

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
            promo_pu_join = (
                "LEFT JOIN _promo_lookup pl ON p.promociones = pl.promociones AND p.selling_price = pl.selling_price"
                if has_promo_lookup
                else ""
            )
            promo_pu_cols = (
                "pl.promo_tipo, pl.promo_unidades, pl.precio_efectivo_promo"
                if has_promo_lookup
                else "CAST(NULL AS VARCHAR) AS promo_tipo, CAST(NULL AS INTEGER) AS promo_unidades, CAST(NULL AS DOUBLE) AS precio_efectivo_promo"
            )
            pu_cols = {str(r[0]) for r in con.execute("DESCRIBE precios").fetchall()}
            fichas_cols = {str(r[0]) for r in con.execute("DESCRIBE fichas").fetchall()}
            pu_mkt_clause = "WHERE NOT COALESCE(p.es_marketplace, false)" if "es_marketplace" in pu_cols else ""
            taxo_cols = (
                "coalesce(f.clase_taxonomia, 'fmcg_valido') AS clase_taxonomia, "
                "coalesce(f.es_fmcg_core, true) AS es_fmcg_core, "
                "f.motivo_taxonomia"
                if {"clase_taxonomia", "es_fmcg_core", "motivo_taxonomia"} <= fichas_cols
                else "'fmcg_valido' AS clase_taxonomia, true AS es_fmcg_core, CAST(NULL AS VARCHAR) AS motivo_taxonomia"
            )
            con.execute(
                f"""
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
                    END AS precio_por_unidad_base,
                    {taxo_cols},
                    {promo_pu_cols}
                FROM precios p
                LEFT JOIN fichas f USING (retailer, sku_id)
                {promo_pu_join}
                {pu_mkt_clause}
                """
            )
            if productos_files:
                from scripts.analisis.plausibilidad import define_plausibilidad_views
                define_plausibilidad_views(con)

        if precios_files and productos_files and not has_identidad:
            fallback_promo_join = (
                "LEFT JOIN _promo_lookup pl ON p.promociones = pl.promociones AND p.selling_price = pl.selling_price"
                if has_promo_lookup
                else ""
            )
            fallback_promo_inner = (
                "pl.promo_tipo, pl.promo_unidades, pl.precio_efectivo_promo,"
                if has_promo_lookup
                else "CAST(NULL AS VARCHAR) AS promo_tipo, CAST(NULL AS INTEGER) AS promo_unidades, CAST(NULL AS DOUBLE) AS precio_efectivo_promo,"
            )
            mp_cols = {str(r[0]) for r in con.execute("DESCRIBE precios").fetchall()}
            mp_mkt_clause = "AND NOT coalesce(p.es_marketplace, false)" if "es_marketplace" in mp_cols else ""
            con.execute(
                f"""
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
                        {fallback_promo_inner}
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
                    {fallback_promo_join}
                    WHERE pr.gtin IS NOT NULL
                      AND p.selling_price IS NOT NULL
                      {mp_mkt_clause}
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
                        ) AS tiene_conflicto_ficha,
                        arg_min(promo_tipo, precio_efectivo_promo) AS promo_tipo,
                        arg_min(promo_unidades, precio_efectivo_promo) AS promo_unidades,
                        min(precio_efectivo_promo) AS precio_efectivo_promo,
                        any_value(marca_norm) AS marca_norm,
                        any_value(raw_name) AS descripcion_canonica
                    FROM base
                    GROUP BY dt, grupo_codigo
                    HAVING count(DISTINCT retailer) >= 2
                )
                SELECT * FROM agg
                """
            )

    if has_identidad:
        con.execute(
            f"""
            CREATE VIEW dim_trade_item AS
            SELECT * FROM read_parquet('{ti_file.as_posix()}')
            """
        )
        con.execute(
            f"""
            CREATE VIEW bridge_sku_trade_item AS
            SELECT * FROM read_parquet('{br_file.as_posix()}')
            """
        )
        if gtin_id_file.exists():
            con.execute(
                f"""
                CREATE VIEW trade_item_gtin AS
                SELECT * FROM read_parquet('{gtin_id_file.as_posix()}')
                """
            )
        if precios_files:
            define_mismo_producto_view(con)
        if has_comparison_groups:
            con.execute(
                f"""
                CREATE VIEW dim_comparison_group AS
                SELECT * FROM read_parquet('{cg_file.as_posix()}')
                """
            )
            con.execute(
                f"""
                CREATE VIEW bridge_trade_item_comparison_group AS
                SELECT * FROM read_parquet('{bcg_file.as_posix()}')
                """
            )
            if precios_files and has_fichas:
                con.execute(
                    """
                    CREATE VIEW equivalentes AS
                    WITH raw_base AS (
                        SELECT
                            pu.dt,
                            cg.comparison_group_id,
                            cg.group_code,
                            cg.category_id,
                            cg.group_description,
                            cg.comparison_unit,
                            b.trade_item_id,
                            ti.brand AS marca_norm,
                            ti.commercial_description AS descripcion_canonica,
                            pu.retailer,
                            pu.sku_id,
                            pu.selling_price,
                            pu.card_price,
                            pu.promo_tipo,
                            pu.promo_unidades,
                            pu.precio_efectivo_promo,
                            coalesce(pu.contenido_total, ti.contenido_total) AS contenido_total,
                            coalesce(pu.contenido_unidad_base, ti.contenido_unidad_base) AS contenido_unidad_base,
                            cg.comparison_unit AS medida_base,
                            CASE
                                WHEN coalesce(pu.combo, false) OR coalesce(ti.combo, false) THEN NULL
                                WHEN pu.selling_price IS NULL OR pu.selling_price <= 0 THEN NULL
                                WHEN cg.comparison_unit = 'u' THEN
                                    CASE
                                        WHEN pu.medida_base = 'u' AND pu.precio_por_unidad_base IS NOT NULL THEN pu.precio_por_unidad_base
                                        WHEN coalesce(pu.unidades, ti.pack_units) > 0 THEN ROUND(pu.selling_price / coalesce(pu.unidades, ti.pack_units), 4)
                                        ELSE NULL
                                    END
                                WHEN cg.comparison_unit = 'kg' THEN
                                    CASE
                                        WHEN pu.medida_base = 'kg' AND pu.precio_por_unidad_base IS NOT NULL THEN pu.precio_por_unidad_base
                                        WHEN cg.group_code LIKE 'yogurt:%' AND pu.medida_base = 'L' AND pu.precio_por_unidad_base IS NOT NULL THEN pu.precio_por_unidad_base
                                        WHEN cg.group_code LIKE 'salsas_cremas:%' AND pu.medida_base = 'L' AND pu.precio_por_unidad_base IS NOT NULL THEN pu.precio_por_unidad_base
                                        WHEN ti.contenido_total IS NOT NULL AND ti.contenido_total > 0 AND ti.contenido_unidad_base = 'g' THEN ROUND(pu.selling_price / (ti.contenido_total / 1000.0), 4)
                                        ELSE NULL
                                    END
                                WHEN cg.comparison_unit = 'L' THEN
                                    CASE
                                        WHEN pu.medida_base = 'L' AND pu.precio_por_unidad_base IS NOT NULL THEN pu.precio_por_unidad_base
                                        WHEN cg.group_code LIKE 'pasta_dental:%' AND pu.medida_base = 'kg' AND pu.precio_por_unidad_base IS NOT NULL THEN ROUND(pu.precio_por_unidad_base * 1.30, 4)
                                        WHEN cg.group_code LIKE 'desodorante:%' AND pu.medida_base = 'kg' AND pu.precio_por_unidad_base IS NOT NULL THEN pu.precio_por_unidad_base
                                        WHEN ti.contenido_total IS NOT NULL AND ti.contenido_total > 0 AND ti.contenido_unidad_base = 'ml' THEN ROUND(pu.selling_price / (ti.contenido_total / 1000.0), 4)
                                        WHEN cg.group_code LIKE 'pasta_dental:%' AND ti.contenido_total IS NOT NULL AND ti.contenido_total > 0 AND ti.contenido_unidad_base = 'g' THEN ROUND(pu.selling_price / ((ti.contenido_total / 1.30) / 1000.0), 4)
                                        WHEN cg.group_code LIKE 'desodorante:%' AND ti.contenido_total IS NOT NULL AND ti.contenido_total > 0 AND ti.contenido_unidad_base = 'g' THEN ROUND(pu.selling_price / (ti.contenido_total / 1000.0), 4)
                                        ELSE NULL
                                    END
                                ELSE NULL
                            END AS precio_por_unidad_base
                        FROM precio_unitario pu
                        JOIN bridge_sku_trade_item b USING (retailer, sku_id)
                        JOIN dim_trade_item ti ON ti.trade_item_id = b.trade_item_id
                        JOIN bridge_trade_item_comparison_group bcg ON bcg.trade_item_id = b.trade_item_id
                        JOIN dim_comparison_group cg ON cg.comparison_group_id = bcg.comparison_group_id
                        WHERE NOT coalesce(pu.es_marketplace, false)
                          AND coalesce(pu.estado_ficha, '') <> 'ambiguo'
                    ),
                    base AS (
                        SELECT * FROM raw_base WHERE precio_por_unidad_base IS NOT NULL
                    ),
                    grp AS (
                        SELECT
                            dt,
                            comparison_group_id,
                            count(DISTINCT retailer) AS n_tiendas_grupo,
                            count(DISTINCT marca_norm) AS n_marcas_grupo,
                            count(DISTINCT trade_item_id) AS n_productos_grupo,
                            min(precio_por_unidad_base) AS min_precio_unidad_grupo
                        FROM base
                        GROUP BY dt, comparison_group_id
                    )
                    SELECT
                        b.*,
                        g.n_tiendas_grupo,
                        g.n_marcas_grupo,
                        g.n_productos_grupo,
                        g.min_precio_unidad_grupo,
                        ROUND(
                            (b.precio_por_unidad_base - g.min_precio_unidad_grupo)
                            / NULLIF(g.min_precio_unidad_grupo, 0) * 100.0,
                            2
                        ) AS brecha_vs_barato_pct,
                        DENSE_RANK() OVER (
                            PARTITION BY b.dt, b.comparison_group_id
                            ORDER BY b.precio_por_unidad_base ASC
                        ) AS rank_barato_en_grupo
                    FROM base b
                    JOIN grp g USING (dt, comparison_group_id)
                    """
                )

    con.close()
    tmp_db_path.replace(db_path)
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
