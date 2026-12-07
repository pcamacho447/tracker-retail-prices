import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching.equivalentes import classify_trade_item, load_comparison_rules


def _ti(
    desc: str,
    tot: float | None,
    ub: str | None,
    ptype: str | None = None,
    combo: bool = False,
    al_peso: bool = False,
    pack_units: int | None = None,
):
    return {
        "commercial_description": desc,
        "product_type": ptype,
        "contenido_total": tot,
        "contenido_unidad_base": ub,
        "pack_units": pack_units,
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
    assert classify_trade_item(_ti("Agua Micellar Purificante Bioderma Sebium H2O 500ml", 500.0, "ml"), rules) is None
    assert classify_trade_item(_ti("Agua Mineral SOCOSANI Limón Botella 500ml", 500.0, "ml"), rules) is None
    assert classify_trade_item(_ti("Gel de Baño Palmolive Smoothie Berries, Plátano y Yogurt 760ml", 760.0, "ml"), rules) is None
    assert classify_trade_item(_ti("Verdura Picada para Tallarín Saltado BELL'S Bandeja 400g", 400.0, "g"), rules) is None
    assert classify_trade_item(_ti("Tallarín Saltado de Pollo Cuisine & Co 400g", 400.0, "g"), rules) is None
    assert classify_trade_item(_ti("Mezcla de Aceite de Girasol con Aceite de Oliva Borges 1L", 1000.0, "ml"), rules) is None
    assert classify_trade_item(_ti("Leche de Coco Orgánica 1L", 1000.0, "ml"), rules) is None
    assert classify_trade_item(_ti("Arroz con Leche Postre 800g", 800.0, "g"), rules) is None
    assert classify_trade_item(_ti("Arroz Extra Costeño Bolsa 750g", 750.0, "g", combo=True), rules) is None
    # Fuera de rango de tamaño
    assert classify_trade_item(_ti("Aceite Vegetal Primor 200ml", 200.0, "ml"), rules) is None

    # Rasgos clave finos (Zero Lacto, 0% Grasa, Parcialmente Descremado, Arroz Superior Añejo)
    g_zl = classify_trade_item(_ti("Leche GLORIA Zero Lacto Lata 390g", 390.0, "g"), rules)
    assert g_zl is not None and g_zl["group_code"] == "leche_evaporada:sin_lactosa:350_450g"

    g_y0 = classify_trade_item(_ti("Yogurt Bebible BELL'S 0% Grasa Sabor a Fresa Galonera 1.7Kg", 1700.0, "g"), rules)
    assert g_y0 is not None and g_y0["group_code"] == "yogurt:light_zero:1500_2000"

    g_yp = classify_trade_item(_ti("Yogurt Parcialmente Descremado GLORIA Fresa Galonera 1.6Kg", 1600.0, "g"), rules)
    assert g_yp is not None and g_yp["group_code"] == "yogurt:regular:1500_2000"

    g_sup = classify_trade_item(_ti("Arroz Superior Añejo Faraón Rojo 750g", 750.0, "g"), rules)
    assert g_sup is not None and g_sup["group_code"] == "arroz:superior:750_1050g"


def test_equivalentes_familias_ampliadas_y_por_unidad():
    rules = load_comparison_rules()

    # Despensa adicional
    assert classify_trade_item(_ti("Azúcar Rubia Cartavio Bolsa 1kg", 1000.0, "g"), rules)["group_code"] == "azucar:rubia:900_1100g"
    assert classify_trade_item(_ti("Avena Tradicional Santa Catalina 500g", 500.0, "g"), rules)["group_code"] == "avena:tradicional:250_550g"
    assert classify_trade_item(_ti("Lenteja Costeño Bolsa 500g", 500.0, "g"), rules)["group_code"] == "menestras:lenteja:400_550g"
    assert classify_trade_item(_ti("Filete de Atún Florida Lata 140g", 140.0, "g"), rules)["group_code"] == "atun_conservas:filete:120_190g"
    assert classify_trade_item(_ti("Harina Preparada Blanca Flor Bolsa 1kg", 1000.0, "g"), rules)["group_code"] == "harina:preparada:900_1100g"
    assert classify_trade_item(_ti("Café Instantáneo Nescafé Tradición Frasco 170g", 170.0, "g"), rules)["group_code"] == "cafe:instantaneo:150_270g"
    assert classify_trade_item(_ti("Mayonesa Alacena Doypack 475g", 475.0, "g"), rules)["group_code"] == "salsas_cremas:mayonesa:350_550"

    # Frescos / Lácteos / Bebidas adicionales (incluye huevos por unidad)
    assert classify_trade_item(_ti("Huevos Pardos La Calera Bandeja 15un", None, None, pack_units=15), rules)["group_code"] == "huevos:pardo:15_20u"
    assert classify_trade_item(_ti("Huevo Sorpresa Kinder Joy 2un", None, None, pack_units=2), rules) is None
    assert classify_trade_item(_ti("Mantequilla Gloria con Sal Barra 200g", 200.0, "g"), rules)["group_code"] == "mantequilla_margarina:mantequilla_con_sal:180_250g"
    assert classify_trade_item(_ti("Queso Edam Laive Tajado 180g", 180.0, "g"), rules)["group_code"] == "queso:edam:150_260g"
    assert classify_trade_item(_ti("Hot Dog de Pollo San Fernando 250g", 250.0, "g"), rules)["group_code"] == "embutidos:hot_dog:150_260g"
    assert classify_trade_item(_ti("Néctar de Durazno Frugos del Valle Caja 1L", 1000.0, "ml"), rules)["group_code"] == "jugos_nectares:regular:850_1100ml"

    # Limpieza (incluye papel higiénico por rollo)
    assert classify_trade_item(_ti("Detergente en Polvo Bolívar Floral 2.4kg", 2400.0, "g"), rules)["group_code"] == "detergente_polvo:polvo:1800_2700g"
    assert classify_trade_item(_ti("Detergente Líquido Ariel 2L", 2000.0, "ml"), rules)["group_code"] == "detergente_liquido:liquido:1800_2500ml"
    assert classify_trade_item(_ti("Lavavajillas Líquido Sapolio Limón 900ml", 900.0, "ml"), rules)["group_code"] == "lavavajillas_liquido:liquido:850_1300ml"
    assert classify_trade_item(_ti("Lavavajillas en Pasta Ayudín Limón 800g", 800.0, "g"), rules)["group_code"] == "lavavajillas_pasta:pasta:450_950g"
    assert classify_trade_item(_ti("Papel Higiénico Suave Triple Hoja Paquete 24un", None, None, pack_units=24), rules)["group_code"] == "papel_higienico:triple_hoja:20_24u"

    # Cuidado personal y mascotas
    assert classify_trade_item(_ti("Shampoo Sedal Ceramidas Botella 340ml", 340.0, "ml"), rules)["group_code"] == "shampoo:regular:300_450ml"
    assert classify_trade_item(_ti("Jabón de Tocador Dove Original 3x90g", 270.0, "g"), rules)["group_code"] == "jabon_barra:tocador:250_450g"
    assert classify_trade_item(_ti("Jabón Líquido Aval Manos 400ml", 400.0, "ml"), rules)["group_code"] == "jabon_liquido:manos_cuerpo:200_450ml"
    assert classify_trade_item(_ti("Alimento Seco para Perro Adulto Ricocan Cordero 15kg", 15000.0, "g"), rules)["group_code"] == "alimento_mascotas:perro_seco:7000_16000g"
    assert classify_trade_item(_ti("Alimento Húmedo para Gato Whiskas Sobre Atún 85g", 85.0, "g"), rules)["group_code"] == "alimento_mascotas:gato_humedo:75_160g"
    # No debe colar atún de gato en atun_conservas ni shampoo de perro en shampoo
    assert classify_trade_item(_ti("Alimento Húmedo para Gato Whiskas Sobre Atún 140g", 140.0, "g"), rules)["group_code"] == "alimento_mascotas:gato_humedo:75_160g"
    assert classify_trade_item(_ti("Shampoo para Perro Petys 400ml", 400.0, "ml"), rules) is None
    assert classify_trade_item(_ti("Shampoo 4 en 1 para Perros Botella 380 mL", 380.0, "ml"), rules) is None
    assert classify_trade_item(_ti("Jabón Mágico Dr Beckmann 100g", 100.0, "g"), rules) is None
    assert classify_trade_item(_ti("Mantequilla Chocomaní THE BUTTER FACTORY Frasco 200g", 200.0, "g"), rules) is None
    assert classify_trade_item(_ti("Lentejas Burger Sanúa 400g", 400.0, "g"), rules) is None
    assert classify_trade_item(_ti("Pack Alimento Húmedo FELIX Gatito Megamix 85g x15un", 85.0, "g"), rules) is None


def test_load_trade_item_departments_empty_and_modal(tmp_path):
    import polars as pl
    from scripts.matching.equivalentes import load_trade_item_departments

    uuid_a = "000094e4-9ac3-5e9e-82d7-447f00ca4e37"
    uuid_b = "11111111-2222-3333-4444-555555555555"

    # Empty parquets -> {}
    assert load_trade_item_departments(tmp_path, bridge_rows=[{"trade_item_id": uuid_a, "retailer": "tottus", "sku_id": "1"}]) == {}

    prod_dir = tmp_path / "data" / "tablas" / "productos"
    prod_dir.mkdir(parents=True)
    pl.DataFrame(
        {
            "retailer": ["tottus", "plazavea", "metro", "wong"],
            "sku_id": ["t1", "p1", "m1", "w1"],
            "departamento": ["Alimentos y bebidas", "Abarrotes", "Mascotas", "Abarrotes"],
            "category_path": ["", "", "", ""],
        }
    ).write_parquet(prod_dir / "productos_2026-12-01.parquet")

    # Tie between "Abarrotes" (2) and others -> Abarrotes; tie 1-1 -> alphabetical
    res = load_trade_item_departments(
        tmp_path,
        bridge_rows=[
            {"trade_item_id": uuid_a, "retailer": "tottus", "sku_id": "t1"},
            {"trade_item_id": uuid_a, "retailer": "plazavea", "sku_id": "p1"},
            {"trade_item_id": uuid_a, "retailer": "wong", "sku_id": "w1"},
            {"trade_item_id": uuid_b, "retailer": "tottus", "sku_id": "t1"},
            {"trade_item_id": uuid_b, "retailer": "metro", "sku_id": "m1"},
        ],
    )
    assert res[uuid_a] == "abarrotes"
    assert res[uuid_b] == "alimentos y bebidas"

    # Legacy data/productos fallback still works when data/tablas/ is absent
    legacy_repo = tmp_path / "legacy"
    legacy_prod_dir = legacy_repo / "data" / "productos"
    legacy_prod_dir.mkdir(parents=True)
    pl.DataFrame(
        {
            "retailer": ["tottus"],
            "sku_id": ["t1"],
            "departamento": ["Alimentos y bebidas"],
            "category_path": [""],
        }
    ).write_parquet(legacy_prod_dir / "productos_2026-12-01.parquet")
    legacy_res = load_trade_item_departments(
        legacy_repo,
        bridge_rows=[{"trade_item_id": uuid_a, "retailer": "tottus", "sku_id": "t1"}],
    )
    assert legacy_res[uuid_a] == "alimentos y bebidas"


def test_department_filtering_tottus():
    from scripts.matching.equivalentes import ComparisonRules, classify_trade_item

    rules = ComparisonRules(
        version="test",
        content_hash="0" * 64,
        tipos=[
            {
                "type_id": "snack_test",
                "category_id": "snacks",
                "comparison_unit": "kg",
                "allowed_units": ["g"],
                "allowed_departments": ["Alimentos y bebidas", "Abarrotes"],
                "excluded_departments": ["Mascotas"],
                "include_any": [r"\bpapas\b"],
                "exclude_any": [],
                "traits": [{"trait_id": "clasico", "label": "Clásico", "match_any": [r"\bpapas\b"]}],
                "size_buckets": [{"bucket_id": "100_200g", "label": "100-200g", "min_val": 100, "max_val": 200}],
            }
        ],
    )
    ti_ok = {
        "commercial_description": "Papas Fritas 150g",
        "product_type": "",
        "departamento": "Alimentos y bebidas",
        "combo": False,
        "al_peso": False,
        "pack_units": 1,
        "contenido_total": 150.0,
        "contenido_unidad_base": "g",
    }
    ti_bad = {**ti_ok, "departamento": "Mascotas"}
    assert classify_trade_item(ti_ok, rules) is not None
    assert classify_trade_item(ti_bad, rules) is None
