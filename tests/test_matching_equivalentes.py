import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching.equivalentes import classify_trade_item, load_comparison_rules


def _ti(desc: str, tot: float, ub: str, ptype: str | None = None, combo: bool = False, al_peso: bool = False):
    return {
        "commercial_description": desc,
        "product_type": ptype,
        "contenido_total": tot,
        "contenido_unidad_base": ub,
        "combo": combo,
        "al_peso": al_peso,
    }


def test_equivalentes_clasifica_canasta_basica_y_rechaza_falsos_positivos():
    rules = load_comparison_rules()

    # Casos válidos
    g_arroz = classify_trade_item(_ti("Arroz Extra Costeño Bolsa 750g", 750.0, "g"), rules)
    assert g_arroz is not None and g_arroz["group_code"] == "arroz:extra:750_1050g"

    g_aceite = classify_trade_item(_ti("Aceite Vegetal Primor Botella 900ml", 900.0, "ml"), rules)
    assert g_aceite is not None and g_aceite["group_code"] == "aceite_cocina:vegetal:750_1050ml"

    g_leche = classify_trade_item(_ti("Leche Evaporada Gloria Sin Lactosa Lata 390g", 390.0, "g"), rules)
    assert g_leche is not None and g_leche["group_code"] == "leche_evaporada:sin_lactosa:350_450g"

    g_gas = classify_trade_item(_ti("Gaseosa Coca Cola Sin Azúcar Botella 1.5L", 1500.0, "ml"), rules)
    assert g_gas is not None and g_gas["group_code"] == "gaseosa:sin_azucar:1400_1750ml"

    g_agua = classify_trade_item(_ti("Agua sin Gas San Luis Botella 625ml", 625.0, "ml"), rules)
    assert g_agua is not None and g_agua["group_code"] == "agua:sin_gas:500_750ml"

    # Falsos positivos que DEBEN ser rechazados estrictamente
    assert classify_trade_item(_ti("Aceite Corporal Johnson's Baby 900ml", 900.0, "ml"), rules) is None
    assert classify_trade_item(_ti("Agua Micelar Garnier Botella 500ml", 500.0, "ml"), rules) is None
    assert classify_trade_item(_ti("Leche de Coco Orgánica 1L", 1000.0, "ml"), rules) is None
    assert classify_trade_item(_ti("Arroz con Leche Postre 800g", 800.0, "g"), rules) is None
    assert classify_trade_item(_ti("Arroz Extra Costeño Bolsa 750g", 750.0, "g", combo=True), rules) is None
    # Fuera de rango de tamaño
    assert classify_trade_item(_ti("Aceite Vegetal Primor 200ml", 200.0, "ml"), rules) is None
