"""Medición 5: (a) emparejamiento probabilístico Fellegi-Sunter en SQL de DuckDB, sin dependencias nuevas;
(b) presentación (envase) como candado; (c) cuánto cambia el texto de un día a otro (bronze 14 vs 15-nov).
Uso: python -I bench5_fs.py <main_checkout> <scratch_dir>
"""
import sys, time
import duckdb
M, S = sys.argv[1], sys.argv[2]
con = duckdb.connect(); con.execute("set threads=16")
q = lambda s: con.sql(s).fetchall()
ENV = """case
  when regexp_matches(name_norm, '\\b(lata)\\b') then 'lata'
  when regexp_matches(name_norm, '\\b(caja|tetrapak|tetra pak)\\b') then 'caja'
  when regexp_matches(name_norm, '\\b(bolsa|sobre|doypack|sachet|pouch|bolsita)\\b') then 'flexible'
  when regexp_matches(name_norm, '\\b(botella|frasco|pote|tarro|galonera|vaso|bidon)\\b') then 'rigido'
  else null end"""
con.execute(f"create table f as select *, {ENV} as envase, row_number() over () as id from read_parquet('{S}/features4.parquet') where not mkt")
con.execute("""
create table gt_unique as select retailer, gtin from f where gtin is not null and not gtin_interno group by all having count(*) = 1;
create table Q as select f.* from f join gt_unique using (retailer, gtin) where f.retailer = 'plazavea';
create table C as select * from f where retailer = 'metro';
create table truth as select a.id a_id, b.id b_id from Q a join C b on a.gtin = b.gtin join gt_unique u on u.retailer = b.retailer and u.gtin = b.gtin;
create table a_has as select distinct a_id from truth; create table b_has as select distinct b_id from truth;
create table tkq as select id, c_unit, c_qty, unnest(core_tokens) tok from Q;
create table tkc as select id, c_unit, c_qty, unnest(core_tokens) tok from C;
create table cand as
  select a.id a_id, b.id b_id from Q a join C b on a.brand_key = b.brand_key and a.brand_key <> ''
  union select distinct x.id, y.id from tkq x join tkc y on x.tok = y.tok and x.c_unit = y.c_unit and x.c_qty = y.c_qty
  union select x.id, y.id from tkq x join tkc y on x.tok = y.tok group by all having count(*) >= 2;
create table g as select id, gram, count(*) tf from (
  select id, unnest(list_transform(range(1, greatest(len(canon) - 1, 2)), lambda i: substr(canon, i, 3))) gram
  from (select id, canon from Q union all select id, canon from C)) group by all;
create table idf as select gram, ln((select count(distinct id) from g) / count(distinct id)::double) + 1 w from g group by gram;
create table gw as select g.id, g.gram, g.tf * idf.w w from g join idf using (gram);
create table gn as select id, sqrt(sum(w * w)) n from gw group by id;
create table sc as select c.a_id, c.b_id, coalesce(x.cos, 0) tfidf from cand c left join (
  select c.a_id, c.b_id, sum(x.w * y.w) / (any_value(na.n) * any_value(nb.n)) cos
  from cand c join gw x on x.id = c.a_id join gw y on y.id = c.b_id and y.gram = x.gram
  join gn na on na.id = c.a_id join gn nb on nb.id = c.b_id group by all) x using (a_id, b_id);
create table s as select sc.a_id, sc.b_id, sc.tfidf,
  case when a.brand_key = b.brand_key then 'e' else 'c' end g_marca,
  case when a.c_unit is null or b.c_unit is null then 'u' when a.c_unit = b.c_unit and a.c_qty = b.c_qty then 'e' else 'c' end g_contenido,
  case when a.n_pack is not null and b.n_pack is not null then (case when a.n_pack = b.n_pack then 'e' else 'c' end)
       when a.piezas is not null and b.piezas is not null then (case when a.piezas = b.piezas then 'e' else 'c' end) else 'u' end g_pack,
  case when a.core_key = b.core_key then 'igual' when list_has_all(a.core_tokens, b.core_tokens) or list_has_all(b.core_tokens, a.core_tokens) then 'sub' else 'dif' end g_nucleo,
  case when a.envase is null or b.envase is null then 'u' when a.envase = b.envase then 'e' else 'c' end g_envase,
  case when a.head = b.head then 'e' else 'c' end g_cabeza,
  case when sc.tfidf >= 0.9 then '5' when sc.tfidf >= 0.8 then '4' when sc.tfidf >= 0.6 then '3' when sc.tfidf >= 0.4 then '2' else '1' end g_tfidf,
  (hash(sc.a_id) % 2 = 0) as train
from sc join Q a on a.id = sc.a_id join C b on b.id = sc.b_id;
""")
nT = q("select count(*) from truth")[0][0]
print("(b) presentación en pares verdaderos por código:", q("select g_envase, count(*), round(count(*) / (select count(*) from truth join s using (a_id,b_id))::double, 3) from truth join s using (a_id, b_id) group by 1 order by 1"))
print("    primera palabra (tipo aproximado) igual en pares verdaderos:", q("select round(avg((g_cabeza='e')::int), 3) from truth join s using (a_id, b_id)"))

