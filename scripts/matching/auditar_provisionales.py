"""Auditoría reproducible de SKUs en estado PROVISIONAL y muestreo de conflictos solo-residuo."""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import duckdb

from scripts.matching.db import has_columns, query_csv


def _load_precios_activity(repo: Path) -> dict[tuple[str, str], dict[str, Any]]:
    precios_dir = Path(repo) / "data" / "tablas" / "precios"
    pqs = sorted(precios_dir.glob("dt=*.parquet")) if precios_dir.exists() else []
    if not pqs:
        return {}
    pr_sql = ", ".join(f"'{p.as_posix()}'" for p in pqs)
    con = duckdb.connect()
    try:
        rows = con.sql(
            f"""
            WITH mx AS (SELECT MAX(dt) AS max_dt FROM read_parquet([{pr_sql}], union_by_name=true))
            SELECT p.retailer, p.sku_id,
                   arg_max(p.es_marketplace, p.dt) AS es_marketplace,
                   MAX(p.dt) = MAX(mx.max_dt) AS activo_hoy,
                   COUNT(DISTINCT p.dt) AS dias_obs
            FROM read_parquet([{pr_sql}], union_by_name=true) p
            CROSS JOIN mx
            GROUP BY p.retailer, p.sku_id
            """
        ).fetchall()
    finally:
        con.close()
    return {
        (str(r[0]), str(r[1])): {
            "es_marketplace": bool(r[2]) if r[2] is not None else False,
            "activo_hoy": bool(r[3]),
            "dias_obs": int(r[4]),
        }
        for r in rows
    }


def audit_provisional_skus(
    repo: Path,
    *,
    database: str | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Desglosa los SKUs PROVISIONAL por canal, retailer, actividad y motivo."""
    repo = Path(repo).resolve()
    has_channel = has_columns(
        "bridge_sku_trade_item",
        ["channel", "provisional_reason"],
        database=database,
        env=env,
    )
    sel_extra = (
        "b.channel, b.provisional_reason, COALESCE(d.evidence->>'provisional_reason', b.provisional_reason) AS ev_reason,"
        if has_channel
        else "'own' AS channel, NULL AS provisional_reason, d.evidence->>'provisional_reason' AS ev_reason,"
    )

    rows = query_csv(
        f"""
        SELECT b.retailer, b.sku_id, {sel_extra}
               d.outcome,
               d.evidence->>'gtin' AS gtin
        FROM bridge_sku_trade_item b
        LEFT JOIN match_decision d ON d.decision_id = b.decision_id
        WHERE b.valid_to IS NULL
          AND b.match_method = 'PROVISIONAL'
        """,
        database=database,
        env=env,
    )
    activity = _load_precios_activity(repo)

    by_segment: Counter[tuple[str, str, bool]] = Counter()
    by_reason: Counter[tuple[str, str]] = Counter()
    total = len(rows)
    for r in rows:
        key = (str(r["retailer"]), str(r["sku_id"]))
        act = activity.get(key)
        if act is None:
            canal = "marketplace" if r.get("channel") == "marketplace" else "sin_precio_hist"
            activo_hoy = False
        else:
            canal = "marketplace" if act["es_marketplace"] or r.get("channel") == "marketplace" else "propio"
            activo_hoy = act["activo_hoy"]
        reason = r.get("ev_reason") or r.get("provisional_reason") or r.get("outcome") or "sin_clasificar"
        by_segment[(canal, str(r["retailer"]), activo_hoy)] += 1
        by_reason[(canal, str(reason))] += 1

    return {
        "total_provisional": total,
        "by_segment": [
            {"canal": k[0], "retailer": k[1], "activo_hoy": k[2], "count": v}
            for k, v in sorted(by_segment.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "by_reason": [
            {"canal": k[0], "reason": k[1], "count": v}
            for k, v in sorted(by_reason.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
    }


def sample_residuo_conflicts(
    *,
    n: int = 100,
    seed: int = 42,
    repo: Path,
    database: str | None = None,
    env: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Extrae una muestra aleatoria estratificada por retailer de conflictos solo g_residuo='c' en canal propio."""
    rows = query_csv(
        """
        SELECT q.queue_id, q.retailer, q.sku_id, q.candidate_trade_item_id::text AS candidate_trade_item_id,
               q.evidence::text AS evidence_json, ti.commercial_description AS cand_description
        FROM match_review_queue q
        LEFT JOIN dim_trade_item ti ON ti.trade_item_id = q.candidate_trade_item_id
        WHERE q.status = 'pending'
          AND q.reason = 'codigo_con_conflicto'
          AND q.evidence->'guards'->>'g_residuo' = 'c'
          AND COALESCE(q.evidence->'guards'->>'g_marca', '') <> 'c'
          AND COALESCE(q.evidence->'guards'->>'g_contenido', '') <> 'c'
          AND COALESCE(q.evidence->'guards'->>'g_pack', '') <> 'c'
          AND COALESCE(q.evidence->'guards'->>'g_envase', '') <> 'c'
          AND COALESCE(q.evidence->'guards'->>'g_combo', '') <> 'c'
          AND COALESCE(q.evidence->'guards'->>'g_al_peso', '') <> 'c'
        ORDER BY q.queue_id
        """,
        database=database,
        env=env,
    )
    activity = _load_precios_activity(Path(repo).resolve())
    own_rows: list[dict[str, Any]] = []
    for r in rows:
        act = activity.get((str(r["retailer"]), str(r["sku_id"])))
        if act is not None and act["es_marketplace"]:
            continue
        ev = json.loads(r["evidence_json"]) if r.get("evidence_json") else {}
        own_rows.append({
            "queue_id": int(r["queue_id"]),
            "retailer": r["retailer"],
            "sku_id": r["sku_id"],
            "candidate_trade_item_id": r["candidate_trade_item_id"],
            "cand_description": r.get("cand_description"),
            "gtin": ev.get("gtin"),
        })

    if len(own_rows) <= n:
        return own_rows

    rng = random.Random(seed)
    by_ret: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in own_rows:
        by_ret[str(item["retailer"])].append(item)

    sampled: list[dict[str, Any]] = []
    total_own = len(own_rows)
    for ret in sorted(by_ret):
        bucket = list(by_ret[ret])
        rng.shuffle(bucket)
        k = max(1, round(n * len(bucket) / total_own))
        sampled.extend(bucket[:k])
    rng.shuffle(sampled)
    return sampled[:n]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Auditoría de SKUs PROVISIONAL y muestra de conflictos g_residuo.")
    parser.add_argument("--repo", default=".", help="Raíz del repositorio")
    parser.add_argument("--database", default=None, help="Base de datos PostgreSQL")
    parser.add_argument("--sample-residuo", type=int, default=0, help="Imprimir muestra aleatoria de N conflictos solo g_residuo")
    parser.add_argument("--seed", type=int, default=42, help="Semilla aleatoria para muestreo")
    args = parser.parse_args(argv)

    repo = Path(args.repo).resolve()
    if args.sample_residuo > 0:
        sample = sample_residuo_conflicts(n=args.sample_residuo, seed=args.seed, repo=repo, database=args.database)
        print(json.dumps({"n_sampled": len(sample), "sample": sample}, ensure_ascii=False, indent=2))
        return 0

    summary = audit_provisional_skus(repo, database=args.database)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
