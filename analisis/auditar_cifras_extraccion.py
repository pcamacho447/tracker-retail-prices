from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any

import duckdb

CIFRA_RE = re.compile(r"<!--\s*cifra:([A-Za-z0-9_.-]+)=([^>]+?)\s*-->")
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")


def _resolve_key(data: dict[str, Any], dotted_key: str) -> tuple[bool, Any]:
    cur: Any = data
    for part in dotted_key.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, cur


def _values_match(expected: Any, observed_raw: str) -> bool:
    obs = observed_raw.strip()
    if isinstance(expected, bool):
        return obs.lower() == str(expected).lower()
    if isinstance(expected, (int, float)):
        try:
            obs_num = float(obs.replace(",", ""))
            return abs(float(expected) - obs_num) < 1e-6
        except ValueError:
            return False
    return str(expected).strip() == obs


def validate_report_cifras(report_text: str, json_data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for key, raw_val in CIFRA_RE.findall(report_text):
        found, expected = _resolve_key(json_data, key)
        if not found:
            errors.append(f"Missing JSON key for cifra tag: {key}")
            continue
        if not _values_match(expected, raw_val):
            errors.append(
                f"Cifra mismatch for {key}: report={raw_val!r}, json={expected!r}"
            )
    return errors


def validate_report_links(report_text: str, base_dir: Path) -> list[str]:
    errors: list[str] = []
    for target in LINK_RE.findall(report_text):
        clean = target.strip().split("#", 1)[0].split("?", 1)[0]
        if not clean or clean.startswith(("http://", "https://", "mailto:")):
            continue
        if not clean.endswith((".png", ".csv", ".md", ".json")):
            continue
        resolved = (base_dir / clean).resolve()
        if not resolved.exists():
            errors.append(f"Missing referenced asset/link: {clean} ({resolved})")
    return errors


def validate_csv_against_db(
    csv_path: Path, db_path: Path, target_dt: str
) -> list[str]:
    errors: list[str] = []
    pairs: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    duplicates: list[tuple[str, str]] = []

    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            pair = (row["retailer"], row["sku_id"])
            if pair in seen:
                duplicates.append(pair)
            seen.add(pair)
            pairs.append(pair)

    if duplicates:
        errors.append(
            f"Duplicate (retailer, sku_id) in CSV: {duplicates[:5]} (total={len(duplicates)})"
        )

    if not pairs:
        errors.append(f"CSV has 0 data rows: {csv_path}")
        return errors

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            """
            SELECT DISTINCT retailer, sku_id
            FROM precios
            WHERE dt = CAST(? AS DATE)
            """,
            [target_dt],
        ).fetchall()
    finally:
        con.close()

    today_set = {(str(r), str(s)) for r, s in rows}
    missing = [p for p in pairs if p not in today_set]
    if missing:
        errors.append(
            f"CSV rows missing in precios on {target_dt}: {missing[:5]} (total={len(missing)})"
        )
    return errors


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Valida cifras, enlaces y consistencia de lista de revision."
    )
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument(
        "--json",
        type=Path,
        default=Path("docs/analisis/assets/auditoria_extraccion_2026-12-01.json"),
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=Path("docs/analisis/assets/lista-revision-links-2026-12-01.csv"),
    )
    parser.add_argument("--db", type=Path, default=Path("data/historial.duckdb"))
    parser.add_argument("--target-dt", default="2026-12-01")
    parser.add_argument("--base-dir", type=Path, default=None)
    parser.add_argument("--require-cifras", action="store_true")
    parser.add_argument("--verify-closure", action="store_true")
    parser.add_argument("--baseline-json", type=Path, default=None)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    errors: list[str] = []

    if not args.json.exists():
        print(f"ERROR: JSON not found: {args.json}", file=sys.stderr)
        return 1
    json_data = json.loads(args.json.read_text(encoding="utf-8"))

    if args.report is not None:
        if not args.report.exists():
            print(f"ERROR: Report not found: {args.report}", file=sys.stderr)
            return 1
        report_text = args.report.read_text(encoding="utf-8")
        if args.require_cifras and not CIFRA_RE.findall(report_text):
            errors.append("Report has 0 <!-- cifra:... --> markers (--require-cifras)")
        base_dir = args.base_dir if args.base_dir is not None else args.report.parent
        errors.extend(validate_report_cifras(report_text, json_data))
        errors.extend(validate_report_links(report_text, base_dir))

    if not args.csv.exists():
        errors.append(f"CSV not found: {args.csv}")
    else:
        errors.extend(validate_csv_against_db(args.csv, args.db, args.target_dt))

    if args.verify_closure:
        if args.baseline_json is None or not args.baseline_json.exists():
            errors.append("--verify-closure requires existing --baseline-json")
        else:
            expected_sha = hashlib.sha256(args.baseline_json.read_bytes()).hexdigest()
            if json_data.get("baseline_sha256") != expected_sha:
                errors.append(
                    f"baseline_sha256 mismatch: json={json_data.get('baseline_sha256')} vs file={expected_sha}"
                )

    if errors:
        for err in errors:
            print(f"VALIDATION_ERROR: {err}", file=sys.stderr)
        return 1

    print(
        f"OK: auditoria validada (target_dt={args.target_dt}, csv={args.csv}, json={args.json})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
