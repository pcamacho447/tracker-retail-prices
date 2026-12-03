#!/usr/bin/env python3
"""Build sanitized local replay corpus from Bronze Parquet snapshots."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb

BRONZE_ROOT = Path("data/bronze/dt=2026-12-03")
CORPUS_DIR = Path("data/bench/corpus")
TARGET_SEEDS = 2000

VOLATILE_KEYS = {
    "PriceToken",
    "CacheVersionUsedToCallCheckout",
    "PriceValidUntil",
}


def sanitize_json(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {
            k: sanitize_json(v)
            for k, v in obj.items()
            if k not in VOLATILE_KEYS
        }
    if isinstance(obj, list):
        return [sanitize_json(x) for x in obj]
    return obj


def extract_corpus(
    con: duckdb.DuckDBPyConnection,
    retailers: list[str],
    out_path: Path,
    limit: int = TARGET_SEEDS,
) -> int:
    retailer_list = ", ".join(f"'{r}'" for r in retailers)
    glob_pat = str(BRONZE_ROOT / "retailer=*" / "*.parquet")
    query = f"""
        SELECT DISTINCT ON (product_id) raw_payload
        FROM read_parquet('{glob_pat}', hive_partitioning=true)
        WHERE retailer IN ({retailer_list})
          AND raw_payload IS NOT NULL
          AND length(raw_payload) > 2
        LIMIT {limit}
    """
    rows = con.execute(query).fetchall()
    written = 0
    with out_path.open("w", encoding="utf-8") as fh:
        for (raw_payload,) in rows:
            parsed = json.loads(raw_payload)
            cleaned = sanitize_json(parsed)
            fh.write(json.dumps(cleaned, separators=(",", ":"), ensure_ascii=False))
            fh.write("\n")
            written += 1
    return written


def main() -> None:
    CORPUS_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    specs = [
        (["wong", "metro"], CORPUS_DIR / "vtex-heavy.jsonl"),
        (["plazavea"], CORPUS_DIR / "vtex-light.jsonl"),
        (["tottus"], CORPUS_DIR / "tottus-ssr.jsonl"),
    ]
    for retailers, out_path in specs:
        count = extract_corpus(con, retailers, out_path, TARGET_SEEDS)
        size_mb = out_path.stat().st_size / (1024 * 1024)
        print(f"wrote {count} seeds -> {out_path} ({size_mb:.2f} MiB)")


if __name__ == "__main__":
    main()
