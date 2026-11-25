import sys
from pathlib import Path
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching import load_rules
from scripts.matching.extractor import CompiledRules
from scripts.matching.comparador import compare_pair_v1, decide_v1


@pytest.fixture(scope="module")
def compiled():
    return CompiledRules(load_rules())


def _side(retailer: str, raw_name: str, brand: str | None, gtin: str | None = None, mu: str = "un"):
    return {
        "retailer": retailer,
        "sku_id": f"{retailer}_1",
        "mkt": False,
        "raw_name": raw_name,
        "brand": brand,
        "gtin": gtin,
        "gtin_interno": False,
        "measurement_unit": mu,
    }


def test_a3_conflicto_critico_nunca_aprueba_automaticamente():
    """Criterio A3: ningún conflicto en atributo crítico sale como N1 o N2 aunque tfidf sea 1.0."""
    base = {
        "comparte_codigo": False,
        "codigos_distintos": False,
        "g_marca": "e",
        "g_contenido": "e",
        "g_pack": "e",
        "g_envase": "e",
        "g_combo": "e",
        "g_al_peso": "e",
        "g_residuo": "e",
        "solo_a": [],
        "solo_b": [],
        "jac": 1.0,
    }
    for attr in ("g_marca", "g_contenido", "g_pack", "g_envase", "g_combo", "g_al_peso"):
        g = dict(base)
        g[attr] = "c"
        assert decide_v1(g, tfidf=1.0) == "veto"
        # Incluso con mismo código debe ir a abstención, nunca N1
        g_cc = dict(g, comparte_codigo=True)
        assert decide_v1(g_cc, tfidf=1.0) == "abstencion"


def test_mismo_codigo_con_variante_distinta_va_a_abstencion(compiled):
    a = _side("plazavea", "Shampoo FRUCTIS Crece Fuerte Dry Frasco 350ml", "FRUCTIS", gtin="7509552800001")
    b = _side("metro", "Shampoo Fructis Stop Caída 350ml", "Fructis", gtin="7509552800001")
    res = compare_pair_v1(a, b, compiled=compiled, tfidf=0.9)
    assert res["g_residuo"] == "c"
    assert res["decision_v1"] == "abstencion"


def test_submarca_y_generico_no_causan_falso_conflicto(compiled):
    a = _side("plazavea", "Yogurt SBELT Sabor a Mora Galonera 1.7Kg", "SBELT", gtin="7751234567890")
    b = _side("wong", "Yogurt Bebible Laive Sbelt Mora Galonera 1.7kg", "Laive", gtin="7751234567890")
    res = compare_pair_v1(a, b, compiled=compiled, tfidf=0.9)
    assert res["g_marca"] == "e"
    assert res["g_contenido"] == "e"

    a2 = _side("metro", "Jugo de Naranja Pasteurizada Ecofresh Botella 1L", "Eco Fresh", gtin="7759999999999")
    b2 = _side("plazavea", "Jugo de Naranja Pasteurizada Ecofresh Botella 1L", "Genérico", gtin="7759999999999")
    res2 = compare_pair_v1(a2, b2, compiled=compiled, tfidf=1.0)
    assert res2["g_marca"] == "e"
    assert res2["decision_v1"] == "N1"


def test_multipack_por_unidad_igual_a_twelvepack_total(compiled):
    a = _side("plazavea", "Galleta CASINO Sabor Menta Empaque 43g Paquete 12un", "CASINO", gtin="7750001112223")
    b = _side("metro", "Twelvepack Galletas con Crema Casino Menta Lover 516g", "Casino", gtin="7750001112223")
    res = compare_pair_v1(a, b, compiled=compiled, tfidf=0.8)
    assert res["g_contenido"] == "e"
    assert res["g_pack"] == "e"


def test_envase_botella_vs_vaso_veta(compiled):
    a = _side("tottus", "Yogurt Griego Frutos Rojos Botella 500 g", "Laive")
    b = _side("plazavea", "Yogurt Griego Frutos Rojos Vaso 500g", "LAIVE")
    res = compare_pair_v1(a, b, compiled=compiled, tfidf=0.9)
    assert res["g_envase"] == "c"
    assert res["decision_v1"] == "veto"


def test_n2_llave_exacta_sin_palabras_sueltas(compiled):
    a = _side("tottus", "Bebida Rehidratante Naranja Mandarina Botella 630 mL", "SUEROX")
    b = _side("wong", "Bebida Rehidratante Suerox Sabor Naranja - Mandarina Botella 630ml", "Suerox")
    res = compare_pair_v1(a, b, compiled=compiled, tfidf=0.95)
    assert res["g_marca"] == "e"
    assert res["g_contenido"] == "e"
    assert res["g_pack"] == "e"
    assert res["g_residuo"] == "e"
    assert res["decision_v1"] == "N2"
