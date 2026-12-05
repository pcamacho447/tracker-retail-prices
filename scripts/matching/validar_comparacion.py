"""Validador estático de `config/matching/comparacion.json`."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


def validate_comparacion_config(
    comparacion_path: Path,
    *,
    canasta_inei_path: Path | None = None,
) -> dict[str, Any]:
    """Valida esquema, regex, unicidad de type_id, buckets y cobertura 25/25 de Canasta INEI."""
    data = json.loads(Path(comparacion_path).read_text(encoding="utf-8"))
    tipos = data.get("tipos") or []
    errors: list[str] = []
    warnings: list[str] = []
    seen_ids: set[str] = set()

    for idx, t in enumerate(tipos):
        tid = str(t.get("type_id") or "")
        if not tid:
            errors.append(f"Tipo #{idx} sin type_id")
            continue
        if tid in seen_ids:
            errors.append(f"type_id duplicado: {tid}")
        seen_ids.add(tid)

        if not t.get("category_id"):
            errors.append(f"{tid}: falta category_id")
        if not t.get("comparison_unit"):
            errors.append(f"{tid}: falta comparison_unit")
        if not t.get("allowed_units"):
            errors.append(f"{tid}: falta allowed_units")

        for field_name in ("include_any", "exclude_any"):
            for pat in t.get(field_name) or []:
                try:
                    re.compile(pat)
                except re.error as exc:
                    errors.append(f"{tid}.{field_name} regex inválida {pat!r}: {exc}")

        for tr in t.get("traits") or []:
            for pat in tr.get("match_any") or []:
                try:
                    re.compile(pat)
                except re.error as exc:
                    errors.append(f"{tid}.traits.{tr.get('trait_id')} regex inválida {pat!r}: {exc}")

        for field_name in ("allowed_departments", "excluded_departments"):
            val = t.get(field_name)
            if val is not None:
                if not isinstance(val, list) or any(not isinstance(d, str) or not d.strip() for d in val):
                    errors.append(f"{tid}.{field_name} debe ser lista de strings no vacíos")

        allowed_d = {d.strip().lower() for d in (t.get("allowed_departments") or []) if isinstance(d, str) and d.strip()}
        excluded_d = {d.strip().lower() for d in (t.get("excluded_departments") or []) if isinstance(d, str) and d.strip()}
        overlap_d = allowed_d & excluded_d
        if overlap_d:
            errors.append(f"{tid}: solapamiento entre allowed_departments y excluded_departments: {sorted(overlap_d)}")

        buckets = t.get("size_buckets") or []
        if not buckets:
            errors.append(f"{tid}: sin size_buckets")
        for b in buckets:
            lo = float(b.get("min_val", 0))
            hi = float(b.get("max_val", -1))
            if lo <= 0 or hi < lo:
                errors.append(f"{tid}.bucket.{b.get('bucket_id')}: rango inválido [{lo}, {hi}]")

    if canasta_inei_path is not None and Path(canasta_inei_path).exists():
        inei = json.loads(Path(canasta_inei_path).read_text(encoding="utf-8"))
        by_tid = {str(t["type_id"]): t for t in tipos if t.get("type_id")}
        for item in inei.get("items") or []:
            it_id = str(item["type_id"])
            if it_id not in by_tid:
                errors.append(f"Canasta INEI '{it_id}' ausente en comparacion.json")
            elif str(by_tid[it_id].get("comparison_unit")) != str(item.get("unidad_base")):
                errors.append(
                    f"Canasta INEI '{it_id}' unidad_base={item.get('unidad_base')} != comparison_unit={by_tid[it_id].get('comparison_unit')}"
                )

    return {
        "valid": len(errors) == 0,
        "n_types": len(tipos),
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Valida config/matching/comparacion.json.")
    parser.add_argument("--config", default="config/matching/comparacion.json")
    parser.add_argument("--inei", default="config/analisis/canasta_inei.json")
    args = parser.parse_args(argv)

    res = validate_comparacion_config(Path(args.config), canasta_inei_path=Path(args.inei))
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["valid"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
