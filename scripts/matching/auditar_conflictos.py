"""Auditoría rápida de casos `codigo_con_conflicto` y divergencias de marca por GTIN."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
from typing import Any

from scripts.matching.db import query_csv
from scripts.matching.extractor import brand_key_norm
from scripts.matching.revisar import _load_product_info_map


def fetch_brand_gtin_conflicts(
    repo: Path,
    *,
    retailer: str | None = None,
    limit: int = 100,
    database: str | None = None,
    env: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Consulta `match_review_queue` por `codigo_con_conflicto` y enriquece con marca/GTIN local."""
    clauses = ["q.status = 'pending'", "q.reason = 'codigo_con_conflicto'"]
    if retailer:
        r_low = retailer.strip().lower()
        if r_low not in {"plazavea", "metro", "wong", "tottus"}:
            raise ValueError(f"Retailer inválido: {retailer}")
        clauses.append(f"q.retailer = '{r_low}'")
    where_sql = " AND ".join(clauses)
    lim = max(1, min(int(limit), 1000))

    sql = f"""
    SELECT
        q.queue_id,
        q.retailer,
        q.sku_id,
        q.priority::double precision AS priority,
        ti.brand AS cand_brand,
        ti.commercial_description AS cand_description,
        ti.gtin AS cand_gtin
    FROM match_review_queue q
    LEFT JOIN dim_trade_item ti ON ti.trade_item_id = q.candidate_trade_item_id
    WHERE {where_sql}
    ORDER BY q.priority DESC, q.queue_id ASC
    LIMIT {lim}
    """
    rows = query_csv(sql, database=database, env=env)
    prod_map = _load_product_info_map(Path(repo))
    enriched: list[dict[str, Any]] = []
    for r in rows:
        info = prod_map.get((str(r["retailer"]), str(r["sku_id"])), {})
        enriched.append(
            {
                "queue_id": r.get("queue_id"),
                "retailer": r.get("retailer"),
                "sku_id": r.get("sku_id"),
                "sku_brand": info.get("brand") or "",
                "sku_name": info.get("raw_name") or "",
                "gtin": info.get("gtin") or r.get("cand_gtin") or "",
                "cand_brand": r.get("cand_brand") or "",
                "cand_description": r.get("cand_description") or "",
                "priority": r.get("priority"),
            }
        )
    return enriched


def summarize_conflicts(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Calcula totales y conteo de divergencias de marca normalizada."""
    by_ret = Counter(str(r.get("retailer") or "") for r in rows)
    divergences = 0
    for r in rows:
        b_sku = brand_key_norm(r.get("sku_brand"))
        b_cand = brand_key_norm(r.get("cand_brand"))
        if b_sku and b_cand and b_sku != b_cand:
            divergences += 1
    return {
        "total": len(rows),
        "brand_divergences": divergences,
        "by_retailer": dict(by_ret),
    }


def format_conflicts_report(rows: list[dict[str, Any]]) -> str:
    """Formatea un resumen legible para terminal de los conflictos GTIN/marca."""
    stats = summarize_conflicts(rows)
    lines = [
        f"Conflictos codigo_con_conflicto (muestra={stats['total']}, divergencia_marca={stats['brand_divergences']})",
        f"Por retailer: {stats['by_retailer']}",
        "-" * 96,
    ]
    for r in rows:
        b_sku = str(r.get("sku_brand") or "").strip()
        b_cand = str(r.get("cand_brand") or "").strip()
        norm_sku = brand_key_norm(b_sku)
        norm_cand = brand_key_norm(b_cand)
        diff_flag = "*" if (norm_sku and norm_cand and norm_sku != norm_cand) else " "
        lines.append(
            f"{diff_flag} [{r.get('queue_id')}] {r.get('retailer')}:{r.get('sku_id')} gtin={r.get('gtin') or '—'} | "
            f"SKU='{b_sku or '—'}' vs TI='{b_cand or '—'}' ({r.get('cand_description') or ''})"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audita casos codigo_con_conflicto con divergencias de marca/GTIN.")
    parser.add_argument("--repo", default=".", help="Raíz del repositorio")
    parser.add_argument("--retailer", default=None, help="Filtrar por retailer")
    parser.add_argument("--limite", type=int, default=100, help="Máximo de registros a listar")
    args = parser.parse_args(argv)

    rows = fetch_brand_gtin_conflicts(Path(args.repo), retailer=args.retailer, limit=args.limite)
    print(format_conflicts_report(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
