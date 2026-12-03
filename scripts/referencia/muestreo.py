"""Muestreo estratificado, divisiones balanceadas y sellado del conjunto de referencia."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
import re
from typing import Any

import duckdb
import polars as pl

from scripts.referencia.baseline_v0 import BASELINE_VERSION, load_day, extract_v0
from scripts.referencia.universo import load_features, build_idf, build_universe

SEMILLA = 20261116
LIMA_TZ = timezone(timedelta(hours=-5))

ZONAS = ("Z1", "Z2", "Z3", "Z4", "Z5", "Z6")
PAREJAS = ("metro-wong", "plazavea-cencosud", "tottus-otras", "marketplace")
CATEGORIAS = ("alimentos", "higiene", "limpieza", "mascotas", "otros")

CUOTAS_F2_ZONA_PAREJA = {
    "Z1": {"metro-wong": 90, "plazavea-cencosud": 180, "marketplace": 30},
    "Z2": {"metro-wong": 30, "plazavea-cencosud": 60, "marketplace": 10},
    "Z3": {"metro-wong": 60, "plazavea-cencosud": 90, "tottus-otras": 150},
    "Z4": {"metro-wong": 50, "plazavea-cencosud": 75, "tottus-otras": 125},
    "Z5": {"metro-wong": 40, "plazavea-cencosud": 60, "tottus-otras": 100},
    "Z6": {"metro-wong": 10, "plazavea-cencosud": 15, "tottus-otras": 25},
}

CUOTAS_PILOTO_F2_ZONA = {
    "Z1": 25,
    "Z2": 8,
    "Z3": 25,
    "Z4": 21,
    "Z5": 17,
    "Z6": 4,
}

CUOTAS_F1_TIENDA = {
    "tottus": 100,
    "plazavea": 100,
    "metro": 70,
    "wong": 70,
    "marketplace": 60,
}

CUOTAS_PILOTO_F1_TIENDA = {
    "tottus": 10,
    "plazavea": 10,
    "metro": 7,
    "wong": 7,
    "marketplace": 6,
}

PATRONES = (
    "combo",
    "pesable",
    "multipack",
    "decimal",
    "solo_piezas",
    "sin_medida",
    "normal",
)

RAT_F2 = {"Z1": (0.25, 0.10, 0.65), "Z3": (0.25, 0.10, 0.65)}
DEF_F2 = (0.40, 0.30, 0.30)
RAT_F1 = (0.40, 0.20, 0.40)
DIVS = ("entrenamiento", "calibracion", "test")


def stable_key(clave: str) -> str:
    """Devuelve sha256(f'{SEMILLA}:{clave}') en hex."""
    return hashlib.sha256(f"{SEMILLA}:{clave}".encode()).hexdigest()


def allocate(
    population: dict[str, int], total: int, floor_frac: float = 0.08
) -> dict[str, int]:
    """Reparte total entre las celdas de population con piso y mayor resto."""
    pop = {k: v for k, v in population.items() if v > 0}
    if not pop or total <= 0:
        return {k: 0 for k in population}

    sum_pop = sum(pop.values())
    if sum_pop <= total:
        res = {k: 0 for k in population}
        res.update(pop)
        return res

    assigned = {k: 0 for k in population}
    # 1. Piso por celda no vacía
    for k, v in pop.items():
        floor = round(floor_frac * total)
        give = min(v, floor)
        assigned[k] = give

    remaining = total - sum(assigned.values())
    while remaining > 0:
        # Capacidad que le queda a cada celda
        cap = {k: pop[k] - assigned[k] for k in pop if pop[k] > assigned[k]}
        if not cap:
            break
        sum_cap = sum(cap.values())
        if sum_cap <= remaining:
            for k, c in cap.items():
                assigned[k] += c
            remaining -= sum_cap
            break

        # Reparto proporcional a la capacidad
        shares = {}
        for k, c in cap.items():
            exact = (c / sum_cap) * remaining
            base = int(exact)
            frac = exact - base
            shares[k] = (base, frac, pop[k])

        for k, (base, _, _) in shares.items():
            assigned[k] += base
            remaining -= base

        if remaining > 0:
            # Desempate: mayor fracción, luego mayor población, luego clave
            sorted_cells = sorted(
                shares.keys(),
                key=lambda k: (-shares[k][1], -shares[k][2], k),
            )
            for k in sorted_cells:
                if assigned[k] < pop[k]:
                    assigned[k] += 1
                    remaining -= 1
                    if remaining == 0:
                        break

    return assigned


def allocate_parejas_zone(
    parejas_cfg: dict[str, int], z_pop: dict[str, int]
) -> dict[str, int]:
    """Asigna cuotas por pareja en una zona según la tabla del plan base.

    Cada pareja recibe su cuota pedida. Si la población no alcanza, toma todo lo
    disponible y el faltante se reparte proporcionalmente con allocate entre las
    otras parejas que aún tienen capacidad sobrante en la misma zona.
    """
    alloc = {}
    shortfall = 0
    remaining_caps = {}
    for par, target in parejas_cfg.items():
        avail = z_pop.get(par, 0)
        if avail < target:
            alloc[par] = avail
            shortfall += (target - avail)
        else:
            alloc[par] = target
            remaining_caps[par] = avail - target

    if shortfall > 0 and remaining_caps and sum(remaining_caps.values()) > 0:
        extra = allocate(remaining_caps, shortfall, floor_frac=0.0)
        for par, add in extra.items():
            alloc[par] += add
    return alloc


def classify_pattern(row: dict[str, Any]) -> str:
    """Clasifica el producto en uno de los 7 patrones F1."""
    raw_name = row.get("raw_name") or ""
    # 1. combo: + en el nombre, o \bpack\b seguido luego de :
    if "+" in raw_name or re.search(r"\bpack\b.*:", raw_name, re.IGNORECASE):
        return "combo"
    # 2. pesable: measurement_unit == "kg"
    if row.get("measurement_unit") == "kg":
        return "pesable"
    # 3. multipack: n_pack > 1
    n_pack = row.get("n_pack")
    if n_pack is not None and n_pack > 1:
        return "multipack"
    # 4. decimal: el nombre contiene \d[.,]\d
    if re.search(r"\d[.,]\d", raw_name):
        return "decimal"
    # 5. solo_piezas: piezas no nulo
    if row.get("piezas") is not None:
        return "solo_piezas"
    # 6. sin_medida: c_unit y piezas nulos
    if row.get("c_unit") is None and row.get("piezas") is None:
        return "sin_medida"
    # 7. normal
    return "normal"


def related_groups(
    pairs: list[dict[str, Any]], names: list[dict[str, Any]]
) -> dict[str, str]:
    """Union-find sobre las claves retailer:sku_id de F1 y F2.

    Une dos claves si:
    1. aparecen en un mismo par de F2;
    2. comparten código (mismo gtin; los internos, solo entre Metro y Wong);
    3. tienen la misma brand_key no vacía.
    """
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x: str, y: str) -> None:
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[rx] = ry

    items_by_key: dict[str, dict[str, Any]] = {}
    for p in pairs:
        for side in ("a", "b"):
            k = f"{p[side]['retailer']}:{p[side]['sku_id']}"
            parent[k] = k
            items_by_key[k] = p[side]
    for n in names:
        prod = n["producto"]
        k = f"{prod['retailer']}:{prod['sku_id']}"
        parent[k] = k
        items_by_key[k] = prod

    # 1. Mismo par de F2
    for p in pairs:
        ka = f"{p['a']['retailer']}:{p['a']['sku_id']}"
        kb = f"{p['b']['retailer']}:{p['b']['sku_id']}"
        union(ka, kb)

    # 2. Comparten código
    code_groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for k, item in items_by_key.items():
        gtin = item.get("gtin")
        gi = bool(item.get("gtin_interno"))
        ret = item.get("retailer")
        if gtin:
            scope = "int" if (gi and ret in ("metro", "wong")) else ("glob" if not gi else f"other_{ret}")
            code_groups[(gtin, scope)].append(k)
    for ks in code_groups.values():
        for k in ks[1:]:
            union(ks[0], k)

    # 3. Misma brand_key no vacía
    brand_groups: dict[str, list[str]] = defaultdict(list)
    for k, item in items_by_key.items():
        bk = item.get("brand_key")
        if not bk and item.get("brand"):
            bk = re.sub(r"\s+", "", item["brand"].lower())
        if bk:
            brand_groups[bk].append(k)
    for ks in brand_groups.values():
        for k in ks[1:]:
            union(ks[0], k)

    return {k: find(k) for k in parent}


def assign_divisions(
    pairs: list[dict[str, Any]], names: list[dict[str, Any]]
) -> None:
    """Asigna division ('entrenamiento', 'calibracion', 'test') a cada ítem.

    Las repeticiones heredan la división del original.
    """
    orig_pairs = [p for p in pairs if not p.get("rep_of")]
    orig_names = [n for n in names if not n.get("rep_of")]

    groups_map = related_groups(orig_pairs, orig_names)

    comp_pairs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    comp_names: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for p in orig_pairs:
        ka = f"{p['a']['retailer']}:{p['a']['sku_id']}"
        root = groups_map[ka]
        comp_pairs[root].append(p)

    for n in orig_names:
        k = f"{n['producto']['retailer']}:{n['producto']['sku_id']}"
        root = groups_map[k]
        comp_names[root].append(n)

    all_roots = set(comp_pairs.keys()) | set(comp_names.keys())

    target: dict[tuple[str, str], float] = defaultdict(float)

    f2_zone_counts = Counter(p["zona"] for p in orig_pairs)
    for z, count in f2_zone_counts.items():
        r = RAT_F2.get(z, DEF_F2)
        for d, frac in zip(DIVS, r, strict=True):
            target[(f"F2_{z}", d)] = count * frac

    f1_store_counts = Counter(n["tienda"] for n in orig_names)
    for s, count in f1_store_counts.items():
        for d, frac in zip(DIVS, RAT_F1, strict=True):
            target[(f"F1_{s}", d)] = count * frac

    def sort_key(root: str) -> tuple[int, str]:
        total_items = len(comp_pairs[root]) + len(comp_names[root])
        keys_in_comp = set()
        for p in comp_pairs[root]:
            keys_in_comp.add(f"{p['a']['retailer']}:{p['a']['sku_id']}")
            keys_in_comp.add(f"{p['b']['retailer']}:{p['b']['sku_id']}")
        for n in comp_names[root]:
            keys_in_comp.add(f"{n['producto']['retailer']}:{n['producto']['sku_id']}")
        min_key = min(keys_in_comp) if keys_in_comp else root
        return (-total_items, stable_key(min_key))

    sorted_roots = sorted(all_roots, key=sort_key)

    assigned_div: dict[str, str] = {}
    got: dict[tuple[str, str], int] = defaultdict(int)

    for root in sorted_roots:
        strata_counts: Counter[str] = Counter()
        for p in comp_pairs[root]:
            strata_counts[f"F2_{p['zona']}"] += 1
        for n in comp_names[root]:
            strata_counts[f"F1_{n['tienda']}"] += 1

        def score_div(d: str, sc_counts: Counter[str] = strata_counts) -> tuple[float, int]:
            sc = sum(
                c * (target[(st, d)] - got[(st, d)]) / max(target[(st, d)], 1.0)
                for st, c in sc_counts.items()
            )
            tie_order = -DIVS.index(d)
            return (sc, tie_order)

        best_d = max(DIVS, key=score_div)
        assigned_div[root] = best_d
        for st, c in strata_counts.items():
            got[(st, best_d)] += c

    for p in orig_pairs:
        ka = f"{p['a']['retailer']}:{p['a']['sku_id']}"
        p["division"] = assigned_div[groups_map[ka]]

    for n in orig_names:
        k = f"{n['producto']['retailer']}:{n['producto']['sku_id']}"
        n["division"] = assigned_div[groups_map[k]]

    pairs_by_id = {p["item_id"]: p for p in orig_pairs}
    for p in pairs:
        if p.get("rep_of"):
            p["division"] = pairs_by_id[p["rep_of"]]["division"]

    names_by_id = {n["item_id"]: n for n in orig_names}
    for n in names:
        if n.get("rep_of"):
            n["division"] = names_by_id[n["rep_of"]]["division"]

    # Comprobar tolerancia ±3 ítems por zona en cada división cuando F2 tiene su tamaño completo (1200)
    if len(orig_pairs) == 1200:
        for z in ZONAS:
            r = RAT_F2.get(z, DEF_F2)
            total_z = f2_zone_counts[z]
            for d, frac in zip(DIVS, r, strict=True):
                exp_target = total_z * frac
                actual = sum(1 for p in orig_pairs if p["zona"] == z and p["division"] == d)
                if abs(actual - exp_target) > 3.01:
                    raise ValueError(
                        f"Tolerancia excedida en F2 zona {z} división {d}: esperado {exp_target}, obtenido {actual}"
                    )


def build_f1_universe(df_feats: pl.DataFrame) -> list[dict[str, Any]]:
    """Genera la lista de productos candidatos para F1."""
    rows = df_feats.to_dicts()
    f1_list = []
    for r in rows:
        tienda = "marketplace" if r.get("mkt") else r.get("retailer")
        patron = classify_pattern(r)
        categoria = r.get("macro") or "otros"
        item = {
            "key": f"{r['retailer']}:{r['sku_id']}",
            "tienda": tienda,
            "patron": patron,
            "categoria": categoria,
            "producto": {
                "retailer": r["retailer"],
                "sku_id": r["sku_id"],
                "mkt": r["mkt"],
                "raw_name": r["raw_name"],
                "brand": r["brand"],
                "departamento": r["departamento"],
                "category_path": r["category_path"],
                "product_url": r["product_url"],
                "gtin": r["gtin"],
                "gtin_interno": r["gtin_interno"],
                "measurement_unit": r["measurement_unit"],
                "brand_key": r.get("brand_key"),
                "c_unit": r.get("c_unit"),
                "c_qty": r.get("c_qty"),
                "n_pack": r.get("n_pack"),
                "piezas": r.get("piezas"),
            },
        }
        f1_list.append(item)
    return f1_list


def sample_pilot_and_reference(
    con: duckdb.DuckDBPyConnection,
    df_feats: pl.DataFrame,
    keep_existing_pilot: bool,
    out_dir: Path,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    dict[str, Any],
]:
    """Muestrea el piloto y la referencia de forma eficiente sobre DuckDB."""
    f1_names_all = build_f1_universe(df_feats)

    f2_cell_counts = {
        (z, p, c): n
        for z, p, c, n in con.sql(
            "select zona, pareja, categoria, count(*) from pares group by all"
        ).fetchall()
    }

    if keep_existing_pilot:
        pilot_pairs = []
        with (out_dir / "pares_piloto.jsonl").open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    pilot_pairs.append(json.loads(line))
        pilot_names = []
        with (out_dir / "nombres_piloto.jsonl").open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    pilot_names.append(json.loads(line))

        excluded_skus = set()
        pilot_gtins = set()
        for p in pilot_pairs:
            for side in ("a", "b"):
                excluded_skus.add(f"{p[side]['retailer']}:{p[side]['sku_id']}")
                g, gi, ret = (
                    p[side].get("gtin"),
                    bool(p[side].get("gtin_interno")),
                    p[side].get("retailer"),
                )
                if g:
                    scope = (
                        "int"
                        if (gi and ret in ("metro", "wong"))
                        else ("glob" if not gi else f"other_{ret}")
                    )
                    pilot_gtins.add((g, scope))
        for n in pilot_names:
            prod = n["producto"]
            excluded_skus.add(f"{prod['retailer']}:{prod['sku_id']}")
            g, gi, ret = (
                prod.get("gtin"),
                bool(prod.get("gtin_interno")),
                prod.get("retailer"),
            )
            if g:
                scope = (
                    "int"
                    if (gi and ret in ("metro", "wong"))
                    else ("glob" if not gi else f"other_{ret}")
                )
                pilot_gtins.add((g, scope))

    else:
        # Muestreo de F2 Piloto
        pilot_quotas_f2 = {}
        for z, z_quota in CUOTAS_PILOTO_F2_ZONA.items():
            z_cells = {
                (par, cat): f2_cell_counts.get((z, par, cat), 0)
                for par in [
                    "metro-wong",
                    "plazavea-cencosud",
                    "tottus-otras",
                    "marketplace",
                ]
                for cat in CATEGORIAS
            }
            by_pareja: defaultdict[str, int] = defaultdict(int)
            for (par, _cat), n in z_cells.items():
                by_pareja[par] += n
            par_alloc = allocate(by_pareja, z_quota, floor_frac=0.08)
            for par, p_q in par_alloc.items():
                if p_q <= 0:
                    continue
                cat_pop = {
                    cat: z_cells[(par, cat)]
                    for cat in CATEGORIAS
                    if z_cells[(par, cat)] > 0
                }
                cat_alloc = allocate(cat_pop, p_q, floor_frac=0.08)
                for cat, c_q in cat_alloc.items():
                    if c_q > 0:
                        pilot_quotas_f2[(z, par, cat)] = c_q

        pilot_pairs = []
        for (z, par, cat), quota in pilot_quotas_f2.items():
            q = f"""
            select a.retailer, a.sku_id, a.key, a.mkt, a.raw_name, a.brand, a.departamento, a.category_path,
                   a.product_url, a.gtin, a.gtin_interno, a.measurement_unit, a.brand_key, a.c_unit, a.c_qty, a.n_pack, a.piezas,
                   b.retailer, b.sku_id, b.key, b.mkt, b.raw_name, b.brand, b.departamento, b.category_path,
                   b.product_url, b.gtin, b.gtin_interno, b.measurement_unit, b.brand_key, b.c_unit, b.c_qty, b.n_pack, b.piezas
            from pares p join f a on a.id = p.a_id join f b on b.id = p.b_id
            where p.zona = '{z}' and p.pareja = '{par}' and p.categoria = '{cat}'
            order by sha256('20261116:piloto|' || a.key || '|' || b.key)
            limit {quota}
            """
            for r in con.sql(q).fetchall():
                pi = quota / f2_cell_counts[(z, par, cat)]
                pilot_pairs.append({
                    "zona": z,
                    "pareja": par,
                    "categoria": cat,
                    "pi": pi,
                    "division": "piloto",
                    "a": {
                        "retailer": r[0],
                        "sku_id": r[1],
                        "key": r[2],
                        "mkt": r[3],
                        "raw_name": r[4],
                        "brand": r[5],
                        "departamento": r[6],
                        "category_path": r[7],
                        "product_url": r[8],
                        "gtin": r[9],
                        "gtin_interno": r[10],
                        "measurement_unit": r[11],
                        "brand_key": r[12],
                        "c_unit": r[13],
                        "c_qty": r[14],
                        "n_pack": r[15],
                        "piezas": r[16],
                    },
                    "b": {
                        "retailer": r[17],
                        "sku_id": r[18],
                        "key": r[19],
                        "mkt": r[20],
                        "raw_name": r[21],
                        "brand": r[22],
                        "departamento": r[23],
                        "category_path": r[24],
                        "product_url": r[25],
                        "gtin": r[26],
                        "gtin_interno": r[27],
                        "measurement_unit": r[28],
                        "brand_key": r[29],
                        "c_unit": r[30],
                        "c_qty": r[31],
                        "n_pack": r[32],
                        "piezas": r[33],
                    },
                })

        # Muestreo de F1 Piloto
        f1_by_tienda = defaultdict(list)
        for n in f1_names_all:
            f1_by_tienda[n["tienda"]].append(n)

        pilot_names = []
        for tienda, t_quota in CUOTAS_PILOTO_F1_TIENDA.items():
            t_names = f1_by_tienda[tienda]
            by_pat = defaultdict(list)
            for n in t_names:
                by_pat[n["patron"]].append(n)
            pat_alloc = allocate(
                {p: len(items_l) for p, items_l in by_pat.items()},
                t_quota,
                floor_frac=1.0 / 7.0,
            )
            for pat, p_q in pat_alloc.items():
                if p_q <= 0:
                    continue
                by_cat = defaultdict(list)
                for n in by_pat[pat]:
                    by_cat[n["categoria"]].append(n)
                cat_alloc = allocate(
                    {c: len(items_l) for c, items_l in by_cat.items()},
                    p_q,
                    floor_frac=0.08,
                )
                for cat, c_q in cat_alloc.items():
                    if c_q <= 0:
                        continue
                    cat_sorted = sorted(
                        by_cat[cat], key=lambda n: stable_key(f"piloto|{n['key']}")
                    )
                    for item in cat_sorted[:c_q]:
                        item_copy = dict(item)
                        item_copy["pi"] = c_q / len(cat_sorted)
                        item_copy["division"] = "piloto"
                        pilot_names.append(item_copy)

        # Exclusiones de piloto
        excluded_skus = set()
        pilot_gtins = set()
        for p in pilot_pairs:
            for side in ("a", "b"):
                excluded_skus.add(p[side]["key"])
                g, gi, ret = (
                    p[side].get("gtin"),
                    bool(p[side].get("gtin_interno")),
                    p[side].get("retailer"),
                )
                if g:
                    scope = (
                        "int"
                        if (gi and ret in ("metro", "wong"))
                        else ("glob" if not gi else f"other_{ret}")
                    )
                    pilot_gtins.add((g, scope))
        for n in pilot_names:
            prod = n["producto"]
            excluded_skus.add(n["key"])
            g, gi, ret = (
                prod.get("gtin"),
                bool(prod.get("gtin_interno")),
                prod.get("retailer"),
            )
            if g:
                scope = (
                    "int"
                    if (gi and ret in ("metro", "wong"))
                    else ("glob" if not gi else f"other_{ret}")
                )
                pilot_gtins.add((g, scope))

        # Asignar item_id preliminar y orden a piloto
        pilot_pairs_sorted = sorted(
            pilot_pairs,
            key=lambda p: stable_key(f"{p['a']['key']}|{p['b']['key']}"),
        )
        for idx, p in enumerate(pilot_pairs_sorted, 1):
            p["item_id"] = f"P{idx:04d}"
            p["rep_of"] = None
            p["orden"] = idx - 1
            h = stable_key(p["item_id"])
            if int(h[0], 16) & 1:
                p["a"], p["b"] = p["b"], p["a"]
        pilot_pairs = pilot_pairs_sorted

        pilot_names_sorted = sorted(
            pilot_names, key=lambda n: stable_key(n["key"])
        )
        for idx, n in enumerate(pilot_names_sorted, 1):
            n["item_id"] = f"N{idx:03d}"
            n["rep_of"] = None
            n["orden"] = idx - 1
        pilot_names = pilot_names_sorted

    # Añadir a excluded_skus los que comparten gtin con el piloto
    for row in con.sql(
        "select key, gtin, gtin_interno, retailer from f where gtin is not null"
    ).fetchall():
        k, g, gi, ret = row[0], row[1], bool(row[2]), row[3]
        scope = (
            "int"
            if (gi and ret in ("metro", "wong"))
            else ("glob" if not gi else f"other_{ret}")
        )
        if (g, scope) in pilot_gtins:
            excluded_skus.add(k)

    excl_df = pl.DataFrame({"key": list(excluded_skus)})
    con.register("excl_skus_df", excl_df)
    con.execute(
        """
        create or replace table excl_skus as select key from excl_skus_df;
        create or replace table pares_clean as
        select p.*, a.key as a_key, b.key as b_key
        from pares p
        join f a on a.id = p.a_id
        join f b on b.id = p.b_id
        left join excl_skus ea on ea.key = a.key
        left join excl_skus eb on eb.key = b.key
        where ea.key is null and eb.key is null;
        """
    )
    con.unregister("excl_skus_df")

    ref_cell_counts = {
        (z, p, c): n
        for z, p, c, n in con.sql(
            "select zona, pareja, categoria, count(*) from pares_clean group by all"
        ).fetchall()
    }

    universo_stats: dict[str, Any] = {
        "f2_cuotas_pedidas": {},
        "f2_cuotas_logradas": {},
        "f2_poblacion_N": {},
        "f1_cuotas_pedidas": {},
        "f1_cuotas_logradas": {},
        "f1_poblacion_N": {},
    }

    # Cuotas de F2 Referencia
    ref_quotas_f2 = {}
    for z, parejas_cfg in CUOTAS_F2_ZONA_PAREJA.items():
        z_pop: defaultdict[str, int] = defaultdict(int)
        for (rz, rpar, _rcat), n in ref_cell_counts.items():
            if rz == z:
                z_pop[rpar] += n
        alloc_parejas = allocate_parejas_zone(parejas_cfg, z_pop)
        for par, par_quota in alloc_parejas.items():
            cell_key = f"{z}|{par}"
            universo_stats["f2_cuotas_pedidas"][cell_key] = parejas_cfg.get(par, 0)
            universo_stats["f2_poblacion_N"][cell_key] = z_pop.get(par, 0)

            cat_pop = {
                cat: ref_cell_counts.get((z, par, cat), 0)
                for cat in CATEGORIAS
                if ref_cell_counts.get((z, par, cat), 0) > 0
            }
            cat_alloc = allocate(cat_pop, par_quota, floor_frac=0.08)
            par_logrado = 0
            for cat, cat_quota in cat_alloc.items():
                if cat_quota > 0:
                    ref_quotas_f2[(z, par, cat)] = cat_quota
                    par_logrado += cat_quota
            universo_stats["f2_cuotas_logradas"][cell_key] = par_logrado

    # Muestreo de F2 Referencia
    sampled_f2 = []
    for (z, par, cat), quota in ref_quotas_f2.items():
        q = f"""
        select a.retailer, a.sku_id, a.key, a.mkt, a.raw_name, a.brand, a.departamento, a.category_path,
               a.product_url, a.gtin, a.gtin_interno, a.measurement_unit, a.brand_key, a.c_unit, a.c_qty, a.n_pack, a.piezas,
               b.retailer, b.sku_id, b.key, b.mkt, b.raw_name, b.brand, b.departamento, b.category_path,
               b.product_url, b.gtin, b.gtin_interno, b.measurement_unit, b.brand_key, b.c_unit, b.c_qty, b.n_pack, b.piezas
        from pares_clean p join f a on a.id = p.a_id join f b on b.id = p.b_id
        where p.zona = '{z}' and p.pareja = '{par}' and p.categoria = '{cat}'
        order by sha256('20261116:' || a.key || '|' || b.key)
        limit {quota}
        """
        for r in con.sql(q).fetchall():
            pi = quota / ref_cell_counts[(z, par, cat)]
            sampled_f2.append({
                "zona": z,
                "pareja": par,
                "categoria": cat,
                "pi": pi,
                "a": {
                    "retailer": r[0],
                    "sku_id": r[1],
                    "key": r[2],
                    "mkt": r[3],
                    "raw_name": r[4],
                    "brand": r[5],
                    "departamento": r[6],
                    "category_path": r[7],
                    "product_url": r[8],
                    "gtin": r[9],
                    "gtin_interno": r[10],
                    "measurement_unit": r[11],
                    "brand_key": r[12],
                    "c_unit": r[13],
                    "c_qty": r[14],
                    "n_pack": r[15],
                    "piezas": r[16],
                },
                "b": {
                    "retailer": r[17],
                    "sku_id": r[18],
                    "key": r[19],
                    "mkt": r[20],
                    "raw_name": r[21],
                    "brand": r[22],
                    "departamento": r[23],
                    "category_path": r[24],
                    "product_url": r[25],
                    "gtin": r[26],
                    "gtin_interno": r[27],
                    "measurement_unit": r[28],
                    "brand_key": r[29],
                    "c_unit": r[30],
                    "c_qty": r[31],
                    "n_pack": r[32],
                    "piezas": r[33],
                },
            })

    # Muestreo de F1 Referencia
    f1_clean = [n for n in f1_names_all if n["key"] not in excluded_skus]
    f1_clean_by_tienda = defaultdict(list)
    for n in f1_clean:
        f1_clean_by_tienda[n["tienda"]].append(n)

    sampled_f1 = []
    for tienda, t_quota in CUOTAS_F1_TIENDA.items():
        t_names = f1_clean_by_tienda[tienda]
        by_pat = defaultdict(list)
        for n in t_names:
            by_pat[n["patron"]].append(n)
        pat_alloc = allocate(
            {p: len(items_l) for p, items_l in by_pat.items()},
            t_quota,
            floor_frac=1.0 / 7.0,
        )
        for pat, p_q in pat_alloc.items():
            cell_key = f"{tienda}|{pat}"
            universo_stats["f1_cuotas_pedidas"][cell_key] = p_q
            universo_stats["f1_poblacion_N"][cell_key] = len(by_pat[pat])

            if p_q <= 0:
                universo_stats["f1_cuotas_logradas"][cell_key] = 0
                continue
            by_cat = defaultdict(list)
            for n in by_pat[pat]:
                by_cat[n["categoria"]].append(n)
            cat_alloc = allocate(
                {c: len(items_l) for c, items_l in by_cat.items()},
                p_q,
                floor_frac=0.08,
            )
            pat_logrado = 0
            for cat, c_q in cat_alloc.items():
                if c_q <= 0:
                    continue
                cat_sorted = sorted(
                    by_cat[cat], key=lambda n: stable_key(n["key"])
                )
                for item in cat_sorted[:c_q]:
                    item_copy = dict(item)
                    item_copy["pi"] = c_q / len(cat_sorted)
                    sampled_f1.append(item_copy)
                pat_logrado += c_q
            universo_stats["f1_cuotas_logradas"][cell_key] = pat_logrado

    # IDs preliminares
    for idx, p in enumerate(sampled_f2, 1):
        p["item_id"] = f"P{idx:04d}"
        p["rep_of"] = None
        h = stable_key(p["item_id"])
        if int(h[0], 16) & 1:
            p["a"], p["b"] = p["b"], p["a"]

    for idx, n in enumerate(sampled_f1, 1):
        n["item_id"] = f"N{idx:03d}"
        n["rep_of"] = None

    # Repeticiones
    rep_pairs = []
    f2_by_z = defaultdict(list)
    for p in sampled_f2:
        f2_by_z[p["zona"]].append(p)
    z_sizes = {z: len(items_l) for z, items_l in f2_by_z.items()}
    total_f2_rep = min(60, len(sampled_f2))
    alloc_rep_p = allocate(z_sizes, total_f2_rep, floor_frac=0.0)
    rep_p_idx = len(sampled_f2) + 1
    for z, z_list in f2_by_z.items():
        n_rep = alloc_rep_p.get(z, 0)
        z_sorted = sorted(z_list, key=lambda p: stable_key(p["item_id"]))
        for orig in z_sorted[:n_rep]:
            rep_id = f"P{rep_p_idx:04d}"
            rep_p_idx += 1
            rep_item = dict(orig)
            rep_item["item_id"] = rep_id
            rep_item["rep_of"] = orig["item_id"]
            rep_pairs.append(rep_item)

    rep_names = []
    f1_by_t = defaultdict(list)
    for n in sampled_f1:
        f1_by_t[n["tienda"]].append(n)
    t_sizes = {t: len(items_l) for t, items_l in f1_by_t.items()}
    total_f1_rep = min(20, len(sampled_f1))
    alloc_rep_n = allocate(t_sizes, total_f1_rep, floor_frac=0.0)
    rep_n_idx = len(sampled_f1) + 1
    for t, t_list in f1_by_t.items():
        n_rep = alloc_rep_n.get(t, 0)
        t_sorted = sorted(t_list, key=lambda n: stable_key(n["item_id"]))
        for orig in t_sorted[:n_rep]:
            rep_id = f"N{rep_n_idx:03d}"
            rep_n_idx += 1
            rep_item = dict(orig)
            rep_item["item_id"] = rep_id
            rep_item["rep_of"] = orig["item_id"]
            rep_names.append(rep_item)

    all_pairs = sampled_f2 + rep_pairs
    all_names = sampled_f1 + rep_names

    assign_divisions(all_pairs, all_names)

    orig_f2_sorted = sorted(sampled_f2, key=lambda p: stable_key(p["item_id"]))
    f2_pos_map = {}
    for pos, p in enumerate(orig_f2_sorted):
        p["orden"] = pos
        f2_pos_map[p["item_id"]] = pos

    for rep_p in rep_pairs:
        orig_pos = f2_pos_map[rep_p["rep_of"]]
        offset = 100 + (int(stable_key(rep_p["item_id"])[:4], 16) % 200)
        rep_p["orden"] = orig_pos + offset

    all_pairs_ordered = sorted(
        all_pairs, key=lambda p: (p["orden"], p["item_id"])
    )
    for pos, p in enumerate(all_pairs_ordered):
        p["orden"] = pos

    orig_f1_sorted = sorted(sampled_f1, key=lambda n: stable_key(n["item_id"]))
    f1_pos_map = {}
    for pos, n in enumerate(orig_f1_sorted):
        n["orden"] = pos
        f1_pos_map[n["item_id"]] = pos

    for rep_n in rep_names:
        orig_pos = f1_pos_map[rep_n["rep_of"]]
        offset = 100 + (int(stable_key(rep_n["item_id"])[:4], 16) % 200)
        rep_n["orden"] = orig_pos + offset

    all_names_ordered = sorted(
        all_names, key=lambda n: (n["orden"], n["item_id"])
    )
    for pos, n in enumerate(all_names_ordered):
        n["orden"] = pos

    # Renombrar ítems de referencia según su orden definitivo en la cola:
    # pares: R0001...R1260 con rep_of actualizado
    # nombres: RN001...RN420 con rep_of actualizado
    pair_id_map = {}
    for p in all_pairs_ordered:
        old_id = p["item_id"]
        new_id = f"R{p['orden'] + 1:04d}"
        pair_id_map[old_id] = new_id
        p["item_id"] = new_id

    for p in all_pairs_ordered:
        if p.get("rep_of"):
            p["rep_of"] = pair_id_map[p["rep_of"]]

    name_id_map = {}
    for n in all_names_ordered:
        old_id = n["item_id"]
        new_id = f"RN{n['orden'] + 1:03d}"
        name_id_map[old_id] = new_id
        n["item_id"] = new_id

    for n in all_names_ordered:
        if n.get("rep_of"):
            n["rep_of"] = name_id_map[n["rep_of"]]

    total_pairs_pop = sum(f2_cell_counts.values())
    clean_pairs_pop = sum(ref_cell_counts.values())
    universo_stats["piloto_pares_excluidos"] = total_pairs_pop - clean_pairs_pop
    universo_stats["piloto_nombres_excluidos"] = len(f1_names_all) - len(f1_clean)

    return (
        pilot_pairs,
        pilot_names,
        all_pairs_ordered,
        all_names_ordered,
        universo_stats,
    )


def serialize_pair_item(p: dict[str, Any]) -> dict[str, Any]:
    """Limpia y da formato a un ítem de pares para JSONL."""
    def clean_side(s: dict[str, Any]) -> dict[str, Any]:
        return {
            "retailer": s["retailer"],
            "sku_id": s["sku_id"],
            "mkt": s["mkt"],
            "raw_name": s["raw_name"],
            "brand": s["brand"],
            "departamento": s["departamento"],
            "category_path": s["category_path"],
            "product_url": s["product_url"],
            "gtin": s["gtin"],
            "gtin_interno": s["gtin_interno"],
            "measurement_unit": s["measurement_unit"],
        }

    return {
        "item_id": p["item_id"],
        "rep_of": p.get("rep_of"),
        "orden": p["orden"],
        "division": p["division"],
        "zona": p["zona"],
        "pareja": p["pareja"],
        "categoria": p["categoria"],
        "pi": p["pi"],
        "a": clean_side(p["a"]),
        "b": clean_side(p["b"]),
    }


def serialize_name_item(n: dict[str, Any]) -> dict[str, Any]:
    """Limpia y da formato a un ítem de nombres para JSONL."""
    prod = n["producto"]
    return {
        "item_id": n["item_id"],
        "rep_of": n.get("rep_of"),
        "orden": n["orden"],
        "division": n["division"],
        "tienda": n["tienda"],
        "patron": n["patron"],
        "categoria": n["categoria"],
        "pi": n["pi"],
        "producto": {
            "retailer": prod["retailer"],
            "sku_id": prod["sku_id"],
            "mkt": prod["mkt"],
            "raw_name": prod["raw_name"],
            "brand": prod["brand"],
            "departamento": prod["departamento"],
            "category_path": prod["category_path"],
            "product_url": prod["product_url"],
            "gtin": prod["gtin"],
            "gtin_interno": prod["gtin_interno"],
            "measurement_unit": prod["measurement_unit"],
        },
    }


def compute_dataset_hash(df_day: pl.DataFrame) -> str:
    """Calcula sha256 sobre las filas de load_day, ordenadas por retailer, sku_id

    y serializadas como una línea JSON por fila con sort_keys=True.
    """
    sorted_rows = df_day.sort(["retailer", "sku_id"]).to_dicts()
    hasher = hashlib.sha256()
    for r in sorted_rows:
        line = json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n"
        hasher.update(line.encode("utf-8"))
    return hasher.hexdigest()


def compute_file_sha256(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Muestreo estratificado del conjunto de referencia.")
    parser.add_argument("--dt", required=True, help="Fecha en formato YYYY-MM-DD")
    parser.add_argument("--repo", default=".", help="Ruta al repositorio")
    parser.add_argument("--out", default="tests/fixtures/matching", help="Directorio de salida")
    parser.add_argument("--rehacer-referencia", action="store_true", help="Regenera referencia manteniendo piloto")

    args = parser.parse_args(argv)

    dt_parts = [int(p) for p in args.dt.split("-")]
    day = datetime(dt_parts[0], dt_parts[1], dt_parts[2]).date()

    repo_path = Path(args.repo)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    etiquetas_pares_p = out_dir / "etiquetas_pares.jsonl"
    etiquetas_nombres_p = out_dir / "etiquetas_nombres.jsonl"
    etiquetas_piloto_pares_p = out_dir / "etiquetas_piloto_pares.jsonl"
    etiquetas_piloto_nombres_p = out_dir / "etiquetas_piloto_nombres.jsonl"

    # Verificar si existen etiquetas de referencia
    for p in (etiquetas_pares_p, etiquetas_nombres_p):
        if p.exists() and p.stat().st_size > 0:
            print(f"Error: Etiquetas existentes en {p}. No se puede regenerar.")
            return 1

    piloto_exists = (out_dir / "pares_piloto.jsonl").exists() and (out_dir / "nombres_piloto.jsonl").exists()
    keep_existing_pilot = args.rehacer_referencia and piloto_exists

    df_day = load_day(repo_path, day)
    day_hash = compute_dataset_hash(df_day)
    df_feats = extract_v0(df_day.lazy()).collect()

    con = duckdb.connect()
    con.execute("set threads=16")
    load_features(con, df_feats)
    idf_dict = build_idf(con)
    build_universe(con, df_feats)

    (
        pilot_pairs,
        pilot_names,
        ref_pairs,
        ref_names,
        universo_stats,
    ) = sample_pilot_and_reference(con, df_feats, keep_existing_pilot, out_dir)

    universo_stats["dt"] = args.dt
    universo_stats["baseline"] = BASELINE_VERSION
    universo_stats["day_sha256"] = day_hash

    # Escribir idf_v0.json
    with (out_dir / "idf_v0.json").open("w", encoding="utf-8") as f:
        json.dump(idf_dict, f, indent=2, sort_keys=True)

    # Escribir universo.json
    with (out_dir / "universo.json").open("w", encoding="utf-8") as f:
        json.dump(universo_stats, f, indent=2, sort_keys=True)

    # Escribir piloto si no se está reusando
    if not keep_existing_pilot:
        with (out_dir / "pares_piloto.jsonl").open("w", encoding="utf-8") as f:
            for pair_item in pilot_pairs:
                f.write(json.dumps(serialize_pair_item(pair_item), ensure_ascii=False) + "\n")
        with (out_dir / "nombres_piloto.jsonl").open("w", encoding="utf-8") as f:
            for n in pilot_names:
                f.write(json.dumps(serialize_name_item(n), ensure_ascii=False) + "\n")

    # Escribir divisiones de referencia
    for div in DIVS:
        pairs_div = [p for p in ref_pairs if p["division"] == div]
        names_div = [n for n in ref_names if n["division"] == div]

        with (out_dir / f"pares_{div}.jsonl").open("w", encoding="utf-8") as f:
            for pair_item in pairs_div:
                f.write(json.dumps(serialize_pair_item(pair_item), ensure_ascii=False) + "\n")

        with (out_dir / f"nombres_{div}.jsonl").open("w", encoding="utf-8") as f:
            for n in names_div:
                f.write(json.dumps(serialize_name_item(n), ensure_ascii=False) + "\n")

    # Crear archivos de etiquetas vacíos si no existen
    for p in (
        etiquetas_pares_p,
        etiquetas_nombres_p,
        etiquetas_piloto_pares_p,
        etiquetas_piloto_nombres_p,
    ):
        if not p.exists():
            p.touch()

    # Escribir sello.json
    sello_files = [
        "idf_v0.json",
        "universo.json",
        "pares_piloto.jsonl",
        "nombres_piloto.jsonl",
        "pares_entrenamiento.jsonl",
        "pares_calibracion.jsonl",
        "pares_test.jsonl",
        "nombres_entrenamiento.jsonl",
        "nombres_calibracion.jsonl",
        "nombres_test.jsonl",
    ]
    sello_hashes = {}
    for fn in sello_files:
        fp = out_dir / fn
        sello_hashes[fn] = compute_file_sha256(fp)

    sello_data = {
        "creado": datetime.now(LIMA_TZ).isoformat(),
        "archivos": sello_hashes,
    }
    with (out_dir / "sello.json").open("w", encoding="utf-8") as f:
        json.dump(sello_data, f, indent=2, sort_keys=True)

    print("Muestreo completado con éxito.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
