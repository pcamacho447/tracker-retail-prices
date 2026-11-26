import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching import load_rules
from scripts.matching.fs_model import load_fs_model
from scripts.matching.probabilistico import generate_probabilistic_candidates


def test_probabilistic_respects_a3_marketplace_and_human_rejections():
    rules = load_rules()
    model = load_fs_model()
    ti_gloria = "11111111-1111-1111-1111-111111111111"
    ti_own_t1 = "22222222-2222-2222-2222-222222222222"
    ti_own_t2 = "33333333-3333-3333-3333-333333333333"
    ti_own_mkt = "44444444-4444-4444-4444-444444444444"

    existing_tis = {
        ti_gloria: {
            "trade_item_id": ti_gloria, "brand": "gloria", "marca_madre": "gloria",
            "commercial_description": "Leche Evaporada Gloria Azul Lata 390g",
            "pack_units": 1, "presentation": "lata", "estado": "confirmado",
            "combo": False, "al_peso": False, "contenido_total": 390.0,
            "contenido_unidad_base": "g", "core_key": "azul evaporada leche",
        },
        ti_own_t1: {"trade_item_id": ti_own_t1, "brand": "gloria", "commercial_description": "Leche Evaporada Entera 390g", "pack_units": 1, "combo": False, "al_peso": False, "contenido_total": 390.0, "contenido_unidad_base": "g", "core_key": "entera evaporada leche"},
        ti_own_t2: {"trade_item_id": ti_own_t2, "brand": "gloria", "commercial_description": "Leche Evaporada 170g", "pack_units": 1, "combo": False, "al_peso": False, "contenido_total": 170.0, "contenido_unidad_base": "g", "core_key": "evaporada leche"},
        ti_own_mkt: {"trade_item_id": ti_own_mkt, "brand": "gloria", "commercial_description": "Leche Evaporada 390g", "pack_units": 1, "combo": False, "al_peso": False, "contenido_total": 390.0, "contenido_unidad_base": "g", "core_key": "evaporada leche"},
    }
    active_bridges = {
        ("metro", "m1"): {"trade_item_id": ti_gloria, "match_method": "N1"},
        ("tottus", "t_ok"): {"trade_item_id": ti_own_t1, "match_method": "PROVISIONAL"},
        ("tottus", "t_conflict"): {"trade_item_id": ti_own_t2, "match_method": "PROVISIONAL"},
        ("plazavea", "p_mkt"): {"trade_item_id": ti_own_mkt, "match_method": "PROVISIONAL"},
    }
    skus = [
        {"retailer": "tottus", "sku_id": "t_ok", "raw_name": "Leche Evaporada Azul Lata 390g", "brand": "GLORIA", "category_path": "/Lacteos", "gtin": None, "gtin_interno": False, "measurement_unit": "un", "mkt": False},
        # Conflicto de contenido (170g vs 390g) -> debe ser vetado por A3
        {"retailer": "tottus", "sku_id": "t_conflict", "raw_name": "Leche Evaporada Azul Lata 170g", "brand": "GLORIA", "category_path": "/Lacteos", "gtin": None, "gtin_interno": False, "measurement_unit": "un", "mkt": False},
        # Marketplace -> debe excluirse (§ 7.9)
        {"retailer": "plazavea", "sku_id": "p_mkt", "raw_name": "Leche Evaporada Azul Lata 390g", "brand": "GLORIA", "category_path": "/Lacteos", "gtin": None, "gtin_interno": False, "measurement_unit": "un", "mkt": True},
    ]

    cands = generate_probabilistic_candidates(
        skus,
        active_bridges=active_bridges,
        existing_trade_items=existing_tis,
        existing_gtins={},
        rejected_pairs=set(),
        idf={},
        rules=rules,
        model=model,
        retailer_filter=None,
    )
    assert len(cands) == 1
    assert cands[0]["sku_id"] == "t_ok"
    assert cands[0]["candidate_trade_item_id"] == ti_gloria
    assert cands[0]["reason"] == "abstencion_n3"

    # Si un humano ya rechazó (tottus, t_ok, ti_gloria), no debe reaparecer
    cands_after_rej = generate_probabilistic_candidates(
        skus,
        active_bridges=active_bridges,
        existing_trade_items=existing_tis,
        existing_gtins={},
        rejected_pairs={("tottus", "t_ok", ti_gloria)},
        idf={},
        rules=rules,
        model=model,
        retailer_filter=None,
    )
    assert cands_after_rej == []
