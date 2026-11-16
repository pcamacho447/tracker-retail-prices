"""Medición 4 (consolidada): extracción v0 corregida + candados de tres estados + similitudes + caso Tottus.
Solo usa Polars 2.1, DuckDB 2.0 y la librería estándar. No escribe en el repositorio.
Uso: python -I bench4_final.py <main_checkout> <scratch_dir>
"""
import sys
import time

import duckdb
import polars as pl

M, S = sys.argv[1], sys.argv[2]
con = duckdb.connect()
con.execute("set threads=16")
df = con.sql(
    f"""
    select p.retailer, p.sku_id, coalesce(p.es_marketplace, false) as mkt, p.departamento,
           pr.raw_name, pr.brand, pr.category_path, pr.gtin, pr.gtin_interno
    from read_parquet('{M}/data/tablas/precios/dt=2026-11-15.parquet') p
    join read_parquet('{M}/data/tablas/productos/2026-11_2026-12.parquet') pr using (retailer, sku_id)
    """
).pl()

NUM = r"(\d+(?:\.\d+)?)"
MV = r"(kg|kilos?|grs?|gs?|gramos?|mg|ml|lts?|l|litros?|cc|cl|oz|mts?|metros?|m|cm)"
CU = r"(unidades|unidad|unid|unds?|uds?|un|u|pzas?|piezas?|rollos?|hojas?|sobres?|tabletas?|capsulas?|panales?|filtrantes?|sachets?)"
RE_MULT = rf"\b(\d+)\s?x\s?{NUM}\s?{MV}\b"
RE_CONTENT = rf"\b{NUM}\s?{MV}\b"
RE_COUNT = rf"\b(\d+)\s?{CU}\b"
RE_PACKN = r"\b(?:pack|paquete)\s?(?:x\s?|de\s)?(\d+)\b|\b(\d+)\s?pack\b|\bx\s?(\d+)\b"
PACK_WORDS = {"sixpack": 6, "six pack": 6, "tripack": 3, "tri pack": 3, "twopack": 2, "two pack": 2,
              "duopack": 2, "duo pack": 2, "bipack": 2, "fourpack": 4, "four pack": 4, "twelve pack": 12}
STOP = ["de", "del", "la", "el", "los", "las", "y", "en", "para", "a", "sabor", "x", "",
        "botella", "bolsa", "lata", "caja", "paquete", "pack", "frasco", "doypack", "pote", "envase",
        "sobre", "bandeja", "tetrapak", "sachet", "tarro", "vaso", "barra", "display", "und", "un",
        "sixpack", "tripack", "twopack", "fourpack", "six", "empaque", "tubo", "blister"]
FACT = {"kg": ("g", 1000.0), "kilo": ("g", 1000.0), "kilos": ("g", 1000.0), "g": ("g", 1.0), "gr": ("g", 1.0),
        "grs": ("g", 1.0), "gs": ("g", 1.0), "gramo": ("g", 1.0), "gramos": ("g", 1.0), "mg": ("g", 0.001),
        "l": ("ml", 1000.0), "lt": ("ml", 1000.0), "lts": ("ml", 1000.0), "litro": ("ml", 1000.0),
        "litros": ("ml", 1000.0), "ml": ("ml", 1.0), "cc": ("ml", 1.0), "cl": ("ml", 10.0), "oz": ("oz", 1.0),
        "m": ("m", 1.0), "mt": ("m", 1.0), "mts": ("m", 1.0), "metro": ("m", 1.0), "metros": ("m", 1.0), "cm": ("m", 0.01)}


def norm(e: pl.Expr) -> pl.Expr:
    return (
        e.fill_null("").str.to_lowercase().str.normalize("NFKD").str.replace_all(r"\p{Mn}", "")
        .str.replace_all(r"(\d)[.,](\d)", "${1}_${2}").str.replace_all(r"[^a-z0-9_]+", " ")
        .str.replace_all("_", ".", literal=True).str.replace_all(r"\s+", " ").str.strip_chars()
    )


