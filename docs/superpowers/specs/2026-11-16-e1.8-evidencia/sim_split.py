"""Simulación: ¿qué reglas de 'productos relacionados' se pueden usar para dividir sin crear un componente gigante?"""
import sys, time, hashlib, collections
import duckdb
S = sys.argv[1]
con = duckdb.connect(); con.execute("set threads=16")
q = lambda s: con.sql(s).fetchall()
ENV = """case when regexp_matches(name_norm, '\\b(lata)\\b') then 'lata'
  when regexp_matches(name_norm, '\\b(caja|tetrapak|tetra pak)\\b') then 'caja'
  when regexp_matches(name_norm, '\\b(bolsa|sobre|doypack|sachet|pouch|bolsita)\\b') then 'flexible'
  when regexp_matches(name_norm, '\\b(botella|frasco|pote|tarro|galonera|vaso|bidon)\\b') then 'rigido' else null end"""
con.execute(f"create table f as select *, {ENV} envase, retailer || ':' || sku_id as key, row_number() over (order by retailer, sku_id) id from read_parquet('{S}/features4.parquet')")
con.execute("""create table g as select id, gram, count(*) tf from (select id, unnest(list_transform(range(1, greatest(len(canon) - 1, 2)), lambda i: substr(canon, i, 3))) gram from f where not mkt) group by all;
create table idf as select gram, ln((select count(distinct id) from g) / count(distinct id)::double) + 1 w from g group by gram;
create table gw as select g.id, g.gram, g.tf * idf.w w from g join idf using (gram);
create table gn as select id, sqrt(sum(w*w)) n from gw group by id;
create table tk as select id, retailer, c_unit, c_qty, unnest(core_tokens) tok from f where not mkt;""")
PRI = "case retailer when 'tottus' then 1 when 'plazavea' then 2 when 'metro' then 3 else 4 end"
con.execute(f"alter table f add column pri int; update f set pri = {PRI}")
GU = """
 case when a.brand_key = '' or b.brand_key = '' then 'u' when a.brand_key = b.brand_key then 'e' else 'c' end g_marca,
 case when a.c_unit is null or b.c_unit is null then 'u' when a.c_unit = b.c_unit and a.c_qty = b.c_qty then 'e' else 'c' end g_contenido,
 case when a.n_pack is not null and b.n_pack is not null then (case when a.n_pack = b.n_pack then 'e' else 'c' end)
      when a.piezas is not null and b.piezas is not null then (case when a.piezas = b.piezas then 'e' else 'c' end) else 'u' end g_pack,
 case when a.core_key = b.core_key then 'igual' when list_has_all(a.core_tokens, b.core_tokens) or list_has_all(b.core_tokens, a.core_tokens) then 'sub' else 'dif' end g_nucleo,
 case when a.envase is null or b.envase is null then 'u' when a.envase = b.envase then 'e' else 'c' end g_envase"""
con.execute("create table P (a_id bigint, b_id bigint, zona varchar, pareja varchar)")
t0 = time.perf_counter()
# pares por código
con.execute(f"""insert into P select a_id, b_id, case when 'c' in (g_marca, g_contenido, g_pack, g_envase) then 'Z2' else 'Z1' end,
  case when amkt or bmkt then 'marketplace' when ar='plazavea' then 'plazavea-cencosud' else 'metro-wong' end from (
  select a.id a_id, b.id b_id, a.mkt amkt, b.mkt bmkt, a.retailer ar, {GU} from f a join f b on a.gtin = b.gtin and a.retailer <> b.retailer and a.pri < b.pri
  where a.gtin is not null and (not a.gtin_interno or (a.retailer in ('metro','wong') and b.retailer in ('metro','wong'))))""")