# ---- Fellegi-Sunter: m = P(nivel | par verdadero), u = P(nivel | par cualquiera). Estimado en la mitad 'train'.
feats = ["g_marca", "g_contenido", "g_pack", "g_nucleo", "g_envase", "g_cabeza", "g_tfidf"]
t = time.perf_counter()
con.execute("create table w (feat varchar, lvl varchar, peso double)")
for ft in feats:
    con.execute(f"""
    insert into w
    with m as (select {ft} lvl, count(*) c from s join truth using (a_id, b_id) where train group by 1),
         u as (select {ft} lvl, count(*) c from s where train group by 1),
         lv as (select distinct {ft} lvl from s)
    select '{ft}', lv.lvl, log2(((coalesce(m.c, 0) + 0.5) / ((select sum(c) from m) + 1.0)) / ((coalesce(u.c, 0) + 0.5) / ((select sum(c) from u) + 1.0)))
    from lv left join m using (lvl) left join u using (lvl)""")
con.execute("create table fs as select s.*, " + " + ".join(f"(select peso from w where feat = '{ft}' and lvl = s.{ft})" for ft in feats) + " as peso from s")
t_fs = time.perf_counter() - t
nS = q("select count(*) from s")[0][0]
print(f"\n(a) Fellegi-Sunter en SQL: pesos + puntaje de {nS:,} pares en {t_fs:.2f}s")
print("    pesos (log2 m/u):")
for r in q("select feat, list(lvl || ':' || round(peso, 2)::varchar order by lvl) from w group by 1 order by 1"): print("     ", r)
nTt = q("select count(*) from truth where hash(a_id) % 2 <> 0")[0][0]
con.execute("create table top1 as select a_id, arg_max(b_id, peso) b_id, max(peso) sc from fs where not train group by a_id")
r1 = q("select count(*) from top1 join truth using (a_id, b_id)")[0][0]
print(f"    mitad de prueba: pares verdaderos={nTt}  acierto@1={r1 / nTt:.1%}")
VETO = "g_marca <> 'c' and g_contenido <> 'c' and g_pack <> 'c' and g_envase <> 'c'"
for label, flt in [("FS solo", "true"), ("FS + veto por conflicto (marca, contenido, pack, envase)", VETO)]:
    con.execute(f"create or replace table top1 as select a_id, arg_max(b_id, peso) b_id, max(peso) sc from fs where not train and {flt} group by a_id")
    print(f"    -- {label}")
    for th in (0, 4, 8, 10, 12, 14):
        acc, ok, bad, unk = q(f"""select count(*), count(t.b_id), sum((t.b_id is null and (ah.a_id is not null or bh.b_id is not null))::int),
             sum((t.b_id is null and ah.a_id is null and bh.b_id is null)::int)
           from top1 left join truth t using (a_id, b_id) left join a_has ah using (a_id) left join b_has bh using (b_id) where sc >= {th}""")[0]
        if acc: print(f"       peso>={th:<3} aceptados={acc:>5} correctos={ok:>5} contradice_codigo={bad:>4} sin_verificar={unk:>4} precision={ok/acc:.3f}–{(ok+unk)/acc:.3f} recall={ok/nTt:.3f}")
print("    muestra: peso >= 12 con veto que CONTRADICE al código:")
for r in q("""select round(sc,1), a.raw_name, b.raw_name from top1 t join Q a on a.id=t.a_id join C b on b.id=t.b_id left join truth tr using (a_id,b_id)
   left join a_has ah using (a_id) left join b_has bh using (b_id) where sc>=12 and tr.b_id is null and (ah.a_id is not null or bh.b_id is not null) order by hash(a.id) limit 12"""): print("      ", r)

# ---- (c) cambio de texto entre días: SKUs presentes el 14 y el 15 en bronze
try:
    r = q(f"""
    with d as (select dt, retailer, sku_id, any_value(raw_name) n, any_value(brand) b, any_value(category_path) c
               from read_parquet('{M}/data/bronze/dt=2026-11-1[45]/retailer=*/*.parquet', hive_partitioning = true, union_by_name = true) group by all)
    select x.retailer, count(*) comunes, sum((x.n is distinct from y.n)::int) nombre_cambia, sum((x.b is distinct from y.b)::int) marca_cambia, sum((x.c is distinct from y.c)::int) categoria_cambia
    from d x join d y on x.retailer = y.retailer and x.sku_id = y.sku_id and x.dt = '2026-11-14' and y.dt = '2026-11-15' group by 1 order by 1""")
    print("\n(c) texto de origen 14-nov vs 15-nov en SKUs comunes:", r)
except Exception as e:
    print("\n(c) no se pudo comparar días:", str(e)[:300])