def pipeline(lf: pl.LazyFrame) -> pl.LazyFrame:
    lf = lf.with_columns(name_norm=norm(pl.col("raw_name")), brand_norm=norm(pl.col("brand")))
    lf = lf.with_columns(
        brand_key=pl.col("brand_norm").str.replace_all(" ", "", literal=True),
        mult=pl.col("name_norm").str.extract_groups(RE_MULT),
        cont=pl.col("name_norm").str.extract_groups(RE_CONTENT),
        cnt=pl.col("name_norm").str.extract(RE_COUNT, 1).cast(pl.Int64, strict=False),
        name_rest=pl.col("name_norm").str.replace_all(RE_MULT, " ").str.replace_all(RE_CONTENT, " ").str.replace_all(RE_COUNT, " "),
    )
    pack_word = pl.lit(None, dtype=pl.Int64)
    for w, n in PACK_WORDS.items():
        pack_word = pl.when(pl.col("name_norm").str.contains(rf"\b{w}\b")).then(pl.lit(n)).otherwise(pack_word)
    packn = pl.col("name_rest").str.extract_groups(RE_PACKN)
    raw_unit = pl.coalesce(pl.col("mult").struct[2], pl.col("cont").struct[1])
    lf = lf.with_columns(
        c_val=pl.coalesce(pl.col("mult").struct[1], pl.col("cont").struct[0]).cast(pl.Float64, strict=False),
        c_unit=raw_unit.replace_strict({k: v[0] for k, v in FACT.items()}, default=None, return_dtype=pl.String),
        c_fact=raw_unit.replace_strict({k: v[1] for k, v in FACT.items()}, default=None, return_dtype=pl.Float64),
        pack_stated=pl.coalesce(
            pl.col("mult").struct[0].cast(pl.Int64, strict=False), pack_word,
            packn.struct[0].cast(pl.Int64, strict=False), packn.struct[1].cast(pl.Int64, strict=False),
            packn.struct[2].cast(pl.Int64, strict=False),
        ),
    )
    lf = lf.with_columns(
        c_qty=(pl.col("c_val") * pl.col("c_fact")).round(3),  # contenido por unidad, en g / ml / m / oz
        # con contenido: el conteo es multipack; sin contenido: el conteo son piezas
        n_pack=pl.when(pl.col("c_unit").is_not_null()).then(pl.coalesce("pack_stated", "cnt", pl.lit(1))).otherwise(pl.col("pack_stated")),
        piezas=pl.when(pl.col("c_unit").is_null()).then(pl.col("cnt")).otherwise(None),
    )
    lf = lf.with_columns(
        rest_tokens=pl.col("name_rest").str.split(" ").list.set_difference(pl.col("brand_norm").str.split(" ")),
    ).with_columns(
        core_tokens=pl.col("rest_tokens").list.set_difference(pl.lit(STOP)).list.unique().list.sort(),
    ).with_columns(
        core_key=pl.col("core_tokens").list.join(" "),
        # texto canónico: marca + nombre sin marca (Tottus no escribe la marca en el nombre)
        canon=pl.concat_str([pl.col("brand_norm"), pl.col("core_tokens").list.join(" ")], separator=" "),
        head=pl.col("name_norm").str.extract(r"^([a-z]+)", 1),
    )
    return lf.drop("mult", "cont", "rest_tokens", "c_val", "c_fact")


ts = []
for _ in range(5):
    t = time.perf_counter()
    out = pipeline(df.lazy()).collect()
    ts.append(time.perf_counter() - t)
print(f"[extracción v0] {out.height} filas, mediana {sorted(ts)[2]:.3f}s")
own = out.filter(~pl.col("mkt"))
print(out.group_by("retailer", "mkt").agg(
    n=pl.len(),
    con_contenido=pl.col("c_unit").is_not_null().mean().round(3),
    solo_piezas=pl.col("piezas").is_not_null().mean().round(3),
    sin_medida=(pl.col("c_unit").is_null() & pl.col("piezas").is_null()).mean().round(3),
    multipack=(pl.col("n_pack") > 1).mean().round(3),
).sort("retailer", "mkt"))
out.write_parquet(f"{S}/features4.parquet")

