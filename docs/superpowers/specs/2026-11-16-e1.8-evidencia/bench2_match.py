"""Medición 2: blocking + similitud con lo instalado (DuckDB 2.0, stdlib difflib).
Tarea de prueba: para cada producto propio de Plaza Vea con código de barras global,
hallar su par en Metro (catálogo escrito con otro estilo, como pasa con Tottus).
Verdad: mismo gtin global, único en cada tienda.
Uso: python -I bench2_match.py <scratch_dir>
"""
import difflib
import sys
import time

import duckdb

S = sys.argv[1]
con = duckdb.connect()
con.execute("set threads=16")
con.execute(f"create table f as select *, row_number() over () as id from read_parquet('{S}/features.parquet') where not mkt")


def q(sql):
    return con.sql(sql).fetchall()


def timed(sql):
    t = time.perf_counter()
    con.execute(sql)
    return time.perf_counter() - t


QRET, CRET = "plazavea", "metro"
con.execute(f"""
create table gt_unique as
  select retailer, gtin from f where gtin is not null and not gtin_interno group by all having count(*) = 1;
create table A as select f.* from f join gt_unique using (retailer, gtin) where f.retailer = '{QRET}';
create table B as select * from f where retailer = '{CRET}';
create table truth as select a.id as a_id, b.id as b_id from A a join B b on a.gtin = b.gtin join gt_unique u on u.retailer = b.retailer and u.gtin = b.gtin;
""")
nA, nB, nT = q("select count(*) from A")[0][0], q("select count(*) from B")[0][0], q("select count(*) from truth")[0][0]
print(f"consultas (Plaza Vea propia con gtin global único): {nA} | corpus Metro: {nB} | con par verdadero: {nT} | sin par: {nA - nT}")
print(f"producto cruzado sin blocking: {nA * nB:,} pares")

# ---------------------------------------------------------------- ruido de la verdad
print("\n== Ruido en la verdad por código de barras (pares verdaderos) ==")
print(q("""
select count(*) n,
  round(avg((a.brand_key = b.brand_key)::int), 3) misma_marca,
  round(avg((a.base_unit is not null and b.base_unit is not null)::int), 3) ambos_con_cantidad,
  round(avg(case when a.base_unit is not null and b.base_unit is not null then (a.base_unit = b.base_unit and a.total_base = b.total_base)::int end), 3) misma_cantidad_total,
  round(avg((a.name_norm = b.name_norm)::int), 3) nombre_identico,
  round(avg((a.core_key = b.core_key)::int), 3) nucleo_identico
from truth t join A a on a.id = t.a_id join B b on b.id = t.b_id"""))

# ---------------------------------------------------------------- blocking
print("\n== Blocking: pares candidatos y cuántos pares verdaderos conserva ==")
con.execute("""
create table tk as select id, retailer, base_unit, total_base, unnest(core_tokens) tok from f where retailer in ('plazavea','metro');
create table tka as select tk.* from tk join A using (id);
create table tkb as select tk.* from tk join B using (id);
""")
BRAND = "select a.id a_id, b.id b_id from A a join B b on a.brand_key = b.brand_key and a.brand_key <> ''"
QTY = "select a.id a_id, b.id b_id from A a join B b on a.base_unit = b.base_unit and a.total_base = b.total_base"
QTYTOK = "select distinct x.id a_id, y.id b_id from tka x join tkb y on x.tok = y.tok and x.base_unit = y.base_unit and x.total_base = y.total_base"
TOK2 = "select x.id a_id, y.id b_id from tka x join tkb y on x.tok = y.tok group by all having count(*) >= 2"
blocks = {
    "marca": BRAND,
    "cantidad total": QTY,
    "marca Y cantidad": BRAND + " and a.base_unit = b.base_unit and a.total_base = b.total_base",
    "comparte >=2 tokens nucleo": TOK2,
    "marca O (cantidad Y comparte token)": f"{BRAND} union {QTYTOK}",
    "marca O (cantidad Y token) O >=2 tokens": f"{BRAND} union {QTYTOK} union {TOK2}",
}
for name, sql in blocks.items():
    t = time.perf_counter()
    n, kept = q(f"""
      with c as ({sql})
      select (select count(*) from c), (select count(*) from c join truth using (a_id, b_id))""")[0]
    dt = time.perf_counter() - t
    print(f"  {name:<42} candidatos={n:>10,}  reduccion={1 - n / (nA * nB):.4%}  conserva_verdaderos={kept / nT:.1%}  ({dt:.2f}s)")

