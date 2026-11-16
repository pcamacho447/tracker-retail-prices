import sys
from datetime import date
from pathlib import Path
import polars as pl
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.referencia.baseline_v0 import (
    BASELINE_VERSION,
    MACRO,
    macro_categoria,
    load_day,
    extract_v0,
    GUARDS_SQL,
)
from tests.referencia_helpers import write_day

CASOS = [  # (raw_name, brand) -> (brand_key, c_unit, c_qty, n_pack, piezas, envase, core_key)
    (("Agua con Gas SAN LUIS Sabor a Manzana Botella 625ml Paquete 6un", "SAN LUIS"), ("sanluis", "ml", 625.0, 6, None, "rigido", "agua con gas manzana")),
    (("Tortilla de Maíz Tía Rosa 10un.", "Tía Rosa"), ("tiarosa", None, None, None, 10, None, "maiz tortilla")),
    (("Jabón en Barra PALMOLIVE Mandarina y Romero Pack 3x110g", "PALMOLIVE"), ("palmolive", "g", 110.0, 3, None, None, "jabon mandarina romero")),
    (("Lejía Tradicional Botella 4 Kg", "CLOROX"), ("clorox", "g", 4000.0, 1, None, "rigido", "lejia tradicional")),
    (("Leche Condensada Lata 393\u202fg", "GLORIA"), ("gloria", "g", 393.0, 1, None, "lata", "condensada leche")),
    (("Sixpack Cerveza Heineken Lata 310ml", "Heineken"), ("heineken", "ml", 310.0, 6, None, "lata", "cerveza")),
    (("Gaseosa COCA COLA Sabor Original Botella 1.5L", "COCA COLA"), ("cocacola", "ml", 1500.0, 1, None, "rigido", "gaseosa original")),
    (("Queso Fresco Gloria x kg", "Gloria"), ("gloria", None, None, None, None, None, "fresco kg queso")),
    (("Jamón San Fernando de Sándwich Paquete 200 g", "San Fernando"), ("sanfernando", "g", 200.0, 1, None, None, "jamon sandwich")),
    (("Esponja Scotch-Brite Extrema", "Scotch-Brite"), ("scotchbrite", None, None, None, None, None, "esponja extrema")),
]

@pytest.mark.parametrize("entrada,esperado", CASOS)
def test_extract_v0_matches_evidence(entrada, esperado):
    raw_name, brand = entrada
    exp_brand_key, exp_c_unit, exp_c_qty, exp_n_pack, exp_piezas, exp_envase, exp_core_key = esperado

    df = pl.DataFrame({
        "raw_name": [raw_name],
        "brand": [brand],
    })
    out = extract_v0(df.lazy()).collect()
    row = out.to_dicts()[0]

    assert row["brand_key"] == exp_brand_key
    assert row["c_unit"] == exp_c_unit
    assert row["c_qty"] == exp_c_qty
    assert row["n_pack"] == exp_n_pack
    assert row["piezas"] == exp_piezas
    assert row["envase"] == exp_envase
    assert row["core_key"] == exp_core_key

def test_extract_v0_survives_odd_characters():
    odd_name = "Producto con espacio no separable\xa0y longitud extrema " + "x" * 250
    df = pl.DataFrame({
        "raw_name": [odd_name],
        "brand": ["Marca Extraña"],
    })
    out = extract_v0(df.lazy()).collect()
    assert out.height == 1

def test_macro_categoria():
    assert macro_categoria("Útiles de aseo y limpieza") == "limpieza"
    assert macro_categoria("Packs") == "otros"
    assert macro_categoria(None) == "otros"

def test_load_day_joins_tables(tmp_path):
    rows = [
        {
            "retailer": "plazavea",
            "sku_id": "1001",
            "raw_name": "Arroz Costeño 1kg",
            "brand": "Costeño",
            "category_path": "Abarrotes",
            "departamento": "Abarrotes",
            "es_marketplace": None,
            "gtin": "7751234567890",
            "gtin_interno": False,
            "measurement_unit": "kg",
            "product_url": "https://example.com/1001",
            "selling_price": 5.0,
            "seller_id": "plazavea",
        },
        {
            "retailer": "metro",
            "sku_id": "2002",
            "raw_name": "Fideos Don Vittorio 500g",
            "brand": "Don Vittorio",
            "category_path": "Abarrotes",
            "departamento": "Abarrotes",
            "es_marketplace": True,
            "gtin": "7759876543210",
            "gtin_interno": False,
            "measurement_unit": "g",
            "product_url": "https://example.com/2002",
            "selling_price": 3.0,
            "seller_id": "otro_seller",
        }
    ]
    write_day(tmp_path, date(2026, 11, 15), rows)

    df = load_day(tmp_path, date(2026, 11, 15))
    assert df.height == 2
    cols = df.columns
    for c in ["retailer", "sku_id", "mkt", "departamento", "macro", "raw_name", "brand", "category_path", "gtin", "gtin_interno", "measurement_unit", "product_url"]:
        assert c in cols

    r_p = df.filter(pl.col("sku_id") == "1001").to_dicts()[0]
    assert r_p["mkt"] is False
    assert r_p["macro"] == "alimentos"

    r_m = df.filter(pl.col("sku_id") == "2002").to_dicts()[0]
    assert r_m["mkt"] is True
    assert r_m["macro"] == "alimentos"
