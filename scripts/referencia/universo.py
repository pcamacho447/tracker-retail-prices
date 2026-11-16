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
    # Ensure stable ordering
    df_sorted = feats.sort(["retailer", "sku_id"])
    con.register("feats_view", df_sorted)
    con.execute(
        """
        create or replace table f as
        select
            row_number() over (order by retailer, sku_id) as id,
            retailer || ':' || sku_id as key,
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
    # Register idf table if not exists or update it
    con.execute(
        """
        create or replace table idf_weights as
        select * from idf_tbl;
        """
    )

    # 1. Distinct IDs involved in pairs_table
    con.execute(
        f"""
        create or replace table cur_ids as
        select distinct a_id as id from {pairs_table}
        union
        select distinct b_id as id from {pairs_table};

        create or replace table cur_g as
        select id, gram, count(*) as tf
        from (
            select f.id, unnest(list_transform(range(1, greatest(len(f.canon) - 1, 2)), lambda i: substr(f.canon, i, 3))) as gram
            from f
            join cur_ids using (id)
        )
        group by id, gram;

        create or replace table cur_gw as
        select g.id, g.gram, g.tf * coalesce(w.w, 1.0) as w
        from cur_g g
        left join idf_weights w using (gram);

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

    # Now calculate similarities, guards, comparte_codigo, en_blocking, pareja, categoria, zona
    # Pareja definition:
    # marketplace, si algún lado es del marketplace;
    # tottus-otras, si a es Tottus;
    # plazavea-cencosud, si a es Plaza Vea;
    # metro-wong, en otro caso.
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
    """Crea la tabla pares con todos los pares de la población y devuelve la cuenta por zona."""
    load_features(con, feats)
    idf = build_idf(con)

    # Retailer order for pair orientation: tottus > plazavea > metro > wong
    # We assign priority rank: tottus: 1, plazavea: 2, metro: 3, wong: 4
    con.execute(
        """
        create or replace table f_ranked as
        select
            *,
            case retailer
                when 'tottus' then 1
                when 'plazavea' then 2
                when 'metro' then 3
                when 'wong' then 4
                else 5
            end as r_rank
        from f;

        -- 1. Candidates with comparte_codigo (including marketplace)
        -- a has strictly higher priority than b (r_rank < r_rank)
        create or replace table code_pairs as
        select a.id as a_id, b.id as b_id
        from f_ranked a
        join f_ranked b on a.gtin = b.gtin
            and a.gtin is not null
            and a.retailer <> b.retailer
            and a.r_rank < b.r_rank
            and (
                (coalesce(a.gtin_interno, false) = false and coalesce(b.gtin_interno, false) = false)
                or (a.retailer in ('metro', 'wong') and b.retailer in ('metro', 'wong'))
            );

        -- 2. Candidates with en_blocking (only own products, not marketplace)
        -- tokens table for own products
        create or replace table tk_own as
        select id, r_rank, c_unit, c_qty, unnest(core_tokens) as tok
        from f_ranked
        where not mkt;

        create or replace table block_pairs as
        select a.id as a_id, b.id as b_id
        from f_ranked a
        join f_ranked b on a.r_rank < b.r_rank and a.brand_key = b.brand_key and a.brand_key <> ''
        where not a.mkt and not b.mkt
        union
        select distinct x.id as a_id, y.id as b_id
        from tk_own x
        join tk_own y on x.r_rank < y.r_rank and x.tok = y.tok and x.c_unit = y.c_unit and x.c_qty = y.c_qty
        where x.c_unit is not null
        union
        select x.id as a_id, y.id as b_id
        from tk_own x
        join tk_own y on x.r_rank < y.r_rank and x.tok = y.tok
        group by x.id, y.id
        having count(*) >= 2;

        -- Combined candidate pairs
        create or replace table cand_universe as
        select a_id, b_id from code_pairs
        union
        select a_id, b_id from block_pairs;
        """
    )

    score_pairs(con, "cand_universe", idf)

    con.execute(
        """
        create or replace table pares as
        select * from cand_universe_s;
        """
    )

    rows = con.sql("select zona, count(*) from pares group by zona").fetchall()
    return {z: int(c) for z, c in rows}
