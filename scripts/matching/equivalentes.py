"""Motor declarativo de Grupos de Comparación (`equivalentes` sin marca, § 7.1 y E1.8.5)."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

import polars as pl

from scripts.matching.db import execute_transaction_with_csv, query_csv
from scripts.matching.extractor import norm_text
from scripts.matching.identidad import det_uuid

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
    return ComparisonRules(
        version=f"{semver}+{h[:12]}",
        content_hash=h,
        tipos=list(data.get("tipos") or []),
    )


def classify_trade_item(
    ti: dict[str, Any],
    rules: ComparisonRules,
) -> dict[str, Any] | None:
    """Asigna un Trade Item a un único Comparison Group usando SOLO reglas declarativas.

    Nunca usa similitud textual. Devuelve None si es combo, al_peso, falta contenido,
    dispara exclude_any o no cae en ningún rango de tamaño definido.
    """
    if ti.get("combo") or ti.get("al_peso"):
        return None

    cont_tot = ti.get("contenido_total")
    cont_ub = ti.get("contenido_unidad_base")
    pack_u = ti.get("pack_units")

    val: float | None = None
    unit: str | None = None
    if cont_tot is not None and cont_ub is not None:
        try:
            v = float(cont_tot)
            if v > 0:
                val, unit = v, str(cont_ub)
        except (TypeError, ValueError):
            pass
    elif pack_u is not None:
        try:
            pu = int(pack_u)
            if pu > 0:
                val, unit = float(pu), "u"
        except (TypeError, ValueError):
            pass

    if val is None or unit is None:
        return None

    desc = norm_text(ti.get("commercial_description"))
    ptype = norm_text(ti.get("product_type"))
    text = f"{desc} {ptype}".strip()
    if not text:
        return None

    for tdef in rules.tipos:
        if unit not in tdef.get("allowed_units", []):
            continue
        if not any(re.search(pat, text) for pat in tdef.get("include_any", [])):
            continue
        if any(re.search(pat, text) for pat in tdef.get("exclude_any", [])):
            continue

        # Rasgo clave (primer match en orden de especificidad)
        chosen_trait: tuple[str, str] | None = None
        for tr in tdef.get("traits", []):
            if any(re.search(pat, text) for pat in tr.get("match_any", [])):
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

        # Rango de tamaño
        chosen_bucket: dict[str, Any] | None = None
        for b in tdef.get("size_buckets", []):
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

    ti_rows = query_csv(
        """
        SELECT trade_item_id::text AS trade_item_id,
               commercial_description,
               product_type,
               combo,
               al_peso,
               pack_units,
               contenido_total::double precision AS contenido_total,
               contenido_unidad_base
        FROM dim_trade_item
        ORDER BY trade_item_id
        """,
        database=database,
        env=env,
    )

    groups_by_id: dict[str, dict[str, Any]] = {}
    bridges: list[tuple[str, str]] = []
    for r in ti_rows:
        ti = {
            "trade_item_id": r["trade_item_id"],
            "commercial_description": r["commercial_description"],
            "product_type": r["product_type"],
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
