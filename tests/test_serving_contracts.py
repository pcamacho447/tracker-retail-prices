from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _collect_refs(node: object, refs: set[str]) -> None:
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "$ref" and isinstance(v, str):
                refs.add(v)
            else:
                _collect_refs(v, refs)
    elif isinstance(node, list):
        for item in node:
            _collect_refs(item, refs)


def _resolve_pointer(doc: dict, pointer: str) -> bool:
    if not pointer.startswith("#/"):
        return False
    curr: object = doc
    for part in pointer[2:].split("/"):
        if isinstance(curr, dict) and part in curr:
            curr = curr[part]
        else:
            return False
    return True


def test_openapi_contracts_valid_3_1_and_refs_resolve() -> None:
    for rel in (
        "contracts/openapi/catalog-deals.v1.json",
        "contracts/openapi/basket-optimizer.v1.json",
    ):
        doc = json.loads((ROOT / rel).read_text(encoding="utf-8"))
        assert doc["openapi"] == "3.1.0"
        assert doc["paths"]
        refs: set[str] = set()
        _collect_refs(doc, refs)
        for ref in refs:
            assert _resolve_pointer(doc, ref), f"Unresolved $ref {ref} in {rel}"

    cat = json.loads((ROOT / "contracts/openapi/catalog-deals.v1.json").read_text(encoding="utf-8"))
    assert "slug" in cat["components"]["schemas"]["TradeItemSummary"]["required"]
    assert "slug" in cat["components"]["schemas"]["ProductDetailResponse"]["required"]

    bask = json.loads((ROOT / "contracts/openapi/basket-optimizer.v1.json").read_text(encoding="utf-8"))
    line_props = bask["components"]["schemas"]["LineBreakdown"]["properties"]
    assert "STOCK_UNCONFIRMED_ONLINE" in line_props["warnings"]["items"]["enum"]
    assert "next_tier_hint" in line_props


def test_sinonimos_pe_disjoint_servilleta_and_papel_toalla() -> None:
    data = json.loads((ROOT / "config/search/sinonimos_pe.json").read_text(encoding="utf-8"))
    ids = [entry["id"] for entry in data["synonyms"]]
    assert len(ids) == len(set(ids))
    by_id = {entry["id"]: set(entry["synonyms"]) for entry in data["synonyms"]}
    assert "papel toalla" in by_id["papel-toalla"]
    assert "servilleta" not in by_id["papel-toalla"]
    assert "servilleta" in by_id["servilleta"]
    assert "papel toalla" not in by_id["servilleta"]


def test_departamentos_pe_covers_observed_raw_departments() -> None:
    data = json.loads((ROOT / "config/search/departamentos_pe.json").read_text(encoding="utf-8"))
    raws = {
        rv
        for entry in data["departments"]
        for rv in entry["raw_values"]
    }
    for expected in ("abarrotes", "alimentos y bebidas", "lacteos", "limpieza", "mascotas"):
        assert expected in raws