# bloque de trabajo para comparar similitudes
t_blk = timed(f"create table cand as {blocks['marca O (cantidad Y token) O >=2 tokens']}")
nC = q("select count(*) from cand")[0][0]
kept_blk = q("select count(*) from cand join truth using (a_id, b_id)")[0][0]
print(f"\nbloque de trabajo: {nC:,} pares en {t_blk:.2f}s (conserva {kept_blk / nT:.1%} de los pares verdaderos)")

# ---------------------------------------------------------------- similitudes en DuckDB
con.execute("""
create table g as  -- 3-gramas de caracteres del nombre normalizado
  select id, retailer, gram, count(*) tf from (
    select id, retailer, unnest(list_transform(range(1, greatest(len(name_norm) - 1, 2)), lambda i: substr(name_norm, i, 3))) gram from f
    where retailer in ('plazavea','metro')) group by all;
create table idf as select gram, ln((select count(*) from f where retailer in ('plazavea','metro')) / count(distinct id)::double) + 1 w from g group by gram;
create table gw as select g.id, g.gram, g.tf * idf.w as w from g join idf using (gram);
create table gn as select id, sqrt(sum(w * w)) n from gw group by id;
""")
scorers = {
    "jaro_winkler (DuckDB)": "jaro_winkler_similarity(a.name_norm, b.name_norm)",
    "levenshtein norm. (DuckDB)": "1 - levenshtein(a.name_norm, b.name_norm) / greatest(len(a.name_norm), len(b.name_norm))::double",
    "jaccard tokens nucleo (DuckDB)": "len(list_intersect(a.core_tokens, b.core_tokens)) / greatest(len(list_distinct(list_concat(a.core_tokens, b.core_tokens))), 1)::double",
}
con.execute("create table s as select a_id, b_id from cand")
for name, expr in scorers.items():
    col = name.split(" ")[0] + ("_tok" if "tokens" in name else "")
    dt = timed(f"create or replace table s as select s.*, {expr} as {col} from s join A a on a.id = s.a_id join B b on b.id = s.b_id")
    print(f"  {name:<32} {nC / dt:>12,.0f} pares/s  ({dt:.2f}s)")
dt = timed("""
create or replace table s as
  select s.*, coalesce(c.cos, 0) tfidf from s left join (
    select s.a_id, s.b_id, sum(x.w * y.w) / (any_value(na.n) * any_value(nb.n)) cos
    from s join gw x on x.id = s.a_id join gw y on y.id = s.b_id and y.gram = x.gram
    join gn na on na.id = s.a_id join gn nb on nb.id = s.b_id group by all) c using (a_id, b_id)""")
print(f"  {'TF-IDF 3-gramas coseno (SQL DuckDB)':<32} {nC / dt:>12,.0f} pares/s  ({dt:.2f}s)")

# difflib (stdlib) sobre una muestra, para medir velocidad
rows = q("select a.name_norm, b.name_norm from cand c join A a on a.id=c.a_id join B b on b.id=c.b_id limit 20000")
t = time.perf_counter()
for x, y in rows:
    difflib.SequenceMatcher(None, x, y, autojunk=False).ratio()
dt = time.perf_counter() - t
print(f"  {'difflib.SequenceMatcher (stdlib)':<32} {len(rows) / dt:>12,.0f} pares/s  (1 hilo, muestra {len(rows)})")

# fuerza bruta sin blocking, para dimensionar
dt = timed("create or replace table brute as select a.id a_id, arg_max(b.id, jaro_winkler_similarity(a.name_norm, b.name_norm)) b_id from A a, B b group by a.id")
print(f"  fuerza bruta jaro_winkler sin blocking: {nA * nB:,} pares en {dt:.1f}s ({nA * nB / dt:,.0f} pares/s)")

