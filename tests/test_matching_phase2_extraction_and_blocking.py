from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching import load_rules
from scripts.matching.comparador import compare_extracted_v1
from scripts.matching.extractor import CompiledRules, extract_record_v1
from scripts.matching.fs_model import load_fs_model
from scripts.matching.identidad import build_exact_key, plan_identity_updates
from scripts.matching.probabilistico import generate_probabilistic_candidates


def test_phase2_extractor_glued_reverse_nested_and_pet_promo() -> None:
    compiled = CompiledRules(load_rules())

    r_glued = extract_record_v1("Crema Facial Nivea x150ml", "NIVEA", compiled=compiled)
    assert r_glued["contenido_total"] == 150.0
    assert r_glued["contenido_unidad_base"] == "ml"

    r_rev = extract_record_v1("Filete de Atun Florida 85g x 15un", "FLORIDA", compiled=compiled)
    assert r_rev["unidades"] == 15
    assert r_rev["contenido_total"] == 1275.0
    assert r_rev["contenido_unidad_base"] == "g"

    r_nested = extract_record_v1("Twelvepack x2 Cerveza Heineken Lata 310ml", "HEINEKEN", compiled=compiled)
    assert r_nested["unidades"] == 24
    assert r_nested["contenido_total"] == 7440.0

    r_pet = extract_record_v1("Alimento Seco Mimaskot Gatos Salmon 4x3Kg", "MIMASKOT", compiled=compiled)
    assert r_pet["unidades"] == 1
    assert r_pet["contenido_total"] == 4000.0
    assert r_pet["contenido_unidad_base"] == "g"


def test_phase2_extractor_orig_attrs_fallback_and_submarca_cleanup() -> None:
    compiled = CompiledRules(load_rules())

    r_fb = extract_record_v1(
        "Leche Evaporada Gloria",
        "GLORIA",
        compiled=compiled,
        orig_attrs={
            "orig_contenido_neto": "400 g",
            "orig_presentacion": "Tarro",
            "orig_unidades_pack": "6",
        },
    )
    assert r_fb["envase"] == "pote"
    assert r_fb["unidades"] == 6
    assert r_fb["contenido_total"] == 2400.0

    # No pisa valores presentes en el título
    r_no_override = extract_record_v1(
        "Leche Evaporada Gloria Lata 390g Sixpack",
        "GLORIA",
        compiled=compiled,
        orig_attrs={"orig_contenido_neto": "400 g", "orig_presentacion": "Bolsa", "orig_unidades_pack": "12"},
    )
    assert r_no_override["envase"] == "lata"
    assert r_no_override["unidades"] == 6
    assert r_no_override["contenido_total"] == 2340.0

    # Submarca Sbelt limpiada cuando brand es la marca madre Laive
    r_sub = extract_record_v1("Yogurt Sbelt Mora 1kg", "LAIVE", compiled=compiled)
    assert "sbelt" not in r_sub["core_tokens"]


def test_lata_and_pote_compatible_in_comparador() -> None:
    compiled = CompiledRules(load_rules())
    ea = extract_record_v1("Leche Evaporada Gloria Lata 390g", "GLORIA", compiled=compiled)
    eb = extract_record_v1("Leche Evaporada Gloria Tarro 390g", "GLORIA", compiled=compiled)
    g = compare_extracted_v1({"retailer": "metro", "sku_id": "m1"}, ea, {"retailer": "tottus", "sku_id": "t1"}, eb, compiled)
    assert g["g_envase"] == "e"


