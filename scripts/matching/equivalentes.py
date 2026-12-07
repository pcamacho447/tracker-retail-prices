"""Motor declarativo de Grupos de Comparación (`equivalentes` sin marca, § 7.1 y E1.8.5)."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

import polars as pl

from scripts.matching.db import execute_transaction_with_csv, has_columns, query_csv
from scripts.matching.extractor import norm_text
from scripts.matching.identidad import det_uuid
from scripts.matching.plausibilidad import derive_departamento

LIMA_TZ = timezone(timedelta(hours=-5))
DEFAULT_COMPARACION_PATH = Path(__file__).resolve().parent.parent.parent / "config" / "matching" / "comparacion.json"


@dataclass(frozen=True)
class ComparisonRules:
    version: str
    content_hash: str
    tipos: list[dict[str, Any]]


def load_comparison_rules(path: Path = DEFAULT_COMPARACION_PATH) -> ComparisonRules:
    p = Path(path)
    raw = p.read_bytes()
    h = hashlib.sha256(raw).hexdigest()
    data = json.loads(raw.decode("utf-8"))
    semver = str(data.get("semver") or "cg-v1.0.0")
    compiled_tipos: list[dict[str, Any]] = []
    for t in data.get("tipos") or []:
        t_copy = dict(t)
        t_copy["_include_re"] = [re.compile(pat) for pat in t.get("include_any", [])]
        t_copy["_exclude_re"] = [re.compile(pat) for pat in t.get("exclude_any", [])]
        t_copy["_allowed_depts"] = frozenset(norm_text(d) for d in (t.get("allowed_departments") or []) if d)
        t_copy["_excluded_depts"] = frozenset(norm_text(d) for d in (t.get("excluded_departments") or []) if d)
        c_traits = []
        for tr in t.get("traits", []):
            tr_copy = dict(tr)
            tr_copy["_match_re"] = [re.compile(pat) for pat in tr.get("match_any", [])]
            c_traits.append(tr_copy)
        t_copy["_traits"] = c_traits
        compiled_tipos.append(t_copy)
    return ComparisonRules(
        version=f"{semver}+{h[:12]}",
        content_hash=h,
        tipos=compiled_tipos,
    )


def classify_trade_item(
    ti: dict[str, Any],
    rules: ComparisonRules,
) -> dict[str, Any] | None:
    """Asigna un Trade Item a un único Comparison Group usando SOLO reglas declarativas.

    Nunca usa similitud textual. Devuelve None si es combo, al_peso, falta contenido/unidades,
    dispara exclude_any o no cae en ningún rango de tamaño definido.
    """
    if ti.get("combo") or ti.get("al_peso"):
        return None

    cont_tot = ti.get("contenido_total")
    cont_ub = ti.get("contenido_unidad_base")
    pack_u = ti.get("pack_units")

    cont_val: float | None = None
    cont_unit: str | None = None
    if cont_tot is not None and cont_ub is not None:
        try:
            v = float(cont_tot)
            if v > 0:
                cont_val, cont_unit = v, str(cont_ub)
        except (TypeError, ValueError):
            pass

    pack_val: float | None = None
    if pack_u is not None:
        try:
            pu = int(pack_u)
            if pu > 0:
                pack_val = float(pu)
        except (TypeError, ValueError):
            pass

    if cont_val is None and pack_val is None:
        return None

    desc = norm_text(ti.get("commercial_description"))
    ptype = norm_text(ti.get("product_type"))
    dept = norm_text(ti.get("departamento") or "")
    if not desc and not ptype:
        return None

    for tdef in rules.tipos:
        match_source = str(tdef.get("match_source") or "description_and_product_type")
        text = desc if match_source == "description_only" else f"{desc} {ptype}".strip()
        if not text:
            continue

        allowed_depts = tdef.get("_allowed_depts")
        if allowed_depts is None:
            allowed_depts = frozenset(norm_text(d) for d in (tdef.get("allowed_departments") or []) if d)
        excluded_depts = tdef.get("_excluded_depts")
        if excluded_depts is None:
            excluded_depts = frozenset(norm_text(d) for d in (tdef.get("excluded_departments") or []) if d)
        if dept:
            if allowed_depts and not any(d in dept for d in allowed_depts):
                continue
            if excluded_depts and any(d in dept for d in excluded_depts):
                continue
        allowed = tdef.get("allowed_units", [])
        # Seleccionar unidad según la regla (ej. papel higiénico usa pack_units aunque tenga metraje 'm')
        if cont_val is not None and cont_unit in allowed:
            val = cont_val
        elif "u" in allowed and pack_val is not None:
            val = pack_val
        else:
            continue

        inc_re = tdef.get("_include_re")
        exc_re = tdef.get("_exclude_re")
        if inc_re is not None:
            if not any(rx.search(text) for rx in inc_re):
                continue
        elif not any(re.search(pat, text) for pat in tdef.get("include_any", [])):
            continue

        if exc_re is not None:
            if any(rx.search(text) for rx in exc_re):
                continue
        elif any(re.search(pat, text) for pat in tdef.get("exclude_any", [])):
            continue

        # Rasgo clave (primer match en orden de especificidad)
        chosen_trait: tuple[str, str] | None = None
        traits_list: list[dict[str, Any]] = tdef.get("_traits") or tdef.get("traits") or []
        for tr in traits_list:
            m_re = tr.get("_match_re")
            matched_tr = any(rx.search(text) for rx in m_re) if m_re is not None else any(re.search(pat, text) for pat in tr.get("match_any", []))
            if matched_tr:
                chosen_trait = (str(tr["trait_id"]), str(tr["label"]))
                break
        if chosen_trait is None:
            def_tid = tdef.get("default_trait")
            if def_tid is None:
                continue
            def_label = next(
                (str(tr["label"]) for tr in tdef.get("traits", []) if tr["trait_id"] == def_tid),
                str(def_tid),
            )
            chosen_trait = (str(def_tid), def_label)

        # Rango de tamaño (respetando min/max_pack_units si están definidos)
        chosen_bucket: dict[str, Any] | None = None
        for b in tdef.get("size_buckets", []):
            min_pu = b.get("min_pack_units")
            max_pu = b.get("max_pack_units")
            if min_pu is not None and (pack_val is None or pack_val < float(min_pu)):
                continue
            if max_pu is not None and pack_val is not None and pack_val > float(max_pu):
                continue
            if float(b["min_val"]) <= val <= float(b["max_val"]):
                chosen_bucket = b
                break
        if chosen_bucket is None:
            continue

        group_code = f"{tdef['type_id']}:{chosen_trait[0]}:{chosen_bucket['bucket_id']}"
        cg_id = det_uuid(f"cg:{group_code}")
        desc_human = f"{tdef['type_id'].replace('_', ' ')} {chosen_trait[1]}, {chosen_bucket['label']}, por {tdef['comparison_unit']}"

        return {
            "comparison_group_id": cg_id,
            "group_code": group_code,
            "category_id": str(tdef["category_id"]),
            "comparison_unit": str(tdef["comparison_unit"]),
            "group_description": desc_human,
            "comparability_rule": {
                "rule_version": rules.version,
                "group_code": group_code,
                "type_id": tdef["type_id"],
                "trait_id": chosen_trait[0],
                "bucket_id": chosen_bucket["bucket_id"],
                "min_val": chosen_bucket["min_val"],
                "max_val": chosen_bucket["max_val"],
                "allowed_units": tdef["allowed_units"],
            },
        }

    return None


def load_trade_item_departments(
    repo: Path,
    *,
    database: str | None = None,
    env: dict[str, str] | None = None,
    bridge_rows: list[dict[str, Any]] | None = None,
) -> dict[str, str]:
    """Calcula el departamento modal determinístico por trade_item_id desde Parquets."""
    repo = Path(repo).resolve()
    prod_parquets = sorted((repo / "data" / "tablas" / "productos").glob("*.parquet"))
    precio_parquets = sorted((repo / "data" / "tablas" / "precios").glob("*.parquet"))
    if not prod_parquets and not precio_parquets:
        prod_parquets = sorted((repo / "data" / "productos").glob("*.parquet"))
        precio_parquets = sorted((repo / "data" / "precios").glob("*.parquet"))
    if not prod_parquets and not precio_parquets:
        return {}

    if bridge_rows is None:
        bridge_rows = query_csv(
            """
            SELECT trade_item_id::text AS trade_item_id,
                   retailer,
                   sku_id
            FROM bridge_sku_trade_item
            WHERE valid_to IS NULL
            """,
            database=database,
            env=env,
        )
    if not bridge_rows:
        return {}

    sku_dept: dict[tuple[str, str], str] = {}

    def _ingest_parquet(path: Path) -> None:
        schema = pl.read_parquet_schema(path)
        cols = [c for c in ("retailer", "sku_id", "departamento", "category_path") if c in schema]
        if "retailer" not in cols or "sku_id" not in cols:
            return
        df = pl.read_parquet(path, columns=cols)
        for row in df.iter_rows(named=True):
            key = (str(row["retailer"]), str(row["sku_id"]))
            if key in sku_dept:
                continue
            dept = derive_departamento(
                str(row["retailer"]),
                row.get("category_path"),
                row.get("departamento"),
            )
            if dept:
                sku_dept[key] = dept

    for p in reversed(prod_parquets):
        _ingest_parquet(p)
    if precio_parquets:
        _ingest_parquet(precio_parquets[-1])

    counts_by_ti: dict[str, Counter[str]] = {}
    for br in bridge_rows:
        ti_id = str(br["trade_item_id"])
        key = (str(br["retailer"]), str(br["sku_id"]))
        dept = sku_dept.get(key)
        if not dept:
            continue
        counts_by_ti.setdefault(ti_id, Counter())[dept] += 1

    return {
        ti_id: min(cnt.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        for ti_id, cnt in counts_by_ti.items()
    }


def sync_comparison_groups(
    repo: Path,
    *,
    rules: ComparisonRules | None = None,
    dry_run: bool = False,
    database: str | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Clasifica Trade Items vigentes en PostgreSQL, actualiza dim_comparison_group y
    bridge_trade_item_comparison_group atómicamente, y exporta Parquet para DuckDB.
    """
    repo = Path(repo).resolve()
    cg_rules = rules if rules is not None else load_comparison_rules()

    has_mkt_col = has_columns("dim_trade_item", ["is_marketplace_only"], database=database, env=env)
    where_clause = "WHERE NOT is_marketplace_only" if has_mkt_col else ""

    ti_rows = query_csv(
        f"""
        SELECT trade_item_id::text AS trade_item_id,
               commercial_description,
               product_type,
               combo,
               al_peso,
               pack_units,
               contenido_total::double precision AS contenido_total,
               contenido_unidad_base
        FROM dim_trade_item
        {where_clause}
        ORDER BY trade_item_id
        """,
        database=database,
        env=env,
    )

    dept_by_ti = load_trade_item_departments(repo, database=database, env=env)

    groups_by_id: dict[str, dict[str, Any]] = {}
    bridges: list[tuple[str, str]] = []
    ti_with_dept = 0
    for r in ti_rows:
        ti_id_str = str(r["trade_item_id"])
        dept = dept_by_ti.get(ti_id_str)
        if dept:
            ti_with_dept += 1
        ti: dict[str, Any] = {
            "trade_item_id": r["trade_item_id"],
            "commercial_description": r["commercial_description"],
            "product_type": r["product_type"],
            "departamento": dept,
            "combo": r["combo"] in ("t", "true", True),
            "al_peso": r["al_peso"] in ("t", "true", True),
            "pack_units": int(r["pack_units"]) if r["pack_units"] is not None else None,
            "contenido_total": float(r["contenido_total"]) if r["contenido_total"] is not None else None,
            "contenido_unidad_base": r["contenido_unidad_base"],
        }
        matched = classify_trade_item(ti, cg_rules)
        if matched is None:
            continue
        cg_id = matched["comparison_group_id"]
        if cg_id not in groups_by_id:
            groups_by_id[cg_id] = matched
        bridges.append((ti["trade_item_id"], cg_id))

    now_iso = datetime.now(LIMA_TZ).isoformat()
    if not dry_run:
        payloads = {
            "groups": [
                [
                    g["comparison_group_id"],
                    g["category_id"],
                    g["comparison_unit"],
                    json.dumps(g["comparability_rule"], ensure_ascii=False),
                    g["group_description"],
                    now_iso,
                    now_iso,
                ]
                for g in groups_by_id.values()
            ],
            "bridges": [
                [ti_id, cg_id, cg_rules.version, now_iso]
                for ti_id, cg_id in bridges
            ],
        }
        sql = """
BEGIN;
SELECT pg_advisory_xact_lock(918273645);
CREATE TEMP TABLE tmp_cg (
    comparison_group_id UUID, category_id VARCHAR(64), comparison_unit VARCHAR(32),
    comparability_rule JSONB, group_description TEXT, created_at TIMESTAMPTZ, updated_at TIMESTAMPTZ
) ON COMMIT DROP;
\\copy tmp_cg FROM '{groups}' WITH (FORMAT csv, NULL '__PG_NULL__')
INSERT INTO dim_comparison_group (
    comparison_group_id, category_id, comparison_unit, comparability_rule, group_description, created_at, updated_at
)
SELECT * FROM tmp_cg
ON CONFLICT (comparison_group_id) DO UPDATE SET
    category_id = EXCLUDED.category_id,
    comparison_unit = EXCLUDED.comparison_unit,
    comparability_rule = EXCLUDED.comparability_rule,
    group_description = EXCLUDED.group_description,
    updated_at = EXCLUDED.updated_at;

DELETE FROM bridge_trade_item_comparison_group;

CREATE TEMP TABLE tmp_bcg (
    trade_item_id UUID, comparison_group_id UUID, rule_version VARCHAR(80), assigned_at TIMESTAMPTZ
) ON COMMIT DROP;
\\copy tmp_bcg FROM '{bridges}' WITH (FORMAT csv, NULL '__PG_NULL__')
INSERT INTO bridge_trade_item_comparison_group (
    trade_item_id, comparison_group_id, rule_version, assigned_at
)
SELECT * FROM tmp_bcg
ON CONFLICT (trade_item_id, comparison_group_id) DO NOTHING;
COMMIT;
"""
        execute_transaction_with_csv(sql, payloads, database=database, env=env)

        # Exportar a data/tablas/identidad/ para DuckDB
        out_dir = repo / "data" / "tablas" / "identidad"
        out_dir.mkdir(parents=True, exist_ok=True)

        g_rows = [
            {
                "comparison_group_id": g["comparison_group_id"],
                "group_code": g["group_code"],
                "category_id": g["category_id"],
                "comparison_unit": g["comparison_unit"],
                "group_description": g["group_description"],
                "rule_version": cg_rules.version,
            }
            for g in sorted(groups_by_id.values(), key=lambda x: x["group_code"])
        ]
        b_rows = [
            {
                "trade_item_id": ti_id,
                "comparison_group_id": cg_id,
                "rule_version": cg_rules.version,
            }
            for ti_id, cg_id in sorted(bridges)
        ]

        t_cg = out_dir / "dim_comparison_group.parquet"
        tmp_cg = t_cg.with_suffix(".parquet.tmp")
        pl.DataFrame(
            g_rows,
            schema={
                "comparison_group_id": pl.String, "group_code": pl.String,
                "category_id": pl.String, "comparison_unit": pl.String,
                "group_description": pl.String, "rule_version": pl.String,
            },
        ).write_parquet(tmp_cg)
        tmp_cg.replace(t_cg)

        t_bcg = out_dir / "bridge_trade_item_comparison_group.parquet"
        tmp_bcg = t_bcg.with_suffix(".parquet.tmp")
        pl.DataFrame(
            b_rows,
            schema={"trade_item_id": pl.String, "comparison_group_id": pl.String, "rule_version": pl.String},
        ).write_parquet(tmp_bcg)
        tmp_bcg.replace(t_bcg)

    return {
        "dry_run": dry_run,
        "rule_version": cg_rules.version,
        "groups_active": len(groups_by_id),
        "trade_items_assigned": len(bridges),
        "trade_items_total": len(ti_rows),
        "trade_items_with_department": ti_with_dept,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Construye grupos de comparación (equivalentes) en Postgres y Parquet.")
    parser.add_argument("--repo", default=".", help="Raíz del repositorio")
    parser.add_argument("--dry-run", action="store_true", help="Mostrar conteos sin escribir")
    args = parser.parse_args(argv)

    res = sync_comparison_groups(Path(args.repo), dry_run=args.dry_run)
    prefix = "[DRY-RUN] " if res["dry_run"] else ""
    print(
        f"{prefix}Grupos de comparación ({res['rule_version']}): grupos={res['groups_active']} "
        f"trade_items_asignados={res['trade_items_assigned']}/{res['trade_items_total']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
