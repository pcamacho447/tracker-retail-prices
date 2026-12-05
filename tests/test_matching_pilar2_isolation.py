from __future__ import annotations

from datetime import date
from pathlib import Path
import sys

import pyarrow as pa
import pyarrow.parquet as pq

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching import load_rules
from scripts.matching.fichas import build_fichas
from scripts.matching.identidad import (
    classify_provisional_reason,
    load_catalog_with_fichas,
    plan_identity_updates,
)
from scripts.tables import PRODUCTOS_SCHEMA, productos_path


def _sku(
    retailer: str,
    sku_id: str,
    raw_name: str,
    brand: str,
    *,
    gtin: str | None = None,
    gtin_interno: bool = False,
    mkt: bool = False,
) -> dict:
    return {
        "retailer": retailer,
        "sku_id": sku_id,
        "raw_name": raw_name,
        "brand": brand,
        "category_path": "/Abarrotes",
        "gtin": gtin,
        "gtin_interno": gtin_interno,
        "measurement_unit": "un",
        "mkt": mkt,
    }


def test_marketplace_with_global_gtin_never_contaminates_n1_or_gtin_table() -> None:
    rules = load_rules()
    skus = [
        _sku("plazavea", "pv_mkt", "Leche Gloria Lata 390g", "GLORIA", gtin="07750000000011", mkt=True),
        _sku("wong", "w_own", "Leche Gloria Lata 390g", "GLORIA", gtin="07750000000011", mkt=False),
    ]
    plan = plan_identity_updates(skus, active_bridges={}, existing_trade_items={}, existing_gtins={}, rules=rules)
    br_by_sku = {(b["retailer"], b["sku_id"]): b for b in plan.new_bridges}

    assert br_by_sku[("plazavea", "pv_mkt")]["match_method"] == "PROVISIONAL"
    assert br_by_sku[("plazavea", "pv_mkt")]["channel"] == "marketplace"
    assert br_by_sku[("plazavea", "pv_mkt")]["provisional_reason"] == "marketplace_isolated"
    assert br_by_sku[("wong", "w_own")]["match_method"] == "N1"
    assert br_by_sku[("wong", "w_own")]["channel"] == "own"
    assert br_by_sku[("plazavea", "pv_mkt")]["trade_item_id"] != br_by_sku[("wong", "w_own")]["trade_item_id"]
    assert len(plan.new_gtins) == 1
    assert plan.new_gtins[0]["trade_item_id"] == br_by_sku[("wong", "w_own")]["trade_item_id"]
    assert plan.queued_review == 0


def test_classify_provisional_reason_deterministic() -> None:
    assert classify_provisional_reason({"mkt": True}, {}) == "marketplace_isolated"
    assert classify_provisional_reason({"mkt": False}, {}, conflict_reason="codigo_con_conflicto") == "n1_conflict"
    assert classify_provisional_reason({"mkt": False}, {"es_marca_propia": True}) == "private_label_exclusive"
    assert classify_provisional_reason({"mkt": False}, {"combo": True}) == "combo_or_al_peso"
    assert classify_provisional_reason({"mkt": False}, {"marca_estado": "desconocido"}) == "missing_brand"
    assert classify_provisional_reason({"mkt": False}, {"marca_estado": "ok", "contenido_estado": "desconocido"}) == "missing_content"


def test_n2_promotes_seed_sku_from_provisional_to_n2() -> None:
    rules = load_rules()
    skus = [
        _sku("tottus", "t1", "Arroz Costeño Extra Bolsa 1kg", "COSTEÑO"),
        _sku("plazavea", "p1", "Arroz Costeño Extra Bolsa 1kg", "COSTEÑO"),
    ]
    plan = plan_identity_updates(skus, active_bridges={}, existing_trade_items={}, existing_gtins={}, rules=rules)
    br_by_sku = {(b["retailer"], b["sku_id"]): b for b in plan.new_bridges}

    assert br_by_sku[("tottus", "t1")]["match_method"] == "N2"
    assert br_by_sku[("plazavea", "p1")]["match_method"] == "N2"
    assert br_by_sku[("tottus", "t1")]["trade_item_id"] == br_by_sku[("plazavea", "p1")]["trade_item_id"]