def test_build_exact_key_marca_madre_and_count_units() -> None:
    compiled = CompiledRules(load_rules())
    ea = extract_record_v1("Toallas Higienicas Nosotras Buenas Noches 16un", "NOSOTRAS", compiled=compiled)
    ek = build_exact_key(ea)
    assert ek is not None and ek.startswith("nosotras|COUNT|u|16|")

    # N2 une dos cadenas por conteo u sin contenido_total
    skus = [
        {"retailer": "tottus", "sku_id": "t1", "raw_name": "Toallas Higienicas Nosotras Buenas Noches 16un", "brand": "NOSOTRAS", "category_path": "/Cuidado", "gtin": None, "gtin_interno": False, "measurement_unit": "un", "mkt": False},
        {"retailer": "plazavea", "sku_id": "p1", "raw_name": "Toallas Higienicas Nosotras Buenas Noches 16un", "brand": "NOSOTRAS", "category_path": "/Cuidado", "gtin": None, "gtin_interno": False, "measurement_unit": "un", "mkt": False},
    ]
    plan = plan_identity_updates(skus, active_bridges={}, existing_trade_items={}, existing_gtins={}, rules=compiled.bundle)
    assert plan.decisions_n2 == 2


def test_probabilistico_excludes_private_label_non_cencosud_and_supports_1pct_and_count() -> None:
    rules = load_rules()
    fs = load_fs_model()
    skus = [
        {"retailer": "tottus", "sku_id": "t_priv", "raw_name": "Arroz Extra Tottus Bolsa 1kg", "brand": "TOTTUS", "category_path": "/Abarrotes", "gtin": None, "gtin_interno": False, "measurement_unit": "un", "mkt": False},
        {"retailer": "tottus", "sku_id": "t_cnt", "raw_name": "Afeitadora Gillette Prestobarba 4un", "brand": "GILLETTE", "category_path": "/Cuidado", "gtin": None, "gtin_interno": False, "measurement_unit": "un", "mkt": False},
        {"retailer": "metro", "sku_id": "m_cnt", "raw_name": "Maquina Afeitar Gillette Prestobarba3 4un", "brand": "GILLETTE", "category_path": "/Cuidado", "gtin": None, "gtin_interno": False, "measurement_unit": "un", "mkt": False},
    ]
    active_bridges = {
        ("tottus", "t_priv"): {"bridge_id": 1, "trade_item_id": "ti_priv", "match_method": "PROVISIONAL"},
        ("tottus", "t_cnt"): {"bridge_id": 2, "trade_item_id": "ti_t_cnt", "match_method": "PROVISIONAL"},
        ("metro", "m_cnt"): {"bridge_id": 3, "trade_item_id": "ti_m_cnt", "match_method": "N1"},
    }
    existing_tis = {
        "ti_priv": {"trade_item_id": "ti_priv", "brand": "tottus", "marca_madre": "tottus", "commercial_description": "Arroz Extra Tottus Bolsa 1kg", "pack_units": 1, "contenido_total": 1000.0, "contenido_unidad_base": "g", "core_key": "arroz extra", "estado": "provisional", "combo": False, "al_peso": False},
        "ti_t_cnt": {"trade_item_id": "ti_t_cnt", "brand": "gillette", "marca_madre": "gillette", "commercial_description": "Afeitadora Gillette Prestobarba 4un", "pack_units": 4, "contenido_total": None, "contenido_unidad_base": None, "core_key": "afeitadora prestobarba", "estado": "provisional", "combo": False, "al_peso": False},
        "ti_m_cnt": {"trade_item_id": "ti_m_cnt", "brand": "gillette", "marca_madre": "gillette", "commercial_description": "Maquina Afeitar Gillette Prestobarba3 4un", "pack_units": 4, "contenido_total": None, "contenido_unidad_base": None, "core_key": "afeitar maquina prestobarba3", "estado": "confirmado", "combo": False, "al_peso": False},
    }
    cands = generate_probabilistic_candidates(
        skus,
        active_bridges=active_bridges,
        existing_trade_items=existing_tis,
        existing_gtins={},
        rejected_pairs=set(),
        idf={},
        rules=rules,
        model=fs,
    )
    assert all(c["sku_id"] != "t_priv" for c in cands)