# ====================================================================== DuckDB
con.execute(f"create table f as select *, row_number() over () as id from read_parquet('{S}/features4.parquet') where not mkt")
q = lambda s: con.sql(s).fetchall()

GUARDS = """
  case when a.brand_key = '' or b.brand_key = '' then 'u' when a.brand_key = b.brand_key then 'e' else 'c' end as g_marca,
  case when a.c_unit is null or b.c_unit is null then 'u' when a.c_unit = b.c_unit and a.c_qty = b.c_qty then 'e' else 'c' end as g_contenido,
  case when a.n_pack is not null and b.n_pack is not null then (case when a.n_pack = b.n_pack then 'e' else 'c' end)
       when a.piezas is not null and b.piezas is not null then (case when a.piezas = b.piezas then 'e' else 'c' end)
       else 'u' end as g_pack,
  case when a.core_key = b.core_key then 'igual'
       when list_has_all(a.core_tokens, b.core_tokens) or list_has_all(b.core_tokens, a.core_tokens) then 'subconjunto'
       else 'difiere' end as g_nucleo
"""


def build(tag, qcond, ccond):
    """Arma consultas Q, corpus C, candidatos por blocking y puntajes. Devuelve tiempos."""
    tm = {}
    t = time.perf_counter()
    con.execute(f"""
    create or replace table Q as select * from f a where {qcond};
    create or replace table C as select * from f b where {ccond};
    create or replace table tkq as select id, c_unit, c_qty, unnest(core_tokens) tok from Q;
    create or replace table tkc as select id, c_unit, c_qty, unnest(core_tokens) tok from C;
    create or replace table cand as
      select a.id a_id, b.id b_id from Q a join C b on a.brand_key = b.brand_key and a.brand_key <> ''
      union select distinct x.id, y.id from tkq x join tkc y on x.tok = y.tok and x.c_unit = y.c_unit and x.c_qty = y.c_qty
      union select x.id, y.id from tkq x join tkc y on x.tok = y.tok group by all having count(*) >= 2;
    """)
    tm["blocking"] = time.perf_counter() - t
    t = time.perf_counter()
    con.execute("""
    create or replace table g as select id, gram, count(*) tf from (
        select id, unnest(list_transform(range(1, greatest(len(canon) - 1, 2)), lambda i: substr(canon, i, 3))) gram
        from (select id, canon from Q union all select id, canon from C)) group by all;
    create or replace table idf as select gram, ln((select count(distinct id) from g) / count(distinct id)::double) + 1 w from g group by gram;
    create or replace table gw as select g.id, g.gram, g.tf * idf.w w from g join idf using (gram);
    create or replace table gn as select id, sqrt(sum(w * w)) n from gw group by id;
    create or replace table sc as
      select c.a_id, c.b_id, coalesce(x.cos, 0) tfidf from cand c left join (
        select c.a_id, c.b_id, sum(x.w * y.w) / (any_value(na.n) * any_value(nb.n)) cos
        from cand c join gw x on x.id = c.a_id join gw y on y.id = c.b_id and y.gram = x.gram
        join gn na on na.id = c.a_id join gn nb on nb.id = c.b_id group by all) x using (a_id, b_id);
    """)
    tm["tfidf"] = time.perf_counter() - t
    t = time.perf_counter()
    con.execute(f"""
    create or replace table s as
      select sc.*, jaro_winkler_similarity(a.canon, b.canon) jw,
        len(list_intersect(a.core_tokens, b.core_tokens)) / greatest(len(list_distinct(list_concat(a.core_tokens, b.core_tokens))), 1)::double jac,
        {GUARDS}
      from sc join Q a on a.id = sc.a_id join C b on b.id = sc.b_id""")
    tm["otras_similitudes_y_candados"] = time.perf_counter() - t
    n = {k: q(f"select count(*) from {k}")[0][0] for k in ("Q", "C", "cand")}
    print(f"\n[{tag}] consultas={n['Q']:,} corpus={n['C']:,} sin_blocking={n['Q'] * n['C']:,} candidatos={n['cand']:,} "
          + " ".join(f"{k}={v:.2f}s" for k, v in tm.items()) + f" total={sum(tm.values()):.2f}s")
    return n


