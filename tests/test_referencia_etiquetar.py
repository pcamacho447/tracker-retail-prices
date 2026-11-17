import json
import sys
from pathlib import Path
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.referencia.etiquetar import (
    GUIA_VERSION,
    load_queue,
    labels_path,
    load_labels,
    render_pair,
    render_name,
    parse_contenido,
    ask_pair,
    ask_name,
    append_label,
    main,
)

def test_render_never_shows_hidden_fields():
    item = {
        "item_id": "P0001",
        "rep_of": "P0007",
        "orden": 1,
        "division": "test",
        "zona": "Z5",
        "pareja": "plazavea-cencosud",
        "categoria": "alimentos",
        "pi": 0.0123,
        "a": {
            "retailer": "plazavea",
            "sku_id": "1001",
            "mkt": False,
            "raw_name": "Arroz Costeño 1kg",
            "brand": "Costeño",
            "departamento": "Abarrotes",
            "category_path": "Abarrotes / Arroz",
            "product_url": "https://plazavea.pe/1001",
            "gtin": "07750182003247",
            "gtin_interno": False,
            "measurement_unit": "kg",
        },
        "b": {
            "retailer": "metro",
            "sku_id": "2002",
            "mkt": False,
            "raw_name": "Arroz Costeño 1kg",
            "brand": "Costeño",
            "departamento": "Abarrotes",
            "category_path": "Abarrotes / Arroz",
            "product_url": "https://metro.pe/2002",
            "gtin": "07750182003247",
            "gtin_interno": False,
            "measurement_unit": "kg",
        }
    }
    out = render_pair(item)
    for oculto in ("07750182003247", "Z5", "0.0123", "test", "P0007"):
        assert oculto not in out

def test_render_shows_category_path():
    item = {
        "item_id": "R0001",
        "rep_of": None,
        "orden": 1,
        "division": "test",
        "zona": "Z1",
        "pareja": "metro-wong",
        "categoria": "alimentos",
        "pi": 0.05,
        "a": {
            "retailer": "metro",
            "sku_id": "1",
            "raw_name": "Arroz 1kg",
            "brand": "Costeño",
            "departamento": "Abarrotes",
            "category_path": "/Limpieza/Cuidado de la Ropa/Quitamanchas/",
            "product_url": "https://metro.pe/1",
        },
        "b": {
            "retailer": "wong",
            "sku_id": "2",
            "raw_name": "Arroz 1kg",
            "brand": "Costeño",
            "departamento": "Abarrotes",
            "category_path": "/Abarrotes/Arroz/",
            "product_url": "https://wong.pe/2",
        },
    }
    rendered = render_pair(item)
    assert "Cat:    /Abarrotes/Arroz/" in rendered
    assert "/Limpieza/Cuidado" in rendered
    assert "alimentos" not in rendered

def test_non_match_and_uncertain_require_attribute():
    # En v2, 'n' luego '2' devuelve NON_MATCH / variante; 's' devuelve MATCH
    inputs = iter(["n", "", "9", "2"])
    res = ask_pair(lambda prompt: next(inputs))
    assert res is not None
    assert res["etiqueta"] == "NON_MATCH"
    assert res["atributo"] == "variante"

    inputs_m = iter(["s"])
    res_m = ask_pair(lambda prompt: next(inputs_m))
    assert res_m is not None
    assert res_m["etiqueta"] == "MATCH"
    assert res_m["atributo"] is None

def test_only_in_each_side():
    from scripts.referencia.etiquetar import only_in_each_side
    izq, der = only_in_each_side("Mascarilla Nutritiva  FRUCTIS Hair Food de Palta Frasco 350ml",
                                 "Mascarilla Fructis Hair Food Coco Reparación 350 ml")
    assert izq == ["nutritiva", "palta", "frasco"] and der == ["coco", "reparacion"]

def test_only_in_each_side_ignores_spacing_and_decimals():
    from scripts.referencia.etiquetar import only_in_each_side
    assert only_in_each_side("Gaseosa 1,5L", "Gaseosa 1.5 l") == ([], [])

def test_ask_pair_yes():
    inputs = iter(["s"])
    res = ask_pair(lambda prompt: next(inputs))
    assert res is not None
    assert res["etiqueta"] == "MATCH"
    assert res["atributo"] is None
    assert res["version_guia"] == "2"

def test_ask_pair_no_with_reason():
    inputs = iter(["n", "2"])
    res = ask_pair(lambda prompt: next(inputs))
    assert res is not None
    assert res["etiqueta"] == "NON_MATCH"
    assert res["atributo"] == "variante"

    inputs2 = iter(["n", "", "9", "4"])
    res2 = ask_pair(lambda prompt: next(inputs2))
    assert res2 is not None
    assert res2["etiqueta"] == "NON_MATCH"
    assert res2["atributo"] == "pack"

def test_ask_pair_uncertain_with_missing_data():
    inputs = iter(["?", "5"])
    res = ask_pair(lambda prompt: next(inputs))
    assert res is not None
    assert res["etiqueta"] == "UNCERTAIN"
    assert res["atributo"] == "presentacion"

