"""Universo de pares candidatos, puntajes, candados y zonas."""

from __future__ import annotations

import duckdb
import polars as pl

from scripts.referencia.baseline_v0 import GUARDS_SQL

ZONE_SQL = """
case
  when comparte_codigo and not ('c' in (g_marca, g_contenido, g_pack, g_envase)) then 'Z1'
  when comparte_codigo then 'Z2'
  when (g_marca = 'e' and g_contenido = 'e' and g_pack = 'e' and g_nucleo = 'igual' and g_envase <> 'c')
       and not (a.gtin is not null and b.gtin is not null) then 'Z3'
  when g_marca = 'e' and tfidf >= 0.6 and (g_contenido = 'c' or g_pack = 'c' or g_envase = 'c') then 'Z5'
  when not ('c' in (g_marca, g_contenido, g_pack, g_envase)) and tfidf >= 0.5 then 'Z4'
  else 'Z6'
end
"""


def load_features(con: duckdb.DuckDBPyConnection, feats: pl.DataFrame) -> None:
    """Crea la tabla f con id (entero estable: orden por retailer, sku_id) y key."""
    df_sorted = feats.sort(["retailer", "sku_id"])
    con.register("feats_view", df_sorted)
    con.execute(
        """
        create or replace table f as
        select
            row_number() over (order by retailer, sku_id) as id,
            retailer || ':' || sku_id as key,
            case retailer
                when 'tottus' then 1
                when 'plazavea' then 2
                when 'metro' then 3
                when 'wong' then 4
                else 5
            end as r_rank,
            *
        from feats_view
        """
    )
    con.unregister("feats_view")


def build_idf(con: duckdb.DuckDBPyConnection) -> dict[str, float]:
    """Trigramas de canon de los productos propios (sin marketplace).

    w = ln(N / df) + 1.
    """
    con.execute(
        """
        create or replace table g_own as
        select id, gram, count(*) as tf
        from (
            select id, unnest(list_transform(range(1, greatest(len(canon) - 1, 2)), lambda i: substr(canon, i, 3))) as gram
            from f
            where not mkt
        )
        group by id, gram;

        create or replace table idf_tbl as
        select
            gram,
            ln((select count(distinct id) from g_own) / count(distinct id)::double) + 1.0 as w
        from g_own
        group by gram;

        create or replace table gw_own as
        select g.id, g.gram, g.tf * idf.w as w
        from g_own g
        join idf_tbl idf using (gram);

        create or replace table gn_own as
        select id, sqrt(sum(w * w)) as n
        from gw_own
        group by id;
        """
    )
    rows = con.sql("select gram, w from idf_tbl").fetchall()
    return {gram: float(w) for gram, w in rows}


def score_pairs(
    con: duckdb.DuckDBPyConnection, pairs_table: str, idf: dict[str, float]
) -> None:
    """Crea <pairs_table>_s con tfidf, jw, jac, los candados g_* de GUARDS_SQL,

    comparte_codigo, en_blocking, zona, pareja y categoria.
    Es el único camino de cálculo de puntajes.
    """
    # 1. Distinct IDs involved in pairs_table
    con.execute(
        f"""
        create or replace table cur_ids as
        select distinct a_id as id from {pairs_table}
        union
        select distinct b_id as id from {pairs_table};

        create or replace table cur_g as
        select f.id, unnest(list_transform(range(1, greatest(len(f.canon) - 1, 2)), lambda i: substr(f.canon, i, 3))) as gram, count(*) as tf
        from f
        join cur_ids using (id)
        group by f.id, gram;

        create or replace table cur_gw as
        select g.id, g.gram, g.tf * coalesce(w.w, 1.0) as w
        from cur_g g
        left join idf_tbl w using (gram);

        create or replace table cur_gn as
        select id, sqrt(sum(w * w)) as n
        from cur_gw
        group by id;

        create or replace table cur_sc as
        select
            p.a_id,
            p.b_id,
            coalesce(x.cos, 0.0) as tfidf
        from {pairs_table} p
        left join (
            select
                p.a_id,
                p.b_id,
                sum(x.w * y.w) / (any_value(na.n) * any_value(nb.n)) as cos
            from {pairs_table} p
            join cur_gw x on x.id = p.a_id
            join cur_gw y on y.id = p.b_id and y.gram = x.gram
            join cur_gn na on na.id = p.a_id
            join cur_gn nb on nb.id = p.b_id
            group by p.a_id, p.b_id
        ) x using (a_id, b_id);
        """
    )

    con.execute(
        f"""
        create or replace table {pairs_table}_s as
        select
            sc.a_id,
            sc.b_id,
            a.retailer as a_retailer,
            a.sku_id as a_sku_id,
            b.retailer as b_retailer,
            b.sku_id as b_sku_id,
            sc.tfidf,
            jaro_winkler_similarity(a.canon, b.canon) as jw,
            len(list_intersect(a.core_tokens, b.core_tokens)) / greatest(len(list_distinct(list_concat(a.core_tokens, b.core_tokens))), 1)::double as jac,
            {GUARDS_SQL},
            (
                a.gtin is not null and b.gtin is not null and a.gtin = b.gtin
                and a.retailer <> b.retailer
                and (
                    (coalesce(a.gtin_interno, false) = false and coalesce(b.gtin_interno, false) = false)
                    or (a.retailer in ('metro', 'wong') and b.retailer in ('metro', 'wong'))
                )
            ) as comparte_codigo,
            (
                not a.mkt and not b.mkt and a.retailer <> b.retailer and (
                    (a.brand_key <> '' and a.brand_key = b.brand_key)
                    or (
                        len(list_intersect(a.core_tokens, b.core_tokens)) >= 1
                        and a.c_unit is not null and b.c_unit is not null
                        and a.c_unit = b.c_unit and a.c_qty = b.c_qty
                    )
                    or (len(list_intersect(a.core_tokens, b.core_tokens)) >= 2)
                )
            ) as en_blocking,
            case
                when a.mkt or b.mkt then 'marketplace'
                when a.retailer = 'tottus' then 'tottus-otras'
                when a.retailer = 'plazavea' then 'plazavea-cencosud'
                else 'metro-wong'
            end as pareja,
            a.macro as categoria,
            {ZONE_SQL} as zona
        from cur_sc sc
        join f a on a.id = sc.a_id
        join f b on b.id = sc.b_id;
        """
    )


