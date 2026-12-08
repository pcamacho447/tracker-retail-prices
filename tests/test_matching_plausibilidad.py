from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching import load_rules
from scripts.matching.plausibilidad import CompiledTaxonomyRules, classify_taxonomy_plausibility


def _rules() -> CompiledTaxonomyRules:
    return CompiledTaxonomyRules(load_rules().plausibilidad_taxonomia)


def test_mal_categorizado_camas_wong() -> None:
    r = _rules()
    res = classify_taxonomy_plausibility(
        retailer="wong",
        raw_name="Cama Europea Pocket Max King Charcoal + 2 Almohadas + Protector",
        brand="PARAISO",
        category_path="/Higiene, Salud y Belleza/Cuidado Facial y Corporal/Cremas Corporales/",
        departamento="Higiene, Salud y Belleza",
        orig_tipo_producto="Camas Europeas",
        rules=r,
    )
    assert res.clase_taxonomia == "mal_categorizado_retailer"
    assert res.es_fmcg_core is False


def test_secadoras_cabello_tottus_son_electrobelleza_no_mal_categorizado() -> None:
    r = _rules()
    for name, brand in (
        ("Secadora Blume Smart Dryer Sg-B3160", "SIEGEN"),
        ("Secadora de Cabello Portatil Hc25", "BEURER"),
        ("Secadora Diva Std 220V", "GAMA"),
    ):
        res = classify_taxonomy_plausibility(
            retailer="tottus",
            raw_name=name,
            brand=brand,
            category_path="J1102020206",
            departamento="Belleza, higiene y salud",
            orig_tipo_producto=None,
            rules=r,
        )
        assert res.clase_taxonomia == "durable_electrobelleza_salud"
        assert res.es_fmcg_core is False


def test_secadora_ropa_en_limpieza_es_mal_categorizado() -> None:
    r = _rules()
    res = classify_taxonomy_plausibility(
        retailer="wong",
        raw_name="Secadora de Ropa LG 9kg",
        brand="LG",
        category_path="/Limpieza/",
        departamento="Limpieza",
        orig_tipo_producto=None,
        rules=r,
    )
    assert res.clase_taxonomia == "mal_categorizado_retailer"
    assert res.es_fmcg_core is False


def test_fuera_de_alcance_y_automotriz() -> None:
    r = _rules()
    horno = classify_taxonomy_plausibility(
        retailer="wong",
        raw_name="Horno Indurama Empotrable HEI-75",
        brand="INDURAMA",
        category_path="/Electrohogar/Cocina/Hornos Empotrables/",
        departamento="Electrohogar",
        orig_tipo_producto=None,
        rules=r,
    )
    assert horno.clase_taxonomia == "fuera_de_alcance"
    assert horno.es_fmcg_core is False

    auto = classify_taxonomy_plausibility(
        retailer="metro",
        raw_name="Llave de Ruedas Top Gan",
        brand="TOP GAN",
        category_path="/Limpieza/Limpieza de Automóviles/Accesorios/",
        departamento="Limpieza",
        orig_tipo_producto="Llaves y Herramientas Auto",
        rules=r,
    )
    assert auto.clase_taxonomia == "durable_automotriz_en_limpieza"
    assert auto.es_fmcg_core is False


def test_trampas_lexicas_son_fmcg_valido() -> None:
    r = _rules()
    trampas = [
        ("Lustra Muebles Pledge 378ml", "/Limpieza/", "Limpieza", "Lustra Muebles"),
        ("Suavizante para Secadora FROSCH", "/Limpieza/", "Limpieza", None),
        ("Limpiador de Freidora de Aire HG", "/Limpieza/", "Limpieza", None),
        ("Popcorn para Microondas ACT II", "/Abarrotes/", "Abarrotes", None),
        ("Cama para Perros Pet's Fun", "/Mascotas/", "Mascotas", None),
        ("Vino Cono Sur Bicicleta 750ml", "/Vinos/", "Cervezas, Vinos y Licores", None),
        ("Repuesto Cepillo Eléctrico Oral-B 2un", "/Higiene/", "Higiene, Salud y Belleza", None),
    ]
    for name, cp, dept, orig in trampas:
        res = classify_taxonomy_plausibility(
            retailer="wong",
            raw_name=name,
            brand="GENERICO",
            category_path=cp,
            departamento=dept,
            orig_tipo_producto=orig,
            rules=r,
        )
        assert res.clase_taxonomia == "fmcg_valido", f"Fallo en trampa: {name}"
        assert res.es_fmcg_core is True
