"""Tests TDD para consolidación de submarcas y alias en config/matching/marcas.json."""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching import load_rules
from scripts.matching.extractor import CompiledRules, extract_record_v1
from scripts.matching.identidad import compare_extracted_v1


@pytest.mark.parametrize(
    ("raw_name_a", "brand_a", "raw_name_b", "brand_b"),
    [
        ("Chocolate Besos de Moza Clásico 24g", "BESOS DE MOZA", "Beso de Moza Vainilla Nestlé 24g", "NESTLE"),
        ("Cereal Fitness Miel 300g", "NESTLE FITNESS", "Cereal Nestlé Fitness Miel 300g", "NESTLE"),
        ("Tostadas Salmas Horno 180g", "SALMAS", "Tostadas de Maíz Sanissimo Salmas 180g", "SANISSIMO"),
        ("Tequila Olmeca Altos Reposado 750ml", "OLMECA ALTOS", "Tequila Olmeca Reposado 750ml", "OLMECA"),
        ("Gomitas Mogul Frutillas 500g", "MOGUL", "Gomitas Arcor Mogul Frutillas 500g", "ARCOR"),
        ("Bombones Bon o Bon 105g", "BON O BON", "Bombones Arcor Bon o Bon 105g", "ARCOR"),
        ("Esponja Scotch-Brite Cero Rayas 2un", "SCOTCH-BRITE", "Esponja 3M Scotch-Brite 2un", "3M"),
        ("Alimento Purina One Pollo 6kg", "PURINA ONE", "Alimento Perro One Pollo 6kg", "ONE"),
        ("Chocolate M&M Peanut 47.9g", "M&M", "Chocolate Confitado M&M's Peanut 47.9g", "M&M's"),
        ("Salsa Sillao LKK Claro 500ml", "LKK", "Sillau Lee Kum Kee Claro 500ml", "LEE KUM KEE"),
        ("Gaseosa Seven Up 3L", "SEVEN UP", "Gaseosa 7 Up 3L", "7 UP"),
        ("Concentrado Tomate Pomarola 110g", "POMAROLA", "Concentrado Tomate Molitalia 110g", "MOLITALIA"),
        ("Helado D'Onofrio Morochas 900ml", "D'ONOFRIO", "Helado Nestlé Morochas 900ml", "NESTLE"),
        ("Vino Casillero del Diablo 750ml", "CASILLERO DEL DIABLO", "Vino Concha y Toro Casillero 750ml", "CONCHA Y TORO"),
        ("Pisco Don Santiago Mosto Verde 500ml", "DON SANTIAGO", "Pisco Santiago Queirolo Mosto Verde 500ml", "SANTIAGO QUEIROLO"),
    ],
)
def test_submarcas_y_alias_evitan_conflicto_g_marca(
    raw_name_a: str, brand_a: str, raw_name_b: str, brand_b: str
) -> None:
    compiled = CompiledRules(load_rules())
    ext_a = extract_record_v1(raw_name_a, brand_a, "un", compiled=compiled)
    ext_b = extract_record_v1(raw_name_b, brand_b, "un", compiled=compiled)
    cmp = compare_extracted_v1(
        {"retailer": "tottus", "sku_id": "a", "mkt": False, "gtin": "7750001", "gtin_interno": False},
        ext_a,
        {"retailer": "plazavea", "sku_id": "b", "mkt": False, "gtin": "7750001", "gtin_interno": False},
        ext_b,
        compiled,
    )
    assert cmp["g_marca"] == "e", f"Esperado g_marca='e', obtenido {cmp['g_marca']} ({ext_a['marca_madre']} vs {ext_b['marca_madre']})"
    assert ext_a["marca_madre"] == ext_b["marca_madre"]
