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
        "contracts/openapi/user-account.v1.json",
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


def test_catalog_phase_one_contract() -> None:
    doc = json.loads((ROOT / "contracts/openapi/catalog-deals.v1.json").read_text(encoding="utf-8"))
    paths = doc["paths"]
    responses = {
        "/api/v1/deals/highlights": "DealHighlightsResponse",
        "/api/v1/deals/traps": "TrapsResponse",
        "/api/v1/ranking/chains": "ChainRankingResponse",
        "/api/v1/compare/{left}/{right}": "CatalogDuelResponse",
    }
    for path, schema_name in responses.items():
        response_schema = paths[path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
        assert response_schema["$ref"] == f"#/components/schemas/{schema_name}"

    query_filters = {
        "/api/v1/deals": {"deal_tier", "card_program"},
        "/api/v1/search": {"card_program", "is_fake_discount"},
        "/api/v1/products/{trade_item_id}/equivalents": {"exclude_self"},
    }
    for path, names in query_filters.items():
        assert names <= {param["name"] for param in paths[path]["get"]["parameters"] if param["in"] == "query"}

    schemas = doc["components"]["schemas"]
    assert {"is_new_30d_low", "deal_tier"} <= set(schemas["AuditedDealItem"]["required"])
    assert "slug" in schemas["EquivalentItem"]["properties"]


def test_basket_phase_one_contract() -> None:
    doc = json.loads((ROOT / "contracts/openapi/basket-optimizer.v1.json").read_text(encoding="utf-8"))
    schemas = doc["components"]["schemas"]
    optimize = schemas["BasketOptimizeRequest"]
    delivery_field = "delivery_cost_per_extra_store_cents"
    assert delivery_field not in optimize["required"]
    delivery = optimize["properties"][delivery_field]
    assert (delivery["minimum"], delivery["maximum"], delivery["default"]) == (0, 100000, 0)

    result = schemas["BasketOptimizeResponse"]
    assert {"savings_vs_best_single_cents", "net_savings_vs_best_single_cents", "split_recommended"} <= set(
        result["required"]
    )
    assert {"total_cents", "delivery_cost_cents", "net_total_cents"} <= set(
        result["properties"]["best_split"]["required"]
    )

    compare = doc["paths"]["/api/v1/basket/compare"]["post"]
    request_schema = compare["requestBody"]["content"]["application/json"]["schema"]
    response_schema = compare["responses"]["200"]["content"]["application/json"]["schema"]
    assert request_schema["$ref"] == "#/components/schemas/BasketCompareRequest"
    assert response_schema["$ref"] == "#/components/schemas/BasketCompareResponse"
    assert {"left", "right", "items"} <= set(schemas["BasketCompareRequest"]["required"])
    assert {"common_items", "left_only_items", "right_only_items", "neither_items"} <= set(
        schemas["BasketCompareResponse"]["required"]
    )


def test_account_contract_private_routes_require_session() -> None:
    contract = json.loads((ROOT / "contracts/openapi/user-account.v1.json").read_text(encoding="utf-8"))
    expected_auth = [{"BearerAuth": []}, {"CookieAuth": []}]
    paths = contract["paths"]
    assert "/metrics" not in paths
    assert "security" not in paths["/api/v1/account/health"]["get"]
    assert paths["/api/v1/auth/me"]["get"]["security"] == expected_auth
    for endpoint, status in (("register", "409"), ("login", "401")):
        operation = paths[f"/api/v1/auth/{endpoint}"]["post"]
        assert {"403", "429", status} <= set(operation["responses"])
        assert any(parameter["name"] == "X-Requested-With" and parameter["in"] == "header"
                   for parameter in operation["parameters"])
    for path, operations in paths.items():
        if path.startswith("/api/v1/account/") and path != "/api/v1/account/health":
            for operation in operations.values():
                assert operation["security"] == expected_auth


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