def test_rule_version_bump_same_assignment_avoids_scd2_close() -> None:
    rules = load_rules()
    sku = _sku("metro", "m1", "Arroz Costeño Extra Bolsa 1kg", "COSTEÑO", gtin="07750000000110")
    p1 = plan_identity_updates([sku], active_bridges={}, existing_trade_items={}, existing_gtins={}, rules=rules)
    ti_id = p1.new_bridges[0]["trade_item_id"]
    crit_sig = p1.new_decisions[0]["evidence"]["critical_sig"]

    active_bridges = {
        ("metro", "m1"): {
            **p1.new_bridges[0],
            "bridge_id": 101,
            "rule_version": "v1.0.0+oldhash",
            "critical_sig": crit_sig,
        }
    }
    tis = {ti_id: dict(p1.new_trade_items[0])}
    gtins = {("07750000000110", False, "global"): ti_id}

    p2 = plan_identity_updates([sku], active_bridges=active_bridges, existing_trade_items=tis, existing_gtins=gtins, rules=rules)
    assert p2.close_bridge_ids == []
    assert p2.new_bridges == []
    assert len(p2.refresh_bridges) == 1
    assert p2.decisions_fingerprint_refresh == 1


def test_late_global_gtin_attaches_to_existing_n2_without_duplicate() -> None:
    rules = load_rules()
    tottus_sku = _sku("tottus", "t1", "Arroz Costeño Extra Bolsa 1kg", "COSTEÑO")
    p1 = plan_identity_updates([tottus_sku], active_bridges={}, existing_trade_items={}, existing_gtins={}, rules=rules)
    n2_ti_id = p1.new_bridges[0]["trade_item_id"]

    active_bridges = {
        ("tottus", "t1"): {
            **p1.new_bridges[0],
            "bridge_id": 201,
            "critical_sig": p1.new_decisions[0]["evidence"]["critical_sig"],
        }
    }
    tis = {n2_ti_id: dict(p1.new_trade_items[0])}

    metro_sku = _sku("metro", "m1", "Arroz Costeño Extra Bolsa 1kg", "COSTEÑO", gtin="07750000000110")
    p2 = plan_identity_updates([metro_sku], active_bridges=active_bridges, existing_trade_items=tis, existing_gtins={}, rules=rules)
    assert p2.decisions_n1 == 1
    assert p2.queued_review == 0
    assert p2.new_bridges[0]["trade_item_id"] == n2_ti_id


def test_load_catalog_with_fichas_reads_departamento_and_es_marketplace_from_productos(tmp_path: Path) -> None:
    repo = tmp_path
    dt = date(2026, 12, 1)
    prod_file = productos_path(repo, "2026-11_2026-12")
    prod_file.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "retailer": "plazavea",
                    "sku_id": "pv1",
                    "product_id": "p1",
                    "ean": "7750000000011",
                    "raw_name": "Arroz 1kg",
                    "brand": "Costeño",
                    "category_path": "/Abarrotes/Arroz/",
                    "measurement_unit": "un",
                    "unit_multiplier": 1.0,
                    "product_url": "https://pv/1",
                    "first_seen": dt,
                    "last_seen": dt,
                    "gtin": "07750000000011",
                    "gtin_interno": False,
                    "last_seller_id": "3p_1",
                    "es_marketplace": True,
                    "departamento": "Abarrotes",
                }
            ],
            schema=PRODUCTOS_SCHEMA,
        ),
        prod_file,
    )
    build_fichas(repo)
    recs = load_catalog_with_fichas(repo)
    assert len(recs) == 1
    assert recs[0]["mkt"] is True
    assert recs[0]["departamento"] == "Abarrotes"