# ---------------------------------------------------------------------- A) Plaza Vea -> Metro con verdad por código
con.execute("create table gt_unique as select retailer, gtin from f where gtin is not null and not gtin_interno group by all having count(*) = 1")
n = build("Plaza Vea -> Metro", "a.retailer = 'plazavea' and exists (select 1 from gt_unique u where u.retailer = a.retailer and u.gtin = a.gtin)", "b.retailer = 'metro'")
con.execute("""
create or replace table truth as select a.id a_id, b.id b_id from Q a join C b on a.gtin = b.gtin join gt_unique u on u.retailer = b.retailer and u.gtin = b.gtin;
create or replace table a_has as select distinct a_id from truth;
create or replace table b_has as select distinct b_id from truth;
""")
nT = q("select count(*) from truth")[0][0]
print(f"pares verdaderos por código: {nT}; el blocking conserva {q('select count(*) from cand join truth using (a_id,b_id)')[0][0] / nT:.1%}")
print("estado de los candados en los pares verdaderos por código (e=igual, c=conflicto, u=desconocido):")
for r in q(f"""
  with tp as (select a.*, b.*, {GUARDS.replace('a.', 'a.').replace('b.', 'b.')} from truth t join Q a on a.id = t.a_id join C b on b.id = t.b_id)
  select 'marca', g_marca, count(*) from tp group by all union all
  select 'contenido', g_contenido, count(*) from tp group by all union all
  select 'pack', g_pack, count(*) from tp group by all union all
  select 'nucleo', g_nucleo, count(*) from tp group by all order by 1, 2"""):
    print(f"   {r[0]:<10} {r[1]:<12} {r[2]:>5} {r[2] / nT:.1%}")
tot = q("""select count(*) from truth t join s using (a_id, b_id) where g_marca = 'c' or g_contenido = 'c' or g_pack = 'c'""")[0][0]
print(f"   pares verdaderos con algún conflicto: {tot} ({tot / nT:.1%})")

print("\nacierto del mejor candidato (vs código):")
for col in ("tfidf", "jw", "jac"):
    r1 = q(f"select count(*) from (select a_id, arg_max(b_id, {col}) b_id from s group by a_id) join truth using (a_id, b_id)")[0][0]
    print(f"   {col:<6} acierto@1 = {r1 / nT:.1%}")
r5 = q("select count(*) from (select a_id, b_id, row_number() over (partition by a_id order by tfidf desc) rk from s) join truth using (a_id, b_id) where rk <= 5")[0][0]
print(f"   tfidf  acierto@5 = {r5 / nT:.1%}")


def policy(label, where):
    con.execute(f"create or replace table top1 as select a_id, arg_max(b_id, tfidf) b_id, max(tfidf) sc from s where {where} group by a_id")
    print(f"\n-- política: {label}")
    for th in (0.0, 0.6, 0.7, 0.8, 0.9):
        acc, ok, bad, unk = q(f"""
          select count(*), count(t.b_id), sum((t.b_id is null and (ah.a_id is not null or bh.b_id is not null))::int),
                 sum((t.b_id is null and ah.a_id is null and bh.b_id is null)::int)
          from top1 left join truth t using (a_id, b_id) left join a_has ah using (a_id) left join b_has bh using (b_id) where sc >= {th}""")[0]
        if acc:
            print(f"   tfidf>={th:<4} aceptados={acc:>5} correctos={ok:>5} contradice_codigo={bad:>4} sin_codigo_para_verificar={unk:>4} "
                  f"precision={ok / acc:.3f}–{(ok + unk) / acc:.3f} recall={ok / nT:.3f}")


ALL_E = "g_marca = 'e' and g_contenido = 'e' and g_pack = 'e'"
policy("similitud sola", "true")
policy("sin ningún conflicto (c) en marca/contenido/pack", "g_marca <> 'c' and g_contenido <> 'c' and g_pack <> 'c'")
policy("marca, contenido y pack iguales", ALL_E)
policy("marca, contenido y pack iguales + núcleo igual o subconjunto", f"{ALL_E} and g_nucleo <> 'difiere'")
policy("marca, contenido y pack iguales + núcleo idéntico (llave determinística)", f"{ALL_E} and g_nucleo = 'igual'")

