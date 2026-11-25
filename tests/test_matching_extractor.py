import sys
from pathlib import Path
import polars as pl
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching import load_rules
from scripts.matching.extractor import CompiledRules, extract_record_v1, extract_v1


@pytest.fixture(scope="module")
def compiled():
    return CompiledRules(load_rules())


def test_combo_detection_and_fps_not_combo(compiled):
    r_combo = extract_record_v1("Detergente Ariel 3L + Suavizante Downy 2.6L", "Ariel", compiled=compiled)
    assert r_combo["combo"] is True
    assert r_combo["unidades"] is None
    assert r_combo["contenido_total"] is None

    r_regalo = extract_record_v1("MAIZ MORADO HEALTHNATURAL 500MG + REGALO PASTILLERO", "GENÉRICO", compiled=compiled)
    assert r_regalo["combo"] is True

    # FPS50+ y Advance+ NO son combos (signo + pegado)
    r_adv = extract_record_v1("Tripack Suplemento Nutricional Enfagrow Advance+ Vainilla 900g", "Enfagrow", compiled=compiled)
    assert r_adv["combo"] is False


def test_al_peso_detection(compiled):
    r = extract_record_v1("Entraña Fina BIG RANCH x kg", "BIG RANCH", measurement_unit="kg", compiled=compiled)
    assert r["al_peso"] is True
    assert r["unidades"] is None
    assert r["medida_base"] == "kg"
    assert r["factor_base"] == 1.0


def test_marca_generico_and_submarcas(compiled):
    r_gen = extract_record_v1("Jugo de Naranja Ecofresh Botella 1L", "Genérico", compiled=compiled)
    assert r_gen["marca_norm"] is None
    assert r_gen["marca_estado"] == "desconocido"

    r_resc = extract_record_v1("Pack Shampoo Y Acondicionador Santa Bomba 500 ml - ELEVE", "GENÉRICO", compiled=compiled)
    assert r_resc["marca_norm"] == "eleve"
    assert r_resc["marca_estado"] == "ok"

    r_sub = extract_record_v1("Yogurt SBELT Mora Galonera 1.7Kg", "SBELT", compiled=compiled)
    assert r_sub["marca_norm"] == "sbelt"
    assert r_sub["marca_madre"] == "laive"


def test_dimensiones_fisicas_y_vasos_oz_ignorados(compiled):
    r_alf = extract_record_v1("Alfombra Colectora Atrapa Arena para Gatos 30x45cm Antideslizante Doble Capa", "M", compiled=compiled)
    assert r_alf["contenido_total"] is None
    assert r_alf["contenido_unidad_base"] is None
    assert r_alf["unidades"] == 1

    r_pinza = extract_record_v1("Pinza Porta Agujas Mayo Hegar Recta 18 Cm", "M", compiled=compiled)
    assert r_pinza["contenido_total"] is None
    assert r_pinza["unidades"] == 1

    r_vasos = extract_record_v1("Vasos de Plástico TAMI 7 Oz Paquete 25un 99x99x99mm", "TAMI", compiled=compiled)
    assert r_vasos["contenido_total"] is None
    assert r_vasos["unidades"] == 25


def test_contenido_cada_vs_total_y_onzas(compiled):
    r_agua = extract_record_v1("Agua sin Gas SAN LUIS Botella 750ml Paquete 6un", "SAN LUIS", compiled=compiled)
    assert r_agua["unidades"] == 6
    assert r_agua["contenido_es"] == "unidad"
    assert r_agua["contenido_total"] == 4500.0
    assert r_agua["contenido_unidad_base"] == "ml"

    r_te = extract_record_v1("Té Negro Mora Huerto del Edén Pack 100 Und 120 g", "Huerto", compiled=compiled)
    assert r_te["unidades"] == 100
    assert r_te["contenido_es"] == "total"
    assert r_te["contenido_total"] == 120.0

    r_galleta = extract_record_v1("Galleta Casino Sabor Fresa Sixpack 258 g", "Casino", compiled=compiled)
    assert r_galleta["unidades"] == 6
    assert r_galleta["contenido_es"] == "total"
    assert r_galleta["contenido_total"] == 258.0

    r_oz = extract_record_v1("Pimienta Negra Entera Badia Sobre 0.5 Onzas", "Badia", compiled=compiled)
    assert r_oz["contenido_unidad_base"] == "oz"
    assert r_oz["contenido_total"] == 0.5


def test_sin_medida_default_unidad_1_y_unicode_largo(compiled):
    r = extract_record_v1("Escoba\xa0Clásica\u202f" + "Extra " * 40, "Virutex", compiled=compiled)
    assert r["unidades"] == 1
    assert r["unidades_estado"] == "ok"
    assert r["contenido_estado"] == "desconocido"


def test_envases_finos_y_genericos(compiled):
    r_bot = extract_record_v1("Yogurt Griego Botella 800 g", "Laive", compiled=compiled)
    r_vas = extract_record_v1("Yogurt Griego Vaso 500 g", "Laive", compiled=compiled)
    r_gen = extract_record_v1("Yogurt Griego Envase 500 g", "Laive", compiled=compiled)
    assert r_bot["envase"] == "botella"
    assert r_vas["envase"] == "vaso"
    assert r_gen["envase"] is None
    assert r_gen["envase_estado"] == "desconocido"


def test_extract_v1_dataframe():
    df = pl.DataFrame({
        "retailer": ["plazavea", "tottus"],
        "sku_id": ["1", "2"],
        "raw_name": ["Leche Gloria Lata 390g", "Shampoo Pantene 400ml + Acondicionador 400ml"],
        "brand": ["GLORIA", "PANTENE"],
        "measurement_unit": ["un", "un"],
    })
    out = extract_v1(df)
    assert out.height == 2
    assert out["contenido_total"][0] == 390.0
    assert out["combo"][1] is True
    assert out["version_reglas"][0].startswith("v1.0.0+")
