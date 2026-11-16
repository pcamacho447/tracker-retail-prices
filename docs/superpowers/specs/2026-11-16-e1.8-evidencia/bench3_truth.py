"""Medición 3: cuánto sirve el código de barras como verdad, y efecto de los candados con cotas."""
import sys, time
import duckdb
S = sys.argv[1]
con = duckdb.connect(); con.execute("set threads=16")
con.execute(f"create table f as select *, row_number() over () as id from read_parquet('{S}/features.parquet') where not mkt")
q = lambda s: con.sql(s).fetchall()
con.execute("""
create table gt_unique as select retailer, gtin from f where gtin is not null and not gtin_interno group by all having count(*) = 1;
create table A as select f.* from f join gt_unique using (retailer, gtin) where f.retailer = 'plazavea';
create table B as select * from f where retailer = 'metro';
create table truth as select a.id a_id, b.id b_id from A a join B b on a.gtin = b.gtin join gt_unique u on u.retailer = b.retailer and u.gtin = b.gtin;
create table tk as select id, base_unit, total_base, unnest(core_tokens) tok from f where retailer in ('plazavea','metro');
create table tka as select tk.* from tk join A using (id);
create table tkb as select tk.* from tk join B using (id);
create table cand as
  select a.id a_id, b.id b_id from A a join B b on a.brand_key = b.brand_key and a.brand_key <> ''
  union select distinct x.id, y.id from tka x join tkb y on x.tok = y.tok and x.base_unit = y.base_unit and x.total_base = y.total_base
  union select x.id, y.id from tka x join tkb y on x.tok = y.tok group by all having count(*) >= 2;
create table g as select id, gram, count(*) tf from (
    select id, unnest(list_transform(range(1, greatest(len(name_norm) - 1, 2)), lambda i: substr(name_norm, i, 3))) gram from f where retailer in ('plazavea','metro')) group by all;
create table idf as select gram, ln((select count(*) from f where retailer in ('plazavea','metro')) / count(distinct id)::double) + 1 w from g group by gram;
create table gw as select g.id, g.gram, g.tf * idf.w w from g join idf using (gram);
create table gn as select id, sqrt(sum(w * w)) n from gw group by id;
create table s as
  select c.a_id, c.b_id, coalesce(x.cos, 0) tfidf from cand c left join (
    select c.a_id, c.b_id, sum(x.w * y.w) / (any_value(na.n) * any_value(nb.n)) cos
    from cand c join gw x on x.id = c.a_id join gw y on y.id = c.b_id and y.gram = x.gram
    join gn na on na.id = c.a_id join gn nb on nb.id = c.b_id group by all) x using (a_id, b_id);
create table a_has as select distinct a_id from truth;
create table b_has as select distinct b_id from truth;
""")
nT = q("select count(*) from truth")[0][0]
print("Metro con gtin:", q("select count(*), count(gtin), sum((gtin is not null and not gtin_interno)::int) from B"))
print("PV propia: total / con gtin / gtin global unico:", q("select count(*), count(gtin), (select count(*) from A) from f where retailer='plazavea'"))

def report(label, guard):
    con.execute(f"""create or replace table top1 as
      select s.a_id, arg_max(s.b_id, tfidf) b_id, max(tfidf) sc from s join A a on a.id = s.a_id join B b on b.id = s.b_id where {guard} group by s.a_id""")
    print(f"\n-- {label}")
    print("   umbral | aceptados | correcto(gtin) | error seguro (a o b tienen otro par por gtin) | no verificable | precision min–max | recall")
    for th in (0.5, 0.6, 0.7, 0.8, 0.9):
        acc, ok, bad, unk = q(f"""
          select count(*), count(t.b_id),
                 sum((t.b_id is null and (ah.a_id is not null or bh.b_id is not null))::int),
                 sum((t.b_id is null and ah.a_id is null and bh.b_id is null)::int)
          from top1 left join truth t using (a_id, b_id) left join a_has ah using (a_id) left join b_has bh using (b_id) where sc >= {th}""")[0]
        print(f"   >={th}  | {acc:>6} | {ok:>6} | {bad:>6} | {unk:>6} | {ok/acc:.3f}–{(ok+unk)/acc:.3f} | {ok/nT:.3f}")

G_BRAND = "a.brand_key = b.brand_key"
G_QTY = "a.base_unit = b.base_unit and a.total_base = b.total_base and a.pack_units = b.pack_units"
report("TF-IDF sin candados", "true")
report("TF-IDF + candado marca", G_BRAND)
report("TF-IDF + candados marca, cantidad total y pack", f"{G_BRAND} and {G_QTY}")

# ejemplos de 'no verificable' y de 'error seguro' con puntaje alto
con.execute("create or replace table top1 as select s.a_id, arg_max(s.b_id, tfidf) b_id, max(tfidf) sc from s group by s.a_id")
print("\n== 'No verificable' con TF-IDF >= 0.9 (ninguno de los dos tiene par por código): gtin de cada lado ==")
for r in q("""select round(sc,3), a.raw_name, a.gtin, b.raw_name, b.gtin from top1 t join A a on a.id=t.a_id join B b on b.id=t.b_id
  left join truth tr using (a_id,b_id) left join a_has ah using (a_id) left join b_has bh using (b_id)
  where sc>=0.9 and tr.b_id is null and ah.a_id is null and bh.b_id is null order by hash(a.id) limit 12"""): print("  ", r)
print("\n== 'Error seguro' con TF-IDF >= 0.85 (el producto consultado o el candidato ya tienen otro par por código) ==")
for r in q("""select round(sc,3), a.raw_name, b.raw_name, a.total_base, b.total_base from top1 t join A a on a.id=t.a_id join B b on b.id=t.b_id
  left join truth tr using (a_id,b_id) left join a_has ah using (a_id) left join b_has bh using (b_id)
  where sc>=0.85 and tr.b_id is null and (ah.a_id is not null or bh.b_id is not null) order by hash(a.id) limit 22"""): print("  ", r)
print("\n== Pares verdaderos por código cuya cantidad leída NO coincide (muestra) ==")
for r in q("""select a.raw_name, a.total_base, a.base_unit, a.pack_units, b.raw_name, b.total_base, b.base_unit, b.pack_units from truth t join A a on a.id=t.a_id join B b on b.id=t.b_id
  where a.base_unit is not null and b.base_unit is not null and (a.base_unit<>b.base_unit or a.total_base<>b.total_base) order by hash(a.id) limit 16"""): print("  ", r)
