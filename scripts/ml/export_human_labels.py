"""Exportador anti-leakage de etiquetas humanas `H` desde PostgreSQL hacia JSONL."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from scripts.matching.db import query_csv
from scripts.ml.features import build_entity_groups, canonical_pair_key, macro_categoria

DEFAULT_REASONS: tuple[str, ...] = ("abstencion_n3", "colision_gtin_distinto")


def _load_sku_metadata_map(repo: Path) -> dict[tuple[str, str], dict[str, Any]]:
    """Carga mapa (store_id, sku) -> {departamento, retailers} desde Parquets Silver vía DuckDB."""
    repo = Path(repo).resolve()
    prod_files = sorted((repo / "data" / "silver" / "productos").rglob("*.parquet")) if (repo / "data" / "silver" / "productos").exists() else []
    prec_files = sorted((repo / "data" / "silver" / "precios").rglob("*.parquet")) if (repo / "data" / "silver" / "precios").exists() else []
    if not prod_files and not prec_files:
        return {}

    try:
        import duckdb
    except ImportError:
        return {}

    meta: dict[tuple[str, str], dict[str, Any]] = {}
    con = duckdb.connect(database=":memory:")
    try:
        for files in (prod_files, prec_files):
            if not files:
                continue
            latest = str(files[-1])
            try:
                cols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{latest}')").fetchall()}
            except Exception:
                continue
            store_col = "store_id" if "store_id" in cols else ("retailer" if "retailer" in cols else None)
            sku_col = "sku" if "sku" in cols else ("sku_id" if "sku_id" in cols else None)
            depto_col = "departamento" if "departamento" in cols else None
            if not store_col or not sku_col or not depto_col:
                continue
            rows = con.execute(
                f"SELECT DISTINCT LOWER(CAST({store_col} AS VARCHAR)), CAST({sku_col} AS VARCHAR), CAST({depto_col} AS VARCHAR) "
                f"FROM read_parquet('{latest}') WHERE {depto_col} IS NOT NULL"
            ).fetchall()
            for st, sk, dep in rows:
                key = (str(st or "").strip().lower(), str(sk or "").strip())
                if not key[0] or not key[1]:
                    continue
                entry = meta.setdefault(key, {"departamento": None, "retailers": set()})
                if entry["departamento"] is None and dep:
                    entry["departamento"] = str(dep).strip()
                entry["retailers"].add(key[0])
    finally:
        con.close()

    return {
        k: {"departamento": v["departamento"], "retailers": sorted(v["retailers"])}
        for k, v in meta.items()
    }


def _load_forbidden_test_entities(fixtures_dir: Path) -> set[str]:
    test_path = Path(fixtures_dir) / "pares_test.jsonl"
    if not test_path.exists():
        return set()
    forbidden: set[str] = set()
    for line in test_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        for side_key in ("a", "b"):
            side = row.get(side_key) or {}
            ret = str(side.get("retailer") or "").strip().lower()
            sid = str(side.get("sku_id") or "").strip()
            if ret and sid:
                forbidden.add(f"sku:{ret}:{sid}")
            gtin = str(side.get("gtin") or "").strip()
            if gtin:
                forbidden.add(f"gtin:{gtin}")
    return forbidden


def export_human_labels(
    repo: Path,
    out_path: Path,
    *,
    fixtures_dir: Path | None = None,
    reasons: tuple[str, ...] = DEFAULT_REASONS,
    min_reviewed_at: str | None = None,
    database: str | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Exporta etiquetas H limpias (MATCH/NON_MATCH), deduplicadas y sin leakage con test."""
    repo = Path(repo).resolve()
    fix_dir = Path(fixtures_dir) if fixtures_dir is not None else (repo / "tests" / "fixtures" / "matching")
    forbidden_entities = _load_forbidden_test_entities(fix_dir)
    sku_meta = _load_sku_metadata_map(repo)

    valid_reasons = {r.strip() for r in reasons if r.strip()}
    reason_list = ", ".join(f"'{r}'" for r in sorted(valid_reasons))
    time_clause = f"AND l.reviewed_at >= '{min_reviewed_at}'::timestamptz" if min_reviewed_at else ""

    rows = query_csv(
        f"""
        SELECT
            l.review_id,
            l.candidate_a::text AS cand_a_json,
            l.candidate_b::text AS cand_b_json,
            l.suggested_match,
            l.final_decision,
            l.model_version,
            l.reviewed_at::text AS reviewed_at,
            d.evidence->>'queue_id' AS queue_id,
            q.evidence::text AS queue_ev_json
        FROM match_review_log l
        LEFT JOIN match_decision d
            ON d.level = 'H'
           AND d.retailer = l.candidate_a->>'retailer'
           AND d.sku_id = l.candidate_a->>'sku_id'
           AND d.decided_at = l.reviewed_at
        LEFT JOIN match_review_queue q
            ON q.queue_id = NULLIF(d.evidence->>'queue_id', '')::bigint
        WHERE l.suggested_match IN ({reason_list})
          {time_clause}
        ORDER BY l.reviewed_at DESC, l.review_id DESC
        """,
        database=database,
        env=env,
    )

    seen_pairs: set[tuple[tuple[str, str], tuple[str, str]]] = set()
    clean_records: list[dict[str, Any]] = []
    uncertain_count = 0
    leakage_blocked = 0
    reason_counts: Counter[str] = Counter()
    class_counts: Counter[str] = Counter()

    for r in rows:
        dec = str(r.get("final_decision") or "")
        if dec == "UNCERTAIN":
            uncertain_count += 1
            continue
        if dec not in ("MATCH", "NON_MATCH"):
            continue
        cand_a = json.loads(r["cand_a_json"]) if r.get("cand_a_json") else {}
        cand_b = json.loads(r["cand_b_json"]) if r.get("cand_b_json") else {}
        q_ev = json.loads(r["queue_ev_json"]) if r.get("queue_ev_json") else {}

        pair_key = canonical_pair_key(cand_a, cand_b)
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)

        ent_toks = set()
        for s in (cand_a, cand_b):
            ret = str(s.get("retailer") or "").strip().lower()
            sid = str(s.get("sku_id") or "").strip()
            if ret and sid:
                ent_toks.add(f"sku:{ret}:{sid}")
            g = str(s.get("gtin") or "").strip()
            if g:
                ent_toks.add(f"gtin:{g}")
        if ent_toks & forbidden_entities:
            leakage_blocked += 1
            continue

        ret_a = str(cand_a.get("retailer") or "").strip().lower()
        sku_a = str(cand_a.get("sku_id") or "").strip()
        ret_b = str(cand_b.get("retailer") or "").strip().lower()
        sku_b = str(cand_b.get("sku_id") or "").strip()
        meta_a = sku_meta.get((ret_a, sku_a), {})
        meta_b = sku_meta.get((ret_b, sku_b), {})
        departamento = (
            cand_a.get("departamento")
            or meta_a.get("departamento")
            or cand_b.get("departamento")
            or meta_b.get("departamento")
            or q_ev.get("departamento")
        )
        categoria = macro_categoria(departamento)
        other_retailers = q_ev.get("other_retailers")
        if not other_retailers:
            other_retailers = meta_b.get("retailers") or ([ret_b] if ret_b else [])

        rec = {
            "item_id": f"H_{r['review_id']}",
            "review_id": int(r["review_id"]),
            "queue_id": int(r["queue_id"]) if r.get("queue_id") else None,
            "reviewed_at": r["reviewed_at"],
            "suggested_match": r["suggested_match"],
            "etiqueta": dec,
            "source": "human_H",
            "a": cand_a,
            "b": cand_b,
            "trade_item_id": cand_b.get("trade_item_id"),
            "departamento": departamento,
            "categoria": categoria,
            "other_retailers": list(other_retailers),
            "sampling_stratum": q_ev.get("sampling_stratum"),
            "sampling_prob": q_ev.get("sampling_prob"),
            "score_at_enqueue": q_ev.get("ml_score") if q_ev.get("ml_score") is not None else q_ev.get("fs_score"),
            "model_version_at_enqueue": r.get("model_version") or q_ev.get("model_version"),
        }
        clean_records.append(rec)
        reason_counts[str(r["suggested_match"])] += 1
        class_counts[dec] += 1

    groups = build_entity_groups(clean_records)
    for rec, grp in zip(clean_records, groups, strict=True):
        rec["group_id"] = grp

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    jsonl_text = "\n".join(json.dumps(rec, ensure_ascii=False) for rec in clean_records) + ("\n" if clean_records else "")
    out_path.write_text(jsonl_text, encoding="utf-8")
    sha256 = hashlib.sha256(jsonl_text.encode("utf-8")).hexdigest()

    manifest = {
        "n_exported": len(clean_records),
        "n_uncertain_excluded": uncertain_count,
        "n_leakage_blocked": leakage_blocked,
        "by_class": dict(class_counts),
        "by_reason": dict(reason_counts),
        "sha256": sha256,
        "out_path": out_path.as_posix(),
    }
    out_path.with_suffix(".manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Exportar etiquetas humanas H desde PostgreSQL.")
    parser.add_argument("--repo", default=".", help="Raíz del repositorio")
    parser.add_argument("--out", default="data/ml/human_labels/latest.jsonl", help="Ruta JSONL de salida")
    parser.add_argument("--database", default=None, help="Base de datos PostgreSQL")
    parser.add_argument("--reasons", default=",".join(DEFAULT_REASONS), help="Motivos permitidos separados por coma")
    parser.add_argument("--min-reviewed-at", default=None, help="Fecha mínima ISO (opcional)")
    args = parser.parse_args(argv)

    reasons = tuple(r.strip() for r in str(args.reasons).split(",") if r.strip())
    res = export_human_labels(
        Path(args.repo),
        Path(args.out),
        reasons=reasons,
        min_reviewed_at=args.min_reviewed_at,
        database=args.database,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