def build_universe(
    con: duckdb.DuckDBPyConnection, feats: pl.DataFrame
) -> dict[str, int]:
    """Crea la tabla pares procesando por pareja de tiendas para acotar la memoria."""
    load_features(con, feats)
    idf = build_idf(con)

    # 1. Pares con comparte_codigo (incluye marketplace)
    con.execute(
        """
        create or replace table code_pairs as
        select a.id as a_id, b.id as b_id
        from f a
        join f b on a.gtin = b.gtin
            and a.gtin is not null
            and a.retailer <> b.retailer
            and a.r_rank < b.r_rank
            and (
                (coalesce(a.gtin_interno, false) = false and coalesce(b.gtin_interno, false) = false)
                or (a.retailer in ('metro', 'wong') and b.retailer in ('metro', 'wong'))
            );
        """
    )

    # Pre-calcular tokens de productos propios
    con.execute(
        """
        create or replace table tk_own as
        select id, retailer, r_rank, c_unit, c_qty, unnest(core_tokens) as tok
        from f
        where not mkt;
        """
    )

    STORE_PAIRS = [
        ("tottus", "plazavea"),
        ("tottus", "metro"),
        ("tottus", "wong"),
        ("plazavea", "metro"),
        ("plazavea", "wong"),
        ("metro", "wong"),
    ]

    con.execute("create or replace table cand_all (a_id bigint, b_id bigint)")
    con.execute("insert into cand_all select a_id, b_id from code_pairs")

    for ra, rb in STORE_PAIRS:
        con.execute(
            f"""
            create or replace table cand_block_pair as
            select a.id as a_id, b.id as b_id
            from f a
            join f b on a.retailer = '{ra}' and b.retailer = '{rb}'
                and not a.mkt and not b.mkt
                and a.brand_key = b.brand_key and a.brand_key <> ''
            union
            select distinct x.id as a_id, y.id as b_id
            from tk_own x
            join tk_own y on x.retailer = '{ra}' and y.retailer = '{rb}'
                and x.tok = y.tok and x.c_unit = y.c_unit and x.c_qty = y.c_qty
            where x.c_unit is not null
            union
            select x.id as a_id, y.id as b_id
            from tk_own x
            join tk_own y on x.retailer = '{ra}' and y.retailer = '{rb}'
                and x.tok = y.tok
            group by x.id, y.id
            having count(*) >= 2;

            insert into cand_all
            select c.a_id, c.b_id
            from cand_block_pair c
            join f a on a.id = c.a_id
            join f b on b.id = c.b_id
            where a.gtin is null or b.gtin is null or a.gtin <> b.gtin;
            """
        )

    con.execute("create or replace table cand_universe as select distinct a_id, b_id from cand_all")
    score_pairs(con, "cand_universe", idf)

    con.execute(
        """
        create or replace table pares as
        select * from cand_universe_s;
        """
    )

    rows = con.sql("select zona, count(*) from pares group by zona").fetchall()
    return {z: int(c) for z, c in rows}