def test_ask_pair_back_from_reason():
    inputs = iter(["n", "v", "s"])
    res = ask_pair(lambda prompt: next(inputs))
    assert res is not None
    assert res["etiqueta"] == "MATCH"

def test_old_letters_are_rejected():
    inputs = iter(["m", "k", "s"])
    res = ask_pair(lambda prompt: next(inputs))
    assert res is not None
    assert res["etiqueta"] == "MATCH"

def test_describe_pair_label():
    from scripts.referencia.etiquetar import describe_pair_label
    assert describe_pair_label({"etiqueta": "NON_MATCH", "atributo": "variante"}) == \
        "✔ Guardado: NO es el mismo artículo — cambia la variante."
    assert describe_pair_label({"etiqueta": "MATCH", "atributo": None}) == \
        "✔ Guardado: SÍ es el mismo artículo."

def test_render_pair_shows_only_in_each_side():
    item = {
        "item_id": "R0001",
        "a": {"retailer": "metro", "raw_name": "Arroz Costeño Palta 1kg", "brand": "Costeño", "departamento": "Abarrotes", "category_path": "Cat", "product_url": "url"},
        "b": {"retailer": "wong", "raw_name": "Arroz Costeño Coco 1kg", "brand": "Costeño", "departamento": "Abarrotes", "category_path": "Cat", "product_url": "url"}
    }
    rendered = render_pair(item)
    assert "Solo en la izquierda:" in rendered
    assert "Solo en la derecha:" in rendered
    assert "palta" in rendered
    assert "coco" in rendered

def test_pilot_labels_go_to_pilot_file(tmp_path):
    p_pilot = labels_path(tmp_path, "pares", piloto=True)
    p_ref = labels_path(tmp_path, "pares", piloto=False)
    assert p_pilot == tmp_path / "etiquetas_piloto_pares.jsonl"
    assert p_ref == tmp_path / "etiquetas_pares.jsonl"

def test_render_odd_characters():
    item = {
        "item_id": "P0001",
        "a": {
            "retailer": "plazavea",
            "sku_id": "1",
            "raw_name": "Nombre con espacio\xa0y caracter\u202fespecial " + "x" * 300,
            "brand": "Marca",
            "departamento": "Abarrotes",
            "category_path": "Cat",
            "product_url": "http://example.com",
        },
        "b": {
            "retailer": "metro",
            "sku_id": "2",
            "raw_name": "Normal",
            "brand": "Marca",
            "departamento": "Abarrotes",
            "category_path": "Cat",
            "product_url": "http://example.com",
        }
    }
    out = render_pair(item, width=100)
    assert len(out) > 0

def test_parse_contenido():
    assert parse_contenido("1,5 l") == (1.5, "l")
    assert parse_contenido("390 g") == (390.0, "g")
    assert parse_contenido("1.5L") == (1.5, "l")
    assert parse_contenido("21ml") == (21.0, "ml")
    assert parse_contenido("-") is None
    with pytest.raises(ValueError):
        parse_contenido("mucho")

def test_resume_after_quit(tmp_path):
    p = tmp_path / "etiquetas.jsonl"
    append_label(p, {"item_id": "P0001", "etiqueta": "MATCH"})
    labels = load_labels(p)
    assert "P0001" in labels

def test_undo_across_sessions(tmp_path):
    p = tmp_path / "etiquetas.jsonl"
    append_label(p, {"item_id": "P0001", "etiqueta": "MATCH"})
    append_label(p, {"item_id": "P0001", "anulada": True})
    labels = load_labels(p)
    assert "P0001" not in labels

def test_double_undo_removes_two_labels(tmp_path):
    p = tmp_path / "etiquetas.jsonl"
    append_label(p, {"item_id": "P0001", "etiqueta": "MATCH"})
    append_label(p, {"item_id": "P0002", "etiqueta": "MATCH"})
    append_label(p, {"item_id": "P0003", "etiqueta": "MATCH"})
    append_label(p, {"item_id": "P0003", "anulada": True})
    append_label(p, {"item_id": "P0002", "anulada": True})
    labels = load_labels(p)
    assert set(labels.keys()) == {"P0001"}

def test_interrupt_mid_name_writes_nothing(tmp_path):
    calls = []
    def mock_input(p):
        calls.append(p)
        if len(calls) == 3:
            raise KeyboardInterrupt()
        return "val"
    res = ask_name(mock_input, brand="Marca")
    assert res is None

def test_no_defaults_in_name_fields():
    # una respuesta vacía en contenido vuelve a preguntar; '-' es explícito
    inputs = iter(["=", "", "390 g", "1", "-", "-", "n", ""])
    res = ask_name(lambda p: next(inputs), brand="Gloria")
    assert res is not None
    assert res["marca"] == "Gloria"
    assert res["contenido_valor"] == 390.0
    assert res["contenido_unidad"] == "g"
    assert res["pack"] == 1
    assert res["piezas"] is None
    assert res["presentacion"] is None
    assert res["combo"] is False
