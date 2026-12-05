from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching.equivalentes import classify_trade_item, load_comparison_rules
from scripts.matching.validar_comparacion import validate_comparacion_config


def test_comparacion_json_valid_and_covers_all_25_inei() -> None:
    res = validate_comparacion_config(
        ROOT_DIR / "config" / "matching" / "comparacion.json",
        canasta_inei_path=ROOT_DIR / "config" / "analisis" / "canasta_inei.json",
    )
    assert res["valid"] is True, res["errors"]
    assert res["n_types"] >= 55


def test_audited_false_positives_are_blocked() -> None:
    rules = load_comparison_rules()

    cases_none = [
        {"commercial_description": "Gel Limpiador Espumoso Cerave 473ml", "product_type": "Limpieza", "contenido_total": 473.0, "contenido_unidad_base": "ml", "pack_units": 1, "combo": False, "al_peso": False},
        {"commercial_description": "Toallitas Humedas Te Verde con Aloe Empaque 100 Und", "product_type": "Te", "contenido_total": None, "contenido_unidad_base": None, "pack_units": 100, "combo": False, "al_peso": False},
        {"commercial_description": "Shampoo Brillo Simoniz Rapido 1000ml", "product_type": "Autos", "contenido_total": 1000.0, "contenido_unidad_base": "ml", "pack_units": 1, "combo": False, "al_peso": False},
        {"commercial_description": "Trozos de Bonito Ahumados Natural Fish 170g", "product_type": "Conservas", "contenido_total": 170.0, "contenido_unidad_base": "g", "pack_units": 1, "combo": False, "al_peso": False},
        {"commercial_description": "Queso Duro Iberico Curado Garcia Baquero 150g", "product_type": "Queso Fresco", "contenido_total": 150.0, "contenido_unidad_base": "g", "pack_units": 1, "combo": False, "al_peso": False},
        {"commercial_description": "Chocolate de Leche y Avellanas Lindt Swiss Classic 100g", "product_type": "Chocolate para Taza", "contenido_total": 100.0, "contenido_unidad_base": "g", "pack_units": 1, "combo": False, "al_peso": False},
        {"commercial_description": "Sixpack Agua San Luis 6x350ml", "product_type": "Agua", "contenido_total": 2100.0, "contenido_unidad_base": "ml", "pack_units": 6, "combo": False, "al_peso": False},
        {"commercial_description": "Twopack Cerveza Mahou Lata 330ml", "product_type": "Cerveza", "contenido_total": 660.0, "contenido_unidad_base": "ml", "pack_units": 2, "combo": False, "al_peso": False},
    ]
    for ti in cases_none:
        res = classify_trade_item(ti, rules)
        assert res is None, f"Debió ser None para {ti['commercial_description']}, pero dio {res}"


def test_validate_comparacion_department_fields_and_overlap(tmp_path: Path):
    import json
    from scripts.matching.validar_comparacion import validate_comparacion_config

    cfg = {
        "semver": "cg-v2.1.0",
        "tipos": [
            {
                "type_id": "test_ok",
                "category_id": "cat",
                "comparison_unit": "kg",
                "allowed_units": ["g"],
                "allowed_departments": ["Alimentos y bebidas"],
                "excluded_departments": ["Mascotas"],
                "size_buckets": [{"bucket_id": "100_200g", "min_val": 100, "max_val": 200}],
            },
            {
                "type_id": "test_overlap",
                "category_id": "cat",
                "comparison_unit": "kg",
                "allowed_units": ["g"],
                "allowed_departments": ["Mascotas"],
                "excluded_departments": ["mascotas"],
                "size_buckets": [{"bucket_id": "100_200g", "min_val": 100, "max_val": 200}],
            },
            {
                "type_id": "test_bad_type",
                "category_id": "cat",
                "comparison_unit": "kg",
                "allowed_units": ["g"],
                "allowed_departments": [""],
                "size_buckets": [{"bucket_id": "100_200g", "min_val": 100, "max_val": 200}],
            },
        ],
    }
    p = tmp_path / "comparacion.json"
    p.write_text(json.dumps(cfg), encoding="utf-8")
    res = validate_comparacion_config(p)
    assert res["valid"] is False
    assert any("solapamiento" in e for e in res["errors"])
    assert any("lista de strings no vacíos" in e for e in res["errors"])


def test_r3_10_outlier_regressions():
    from scripts.matching.equivalentes import classify_trade_item, load_comparison_rules

    rules = load_comparison_rules()

    def _ti(desc: str, cont: float | None, ub: str | None, *, pack_units: int = 1):
        return {
            "commercial_description": desc,
            "product_type": "",
            "combo": False,
            "al_peso": False,
            "pack_units": pack_units,
            "contenido_total": cont,
            "contenido_unidad_base": ub,
        }

    # 1. snacks_papas_chips: Pure de Camote excluded
    assert classify_trade_item(_ti("Puré de Camote Clásico CAMOFIT Bolsa 400g", 400.0, "g"), rules) is None
    # 2. ambientadores: refill/repuesto excluded
    assert classify_trade_item(_ti("Ambientador Aromatizante GLADE Refill Frasco 270ml", 270.0, "ml"), rules) is None
    # 3. galletas_dulces: King Kong excluded
    assert classify_trade_item(_ti("King Kong SAN ROQUE Galletas Rellenas Caja 450g", 450.0, "g"), rules) is None
    # 4. snacks_mascotas: dental/churu/jerky excluded
    assert classify_trade_item(_ti("Snack Dental Pedigree Dentastix 180g", 180.0, "g"), rules) is None
    # 5. limpiador_multiuso: desinfectante not hijacked
    res_desinf = classify_trade_item(_ti("Desinfectante Concentrado Lysol 900ml", 900.0, "ml"), rules)
    assert res_desinf is not None and res_desinf["group_code"].startswith("desinfectante_concentrado:")
    # 6. desodorante: g excluded, dermocosmetica excluded
    assert classify_trade_item(_ti("Desodorante Barra Rexona 50g", 50.0, "g"), rules) is None
    assert classify_trade_item(_ti("Desodorante Roll On Sesderma Dryses 75ml", 75.0, "ml"), rules) is None
    # 7. pasta_dental: therapeutic brands excluded
    assert classify_trade_item(_ti("Pasta Dental Vitis Encías 100ml", 100.0, "ml"), rules) is None
    # 8. te_infusiones: gourmet loose leaf excluded
    assert classify_trade_item(_ti("Té Verde en Hebras Lata Gourmet 50un", None, None, pack_units=50), rules) is None
    # 9. fideos_pasta: protein/multipack excluded
    assert classify_trade_item(_ti("Fideo Spaghetti # 5 Protein BARILLA Caja 400g", 400.0, "g"), rules) is None
    assert classify_trade_item(_ti("Fideo Spaghetti Don Vittorio 500g Pack 3", 500.0, "g", pack_units=3), rules) is None
    # 10. jugos_nectares: prensado en frio & multipack excluded
    assert classify_trade_item(_ti("Jugo Prensado en Frio Naranja 300ml", 300.0, "ml"), rules) is None
    assert classify_trade_item(_ti("Jugo Durazno Pulp Pack 12x145ml", 1740.0, "ml", pack_units=12), rules) is None