print("\nmuestra: llave determinística que CONTRADICE al código (posibles falsos o códigos duplicados):")
for r in q(f"""select a.raw_name, a.gtin, b.raw_name, b.gtin from s join Q a on a.id = s.a_id join C b on b.id = s.b_id
   left join truth t using (a_id, b_id) left join a_has ah using (a_id) left join b_has bh using (b_id)
   where {ALL_E} and g_nucleo = 'igual' and t.b_id is null and (ah.a_id is not null or bh.b_id is not null) order by hash(a.id) limit 10"""):
    print("   ", r)

# ---------------------------------------------------------------------- B) Tottus -> las otras tres (sin código)
n = build("Tottus -> Plaza Vea + Metro + Wong", "a.retailer = 'tottus'", "b.retailer <> 'tottus'")
nQ = n["Q"]
con.execute("create or replace table best as select a_id, arg_max(b_id, tfidf) b_id, max(tfidf) sc, arg_max(g_marca || g_contenido || g_pack, tfidf) g, arg_max(g_nucleo, tfidf) gn from s group by a_id")
print("Tottus: resultado del mejor candidato por producto")
rows = q(f"""
select case
   when b.a_id is null then '0 sin candidatos'
   when exists (select 1 from s where s.a_id = f.id and {ALL_E} and g_nucleo = 'igual') then '1 llave determinística exacta'
   when exists (select 1 from s where s.a_id = f.id and {ALL_E} and g_nucleo = 'subconjunto' and tfidf >= 0.8) then '2 candados iguales + nucleo subconjunto + tfidf>=0.8'
   when exists (select 1 from s where s.a_id = f.id and {ALL_E} and tfidf >= 0.6) then '3 candados iguales + tfidf>=0.6 (zona de clasificador/revisión)'
   when exists (select 1 from s where s.a_id = f.id and g_marca = 'e' and g_contenido <> 'c' and g_pack <> 'c' and tfidf >= 0.6) then '4 misma marca, medida incompleta, tfidf>=0.6'
   else '5 solo candidatos débiles o en conflicto' end k, count(*)
from f left join best b on b.a_id = f.id where f.retailer = 'tottus' group by 1 order by 1""")
for k, c in rows:
    print(f"   {k:<66} {c:>5} {c / nQ:.1%}")
for label, cond in [("llave determinística exacta", f"{ALL_E} and g_nucleo = 'igual'"),
                    ("candados iguales, núcleo subconjunto, tfidf>=0.8", f"{ALL_E} and g_nucleo = 'subconjunto' and tfidf >= 0.8"),
                    ("candados iguales, núcleo difiere, tfidf 0.6–0.8", f"{ALL_E} and g_nucleo = 'difiere' and tfidf between 0.6 and 0.8")]:
    print(f"\nmuestra Tottus — {label}:")
    for r in q(f"""select round(tfidf, 2), a.brand, a.raw_name, b.retailer, b.raw_name from s join Q a on a.id = s.a_id join C b on b.id = s.b_id
       where {cond} order by hash(a.id + b.id) limit 9"""):
        print("   ", r)

# ---------------------------------------------------------------------- C) catálogo propio completo, todas contra todas
t = time.perf_counter()
npairs = q("""
with tk as (select id, retailer, c_unit, c_qty, unnest(core_tokens) tok from f)
select count(*) from (
  select a.id, b.id from f a join f b on a.retailer < b.retailer and a.brand_key = b.brand_key and a.brand_key <> ''
  union select x.id, y.id from tk x join tk y on x.retailer < y.retailer and x.tok = y.tok and x.c_unit = y.c_unit and x.c_qty = y.c_qty
  union select x.id, y.id from tk x join tk y on x.retailer < y.retailer and x.tok = y.tok group by all having count(*) >= 2)""")[0][0]
nf = q("select count(*) from f")[0][0]
print(f"\n[catálogo propio completo] {nf:,} productos; candidatos entre tiendas con el blocking completo: {npairs:,} "
      f"(vs {nf * (nf - 1) // 2:,}) en {time.perf_counter() - t:.2f}s")