# ---------------------------------------------------------------- calidad
print("\n== Calidad: decisión = mejor candidato de cada consulta, aceptado si puntaje >= umbral ==")
print("   precision = aceptados correctos / aceptados ; recall = aceptados correctos / consultas con par verdadero")
cols = ["jaro_winkler", "levenshtein", "jaccard_tok", "tfidf"]
guards = {
    "sin candados": "true",
    "candado: misma marca": "a.brand_key = b.brand_key",
    "candados: marca + cantidad total + pack": "a.brand_key = b.brand_key and a.base_unit = b.base_unit and a.total_base = b.total_base and a.pack_units = b.pack_units",
}
for gname, gcond in guards.items():
    print(f"\n-- {gname}")
    for col in cols:
        con.execute(f"""
        create or replace table top1 as
          select s.a_id, arg_max(s.b_id, {col}) b_id, max({col}) sc
          from s join A a on a.id = s.a_id join B b on b.id = s.b_id where {gcond} group by s.a_id""")
        r1 = q("select count(*) from top1 join truth using (a_id, b_id)")[0][0]
        line = f"   {col:<13} acierto@1={r1 / nT:.1%}"
        for th in (0.5, 0.6, 0.7, 0.8, 0.9, 0.95):
            acc, ok = q(f"select count(*), count(t.b_id) from top1 left join truth t using (a_id, b_id) where sc >= {th}")[0]
            line += f" | >={th}: P={ok / acc if acc else 0:.3f} R={ok / nT:.3f}"
        print(line)

# ---------------------------------------------------------------- por qué la similitud sola no puede aprobar
print("\n== Falsos aceptados con TF-IDF >= 0.8 y sin candados: ¿en qué difieren del producto consultado? ==")
con.execute("create or replace table top1 as select s.a_id, arg_max(s.b_id, tfidf) b_id, max(tfidf) sc from s group by s.a_id")
print(q("""
select count(*) falsos,
  round(avg((a.brand_key <> b.brand_key)::int), 3) otra_marca,
  round(avg((a.base_unit is not null and b.base_unit is not null and (a.base_unit <> b.base_unit or a.total_base <> b.total_base))::int), 3) otra_cantidad,
  round(avg((a.pack_units <> b.pack_units)::int), 3) otro_pack,
  round(avg((a.brand_key = b.brand_key and a.base_unit = b.base_unit and a.total_base = b.total_base and a.core_key <> b.core_key)::int), 3) misma_marca_y_cantidad_otro_nucleo
from top1 t join A a on a.id = t.a_id join B b on b.id = t.b_id left join truth tr using (a_id, b_id) where sc >= 0.8 and tr.b_id is null"""))
for r in q("""
select round(sc, 3), a.raw_name, b.raw_name
from top1 t join A a on a.id = t.a_id join B b on b.id = t.b_id left join truth tr using (a_id, b_id)
where sc >= 0.9 and tr.b_id is null order by hash(a.id) limit 14"""):
    print("   ", r)

# ---------------------------------------------------------------- llave determinística
print("\n== Llave determinística exacta (marca, unidad, cantidad total, pack, tokens núcleo) ==")
acc, ok = q("""
select count(*), count(t.b_id) from A a join B b
  on a.brand_key = b.brand_key and a.base_unit = b.base_unit and a.total_base = b.total_base and a.pack_units = b.pack_units and a.core_key = b.core_key
left join truth t on t.a_id = a.id and t.b_id = b.id""")[0]
print(f"   pares aceptados={acc}  precision={ok / acc:.3f}  recall={ok / nT:.3f}")

# ---------------------------------------------------------------- volumen real de producción
print("\n== Volumen del problema real (catálogo propio de las 4 tiendas, pares entre tiendas distintas) ==")
tot = q("select count(*) from f")[0][0]
for name, cond in [("marca", "a.brand_key = b.brand_key and a.brand_key <> ''"),
                   ("marca Y cantidad", "a.brand_key = b.brand_key and a.brand_key <> '' and a.base_unit = b.base_unit and a.total_base = b.total_base")]:
    t = time.perf_counter()
    n = q(f"select count(*) from f a join f b on a.retailer < b.retailer and {cond}")[0][0]
    print(f"   {name:<18} {n:>12,} pares  ({time.perf_counter() - t:.2f}s)  vs {tot * (tot - 1) // 2:,} sin blocking")
nt = q("select count(*) from f where retailer='tottus'")[0][0]
n = q("select count(*) from f a join f b on a.retailer='tottus' and b.retailer<>'tottus' and a.brand_key=b.brand_key and a.brand_key<>''")[0][0]
print(f"   Tottus ({nt}) contra las otras tres, bloque por marca: {n:,} pares; tottus sin ninguna marca coincidente: ",
      q("select count(*) from f a where retailer='tottus' and not exists (select 1 from f b where b.retailer<>'tottus' and b.brand_key=a.brand_key)")[0][0])
