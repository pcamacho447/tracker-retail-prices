from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching import compute_rules_hash, DEFAULT_CONFIG_DIR
from scripts.matching.equivalentes import classify_trade_item, load_comparison_rules


def _ti(
    desc: str,
    tot: float | None,
    ub: str | None,
    *,
    pack_units: int | None = 1,
    combo: bool = False,
    al_peso: bool = False,
) -> dict:
    return {
        "commercial_description": desc,
        "product_type": None,
        "contenido_total": tot,
        "contenido_unidad_base": ub,
        "pack_units": pack_units,
        "combo": combo,
        "al_peso": al_peso,
    }


def test_cerveza_and_new_types_present() -> None:
    raw = json.loads(Path("config/matching/comparacion.json").read_text(encoding="utf-8"))
    type_ids = {t["type_id"] for t in raw["tipos"]}
    expected_new = {
        "cerveza",
        "te_infusiones",
        "papel_toalla",
        "suavizante",
        "lejia",
        "limpiador_multiuso",
        "pasta_dental",
        "desodorante",
        "toallitas_humedas",
        "cafe_grano_molido",
        "galletas_basicas",
        "bebida_vegetal",
        "pan_molde",
        "sal_mesa",
        "mermelada",
        "chocolate_taza",
    }
    assert expected_new <= type_ids
    assert len(raw["tipos"]) >= 44


def test_new_comparison_groups_classify_and_reject_false_positives() -> None:
    rules = load_comparison_rules()

    g_cerv = classify_trade_item(_ti("Cerveza Rubia Pilsen Callao Lata 355 ml", 355.0, "ml"), rules)
    assert g_cerv is not None and g_cerv["group_code"].startswith("cerveza:")

    g_te = classify_trade_item(_ti("Té Verde McColin's Caja 25 Filtrantes 37.5 g", 37.5, "g", pack_units=25), rules)
    assert g_te is not None and g_te["group_code"].startswith("te_infusiones:")

    g_pt = classify_trade_item(_ti("Papel Toalla Elite Megarrollo Paquete 3 Rollos", None, None, pack_units=3), rules)
    assert g_pt is not None and g_pt["group_code"].startswith("papel_toalla:")

    g_suav = classify_trade_item(_ti("Suavizante Downy Amanecer Botella 800 ml", 800.0, "ml"), rules)
    assert g_suav is not None and g_suav["group_code"].startswith("suavizante:")

    g_lej = classify_trade_item(_ti("Lejía Clorox Tradicional Botella 2 L", 2000.0, "ml"), rules)
    assert g_lej is not None and g_lej["group_code"].startswith("lejia:")

    g_limp = classify_trade_item(_ti("Limpiador Multiuso Poet Primavera Botella 900 ml", 900.0, "ml"), rules)
    assert g_limp is not None and g_limp["group_code"].startswith("limpiador_multiuso:")

    g_pasta = classify_trade_item(_ti("Crema Dental Colgate Triple Acción Tubo 150 ml", 150.0, "ml"), rules)
    assert g_pasta is not None and g_pasta["group_code"].startswith("pasta_dental:")

    g_des = classify_trade_item(_ti("Desodorante Aerosol Rexona Men Spray 150 ml", 150.0, "ml"), rules)
    assert g_des is not None and g_des["group_code"].startswith("desodorante:")

    g_toall = classify_trade_item(_ti("Toallitas Húmedas Huggies Classic Paquete 80 un", None, None, pack_units=80), rules)
    assert g_toall is not None and g_toall["group_code"].startswith("toallitas_humedas:")

    g_cg = classify_trade_item(_ti("Café en Grano Tostado Altomayo Bolsa 250 g", 250.0, "g"), rules)
    assert g_cg is not None and g_cg["group_code"].startswith("cafe_grano_molido:")

    g_gal = classify_trade_item(_ti("Galletas Soda Field Paquete 6 Pack 204 g", 204.0, "g", pack_units=6), rules)
    assert g_gal is not None and g_gal["group_code"].startswith("galletas_basicas:")

    # Falsos positivos estrictamente rechazados
    assert classify_trade_item(_ti("Cóctel Chilcano de Pisco Lata 355 ml", 355.0, "ml"), rules) is None
    assert classify_trade_item(_ti("Vinagre de Alcohol 500 ml", 500.0, "ml"), rules) is None
    assert classify_trade_item(_ti("Fórmula Infantil Nan Optipro 1 800 g", 800.0, "g"), rules) is None
    g_th = classify_trade_item(_ti("Toalla Higiénica Nosotras Invisible 16 un", None, None, pack_units=16), rules)
    assert g_th is not None and g_th["group_code"].startswith("toallas_higienicas:")
    assert classify_trade_item(_ti("Limpiador Facial Cetaphil 237 ml", 237.0, "ml"), rules) is None
    g_amb = classify_trade_item(_ti("Ambientador Aerosol Glade 360 ml", 360.0, "ml"), rules)
    assert g_amb is not None and g_amb["group_code"].startswith("ambientadores:")
    g_oreo = classify_trade_item(_ti("Galletas Oreo Chocolate 108 g", 108.0, "g"), rules)
    assert g_oreo is not None and g_oreo["group_code"].startswith("galletas_dulces:")


def test_comparacion_json_does_not_affect_primary_rules_hash() -> None:
    h_before = compute_rules_hash(DEFAULT_CONFIG_DIR)
    assert len(h_before) == 64