for ra, rb in [("tottus","plazavea"),("tottus","metro"),("tottus","wong"),("plazavea","metro"),("plazavea","wong"),("metro","wong")]:
    con.execute(f"""
    create or replace table cand as
      select a.id a_id, b.id b_id from f a join f b on a.retailer='{ra}' and b.retailer='{rb}' and not a.mkt and not b.mkt and a.brand_key = b.brand_key and a.brand_key <> ''
      union select distinct x.id, y.id from tk x join tk y on x.retailer='{ra}' and y.retailer='{rb}' and x.tok = y.tok and x.c_unit = y.c_unit and x.c_qty = y.c_qty
      union select x.id, y.id from tk x join tk y on x.retailer='{ra}' and y.retailer='{rb}' and x.tok = y.tok group by all having count(*) >= 2;
    create or replace table cand as select c.* from cand c join f a on a.id=c.a_id join f b on b.id=c.b_id where a.gtin is null or b.gtin is null or a.gtin <> b.gtin;
    create or replace table sc as select c.a_id, c.b_id, coalesce(x.cos, 0) tfidf from cand c left join (
      select c.a_id, c.b_id, sum(x.w*y.w) / (any_value(na.n)*any_value(nb.n)) cos from cand c join gw x on x.id=c.a_id join gw y on y.id=c.b_id and y.gram=x.gram
      join gn na on na.id=c.a_id join gn nb on nb.id=c.b_id group by all) x using (a_id, b_id);
    insert into P select a_id, b_id, case
      when g_marca='e' and g_contenido='e' and g_pack='e' and g_nucleo='igual' and g_envase<>'c' and not (agt and bgt) then 'Z3'
      when g_marca='e' and tfidf>=0.6 and (g_contenido='c' or g_pack='c' or g_envase='c') then 'Z5'
      when 'c' not in (g_marca, g_contenido, g_pack, g_envase) and tfidf>=0.5 then 'Z4' else 'Z6' end,
      case when '{ra}'='tottus' then 'tottus-otras' when '{ra}'='plazavea' then 'plazavea-cencosud' else 'metro-wong' end
    from (select sc.*, a.gtin is not null agt, b.gtin is not null bgt, {GU} from sc join f a on a.id=sc.a_id join f b on b.id=sc.b_id);
    """)
print(f"universo en {time.perf_counter()-t0:.1f}s")
pop = q("select zona, pareja, count(*) from P group by all order by 1,2")
for r in pop: print("  ", r)
QUOTA = {"Z1": {"metro-wong":90,"plazavea-cencosud":180,"marketplace":30}, "Z2": {"metro-wong":30,"plazavea-cencosud":60,"marketplace":10},
         "Z3": {"metro-wong":60,"plazavea-cencosud":90,"tottus-otras":150}, "Z4": {"metro-wong":50,"plazavea-cencosud":75,"tottus-otras":125},
         "Z5": {"metro-wong":40,"plazavea-cencosud":60,"tottus-otras":100}, "Z6": {"metro-wong":10,"plazavea-cencosud":15,"tottus-otras":25}}
sk = lambda s: hashlib.sha256(f"20261116:{s}".encode()).hexdigest()
popd = {(z, p): n for z, p, n in pop}
sample = []
for z, quotas in QUOTA.items():
    short = 0
    for p, n in quotas.items():
        short += max(0, n - popd.get((z, p), 0))
    for p, n in quotas.items():
        avail = popd.get((z, p), 0)
        extra = 0 if avail <= n else short  # redistribución simple
        take = min(avail, n + extra); short -= max(0, take - n)
        rows = q(f"select a.key, b.key from P join f a on a.id=P.a_id join f b on b.id=P.b_id where zona='{z}' and pareja='{p}'")
        rows.sort(key=lambda r: sk(r[0] + "|" + r[1]))
        sample += [(z, p, a, b) for a, b in rows[:take]]
print("muestra:", len(sample), collections.Counter(s[0] for s in sample))
keys = {k for s in sample for k in s[2:]}
print("SKU distintos en la muestra:", len(keys))
attrs = {r[0]: r[1:] for r in q(f"select key, gtin, gtin_interno, retailer, brand_key, core_key, c_unit, c_qty, n_pack, piezas, envase from f")}

def components(edge_sets):
    parent = {k: k for k in keys}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    def union(x, y):
        rx, ry = find(x), find(y)
        if rx != ry: parent[rx] = ry
    for z, p, a, b in sample: union(a, b)
    for name in edge_sets:
        groups = collections.defaultdict(list)
        for k in keys:
            g, gi, r, bk, ck, cu, cq, npk, pz, env = attrs[k]
            if name == "codigo" and g: groups[(g, "int" if gi else "glob")].append(k)
            if name == "llave_exacta" and bk and cu: groups[(bk, ck, cu, cq, npk, env)].append(k)
            if name == "familia" and bk: groups[(bk, ck)].append(k)
            if name == "marca" and bk: groups[bk].append(k)
        for ks in groups.values():
            for k in ks[1:]: union(ks[0], k)
    comp = collections.Counter(find(k) for k in keys)
    pairs_per_comp = collections.Counter(find(s[2]) for s in sample)
    sizes = sorted(pairs_per_comp.values(), reverse=True)
    return len(comp), sizes[:5], sum(1 for s in sizes if s == 1)

for label, edges in [("solo pares muestreados", []), ("+ mismo código", ["codigo"]), ("+ código + llave exacta", ["codigo", "llave_exacta"]),
                     ("+ código + familia (marca y núcleo)", ["codigo", "familia"]), ("+ código + misma marca", ["codigo", "marca"])]:
    n, top, singles = components(edges)
    print(f"{label:<38} componentes={n:>5}  pares en los 5 mayores={top}  ({top[0]/len(sample):.1%} en el mayor)")

# ---------------- divisiones: regla fija por componente (V1) vs reparto balanceado por zona (V2)
RAT = {"Z1": (0.25, 0.10, 0.65), "Z3": (0.25, 0.10, 0.65)}
DEF = (0.40, 0.30, 0.30)
DIVS = ("entrenamiento", "calibracion", "test")

def comp_map(edges):
    parent = {k: k for k in keys}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    def union(x, y):
        rx, ry = find(x), find(y)
        if rx != ry: parent[rx] = ry
    for z, p, a, b in sample: union(a, b)
    for name in edges:
        groups = collections.defaultdict(list)
        for k in keys:
            g, gi, r, bk, ck, cu, cq, npk, pz, env = attrs[k]
            if name == "codigo" and g: groups[(g, "int" if gi else "glob")].append(k)
            if name == "familia" and bk: groups[(bk, ck)].append(k)
            if name == "marca" and bk: groups[bk].append(k)
        for ks in groups.values():
            for k in ks[1:]: union(ks[0], k)
    comps = collections.defaultdict(list)
    for s in sample: comps[find(s[2])].append(s)
    return comps

def v1(comps):
    out = {}
    for root, items in comps.items():
        r = RAT["Z1"] if any(i[0] in RAT for i in items) else DEF
        u = int(sk(min(x for i in items for x in i[2:]))[:8], 16) / 2**32
        out[root] = DIVS[0] if u < r[0] else DIVS[1] if u < r[0] + r[1] else DIVS[2]
    return out

def v2(comps):
    target = collections.Counter()
    zc = collections.Counter(s[0] for s in sample)
    for z, n in zc.items():
        r = RAT.get(z, DEF)
        for d, f in zip(DIVS, r): target[(z, d)] = n * f
    got = collections.Counter(); out = {}
    order = sorted(comps, key=lambda root: (-len(comps[root]), sk(min(x for i in comps[root] for x in i[2:]))))
    for root in order:
        comp_z = collections.Counter(i[0] for i in comps[root])
        best = max(DIVS, key=lambda d: (sum(c * (target[(z, d)] - got[(z, d)]) / max(target[(z, d)], 1) for z, c in comp_z.items()), -DIVS.index(d)))
        out[root] = best
        for z, c in comp_z.items(): got[(z, best)] += c
    return out

for label, edges in [("pares+código+familia", ["codigo", "familia"]), ("pares+código+marca", ["codigo", "marca"])]:
    comps = comp_map(edges)
    for vname, fn in (("V1 regla fija", v1), ("V2 balanceado", v2)):
        div = fn(comps)
        cnt = collections.Counter((s[0], div[root]) for root, items in comps.items() for s in items)
        row = "  ".join(f"{z}:" + "/".join(str(cnt[(z, d)]) for d in DIVS) for z in ("Z1","Z2","Z3","Z4","Z5","Z6"))
        print(f"{label:<22} {vname:<14} {row}")
# marcas compartidas entre divisiones con agrupación por familia (fuga residual a nivel marca)
comps = comp_map(["codigo", "familia"]); div = v2(comps)
bd = collections.defaultdict(set)
for root, items in comps.items():
    for s in items:
        for k in s[2:]:
            bk = attrs[k][3]
            if bk: bd[bk].add(div[root])
print("con familia+V2: marcas presentes en test que también están en entrenamiento:",
      sum(1 for v in bd.values() if "test" in v and "entrenamiento" in v), "de", sum(1 for v in bd.values() if "test" in v))
