import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.referencia.etiquetar import (
    GUIA_VERSION,
    LIMA_TZ,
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
    assert res["version_guia"] == GUIA_VERSION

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
    assert p_pilot == tmp_path / "etiquetas_piloto3_pares.jsonl"
    assert p_ref == tmp_path / "etiquetas_pares.jsonl"

def test_pilot_round2_files(tmp_path):
    # con --piloto las etiquetas van a etiquetas_piloto2_*.jsonl; etiquetas_piloto_*.jsonl (ronda 1) no cambian
    p_p2 = labels_path(tmp_path, "pares", piloto=True, ronda=2)
    p_n2 = labels_path(tmp_path, "nombres", piloto=True, ronda=2)
    assert p_p2 == tmp_path / "etiquetas_piloto2_pares.jsonl"
    assert p_n2 == tmp_path / "etiquetas_piloto2_nombres.jsonl"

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

def test_parse_contenido_v2():
    assert parse_contenido("5 LB") == (5.0, "lb")
    assert parse_contenido("12oz") == (12.0, "oz")
    assert parse_contenido("1,5 Litros") == (1.5, "l")
    assert parse_contenido("500 grs") == (500.0, "g")
    assert parse_contenido("-") is None
    with pytest.raises(ValueError):
        parse_contenido("mucho")

def test_name_tea_total():
    # entradas para "Té Negro Pack 100 Und 120 g": n, 1, 100, "120 g", t, =, "", ""
    # -> unidades 100, contenido (120.0, "g"), contenido_es "total"
    from scripts.referencia.etiquetar import ask_name
    inputs = iter(["n", "1", "100", "120 g", "t", "=", "", ""])
    res = ask_name(lambda prompt: next(inputs), brand="HUERTO DEL EDÉN")
    assert res is not None
    assert res["unidades"] == 100
    assert res["contenido_valor"] == 120.0
    assert res["contenido_unidad"] == "g"
    assert res["contenido_es"] == "total"
    assert res["version_guia"] == GUIA_VERSION

def test_name_single_unit_skips_question_5():
    # n, 1, 1, "500 g", =, "", "" -> contenido_es "unidad" sin preguntar
    from scripts.referencia.etiquetar import ask_name
    inputs = iter(["n", "1", "1", "500 g", "=", "", ""])
    res = ask_name(lambda prompt: next(inputs), brand="Costeño")
    assert res is not None
    assert res["unidades"] == 1
    assert res["contenido_valor"] == 500.0
    assert res["contenido_unidad"] == "g"
    assert res["contenido_es"] == "unidad"

def test_name_count_without_weight():
    # "Mini Alfajores Caja 40un": n, 1, 40, -, =, "", "" -> unidades 40, contenido None, contenido_es None
    from scripts.referencia.etiquetar import ask_name
    inputs = iter(["n", "1", "40", "-", "=", "", ""])
    res = ask_name(lambda prompt: next(inputs), brand="Dulces")
    assert res is not None
    assert res["unidades"] == 40
    assert res["contenido_valor"] is None
    assert res["contenido_es"] is None

def test_name_al_peso_skips_units_and_weight():
    # n, 2, =, "", "" -> al_peso True, unidades None, contenido None
    from scripts.referencia.etiquetar import ask_name
    inputs = iter(["n", "2", "=", "", ""])
    res = ask_name(lambda prompt: next(inputs), brand=None)
    assert res is not None
    assert res["al_peso"] is True
    assert res["unidades"] is None
    assert res["contenido_valor"] is None

def test_name_combo_only_asks_brand():
    # s, =, "", "" -> combo True y todo lo demás None salvo marca
    from scripts.referencia.etiquetar import ask_name
    inputs = iter(["s", "=", "", ""])
    res = ask_name(lambda prompt: next(inputs), brand="ULTIMATE NUTRITION")
    assert res is not None
    assert res["combo"] is True
    assert res["al_peso"] is None
    assert res["unidades"] is None
    assert res["contenido_valor"] is None
    assert res["marca"] == "ULTIMATE NUTRITION"

def test_name_redo_writes_nothing(tmp_path):
    # en el resumen "r", luego otra vez el flujo completo y Enter: el archivo tiene una sola línea, con lo segundo
    from scripts.referencia.etiquetar import ask_name
    inputs = iter([
        "s", "=", "", "r",
        "n", "1", "1", "500 g", "=", "", ""
    ])
    res = ask_name(lambda prompt: next(inputs), brand="Costeño")
    assert res is not None
    assert res["combo"] is False
    assert res["unidades"] == 1
    assert res["contenido_valor"] == 500.0

def test_name_no_defaults():
    # Enter vacío en la pregunta 3 vuelve a preguntar
    from scripts.referencia.etiquetar import ask_name
    inputs = iter(["n", "1", "", "1", "500 g", "=", "", ""])
    res = ask_name(lambda prompt: next(inputs), brand="Costeño")
    assert res is not None
    assert res["unidades"] == 1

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
    inputs = iter(["n", "1", "1", "", "390 g", "=", "", ""])
    res = ask_name(lambda p: next(inputs), brand="Gloria")
    assert res is not None
    assert res["marca"] == "Gloria"
    assert res["contenido_valor"] == 390.0
    assert res["contenido_unidad"] == "g"
    assert res["unidades"] == 1
    assert res["contenido_es"] == "unidad"
    assert res["combo"] is False

def test_palabras_a_confirmar_quita_neutras_y_marca():
    from scripts.referencia.etiquetar import palabras_a_confirmar
    item_mora = {
        "a": {"raw_name": "Yogurt Laive Mora 1 kg", "brand": "Laive"},
        "b": {"raw_name": "Yogurt Laive Fresa 1 kg", "brand": "Laive"}
    }
    assert palabras_a_confirmar(item_mora) == ["mora", "fresa"]

    item_frasco = {
        "a": {"raw_name": "Mermelada Frasco 370ml", "brand": "Gloria"},
        "b": {"raw_name": "Mermelada 370 ml", "brand": "Gloria"}
    }
    assert palabras_a_confirmar(item_frasco) == []

    item_elvive = {
        "a": {"raw_name": "Shampoo ELVIVE Glycolic 370ml", "brand": "ELVIVE"},
        "b": {"raw_name": "Shampoo Glycolic Envase 370 mL", "brand": "L'Oreal"}
    }
    assert palabras_a_confirmar(item_elvive) == []

    item_denti = {
        "a": {"raw_name": "Dentitoy Bolsa 4 unid Pack x 3", "brand": "Dentitoy"},
        "b": {"raw_name": "Dentitoy 4un", "brand": "Dentitoy"}
    }
    res_denti = palabras_a_confirmar(item_denti)
    assert "pack" in res_denti
    assert "3" in res_denti

def test_parse_razones():
    from scripts.referencia.etiquetar import parse_razones
    assert parse_razones("2 3") == ["variante", "contenido"]
    assert parse_razones("3,2") == ["variante", "contenido"]
    assert parse_razones("2 2") == ["variante"]
    assert parse_razones("8") is None
    assert parse_razones("2a") is None
    assert parse_razones("") is None

def test_ask_pair_segunda_pregunta_confirma():
    inputs = iter(["s", "fresa"])
    res = ask_pair(lambda p: next(inputs), palabras=["mora", "fresa"])
    assert res is not None
    assert res["etiqueta"] == "MATCH"
    assert res["confirmacion"] == "escrita"
    assert res["palabras_revisadas"] == ["mora", "fresa"]
    assert res["palabras_escritas"] == ["fresa"]
    assert res["atributos"] == []

def test_ask_pair_segunda_pregunta_corrige():
    inputs = iter(["s", "n", "2"])
    res = ask_pair(lambda p: next(inputs), palabras=["mora", "fresa"])
    assert res is not None
    assert res["etiqueta"] == "NON_MATCH"
    assert res["atributo"] == "variante"
    assert res["atributos"] == ["variante"]
    assert res["confirmacion"] == "alguna"
    assert res["palabras_revisadas"] == ["mora", "fresa"]

def test_ask_pair_sin_palabras_no_pregunta():
    inputs = iter(["s"])
    res = ask_pair(lambda p: next(inputs), palabras=[])
    assert res is not None
    assert res["etiqueta"] == "MATCH"
    assert res["palabras_revisadas"] is None
    assert res["confirmacion"] is None
    assert res["atributos"] == []

def test_ask_pair_varios_motivos():
    inputs = iter(["n", "3 2"])
    res = ask_pair(lambda p: next(inputs), palabras=[])
    assert res is not None
    assert res["etiqueta"] == "NON_MATCH"
    assert res["atributo"] == "variante"
    assert res["atributos"] == ["variante", "contenido"]

def test_ask_pair_segunda_pregunta_invalida_y_volver():
    inputs = iter(["s", "s", "v", "n", "4"])
    res = ask_pair(lambda p: next(inputs), palabras=["mora", "fresa"])
    assert res is not None
    assert res["etiqueta"] == "NON_MATCH"
    assert res["atributo"] == "pack"
    assert res["atributos"] == ["pack"]

def test_describe_pair_label_varios_motivos():
    from scripts.referencia.etiquetar import describe_pair_label
    rec1 = {"etiqueta": "NON_MATCH", "atributos": ["variante", "contenido"]}
    assert describe_pair_label(rec1) == "✔ Guardado: NO es el mismo artículo — cambia la variante y el peso o volumen."

    rec2 = {"etiqueta": "UNCERTAIN", "atributos": ["variante", "contenido", "presentacion"]}
    assert describe_pair_label(rec2) == "✔ Guardado: NO DECIDIDO — falta confirmar la variante, el peso o volumen y el envase."

def test_render_name_sin_url():
    item = {
        "item_id": "N0001",
        "producto": {
            "retailer": "tottus",
            "raw_name": "Arroz 5 kg",
            "brand": "Tottus",
            "departamento": "Abarrotes",
            "category_path": "Arroz",
            "product_url": "https://tottus.com.pe/p/123",
        }
    }
    rendered = render_name(item)
    assert "URL:" not in rendered
    assert "https://tottus.com.pe/p/123" not in rendered

def test_render_pair_sin_url():
    pair_item = {
        "item_id": "P0001",
        "a": {"retailer": "tottus", "raw_name": "Arroz 5 kg", "product_url": "https://ejemplo.pe/x-123"},
        "b": {"retailer": "metro", "raw_name": "Arroz 5 kg", "product_url": "https://ejemplo.pe/x-456"},
    }
    rendered = render_pair(pair_item)
    assert "http" not in rendered
    assert "URL:" not in rendered

def test_ask_pair_l_muestra_enlaces_y_marca_vio_links(capsys):
    links = ("https://tienda1.pe/p1", "https://tienda2.pe/p2")
    inputs = iter(["l", "s"])
    res = ask_pair(lambda p: next(inputs), links=links)
    captured = capsys.readouterr().out
    assert res is not None
    assert res["etiqueta"] == "MATCH"
    assert res["vio_links"] is True
    assert "https://tienda1.pe/p1" in captured
    assert "https://tienda2.pe/p2" in captured
    assert "no decidas por el precio" in captured

    inputs2 = iter(["s"])
    res2 = ask_pair(lambda p: next(inputs2), links=links)
    assert res2 is not None
    assert res2["vio_links"] is False

def test_palabras_por_lado_envase_distinto():
    from scripts.referencia.etiquetar import palabras_por_lado
    it1 = {
        "a": {"raw_name": "Bebida de Mango Botella 1 L", "brand": "GLORIA"},
        "b": {"raw_name": "Bebida de Mango Gloria Caja 1L", "brand": "Gloria"},
    }
    assert palabras_por_lado(it1) == (["botella"], ["caja"])

    it2 = {
        "a": {"raw_name": "Shampoo Elvive Frasco 370ml", "brand": "Elvive"},
        "b": {"raw_name": "Shampoo Elvive Envase 370 ml", "brand": "Elvive"},
    }
    assert palabras_por_lado(it2) == ([], [])

    it3 = {
        "a": {"raw_name": "Agua Botella 625 ml", "brand": "San Luis"},
        "b": {"raw_name": "Agua Frasco 625 ml", "brand": "San Luis"},
    }
    assert palabras_por_lado(it3) == ([], [])

    it4 = {
        "a": {"raw_name": "Powerade Multifrutas Botella 600ml", "brand": "Powerade"},
        "b": {"raw_name": "Powerade Sabor a Mora Botella 600ml", "brand": "Powerade"},
    }
    assert palabras_por_lado(it4) == (["multifrutas"], ["mora"])

def test_palabras_para_escribir():
    from scripts.referencia.etiquetar import palabras_para_escribir
    assert palabras_para_escribir(["fresa"], ["naranja"]) == ["fresa", "naranja"]
    assert palabras_para_escribir(["shampoo"], ["acondicionador", "milenaria"]) == ["shampoo", "acondicionador"]
    assert palabras_para_escribir(["fresco", "despertar"], ["frescura", "lavanda"]) == ["despertar", "lavanda"]
    assert palabras_para_escribir(["gatos", "pavo"], ["gato", "adulto", "megamix"]) == ["pavo", "megamix"]
    assert palabras_para_escribir(["aromatizante", "refill"], ["twopack", "repuesto"]) == ["aromatizante", "twopack"]
    assert palabras_para_escribir(["molido", "3.5"], []) == ["3.5"]
    assert palabras_para_escribir([], ["hojas"]) == ["hojas"]
    assert palabras_para_escribir(["gatos"], ["gato"]) == ["gatos", "gato"]

def test_segunda_pregunta_exige_palabras(capsys):
    inputs = iter(["s", "igual", "mora", "MORA multifrutas"])
    res = ask_pair(lambda p: next(inputs), palabras_izq=["multifrutas"], palabras_der=["mora"])
    captured = capsys.readouterr().out
    assert res is not None
    assert res["etiqueta"] == "MATCH"
    assert res["confirmacion"] == "escrita"
    assert res["palabras_escritas"] == ["multifrutas", "mora"]
    assert "Si ninguna cambia, escribe: multifrutas mora" in captured
    assert captured.count("Para decir que es el mismo, escribe: multifrutas mora. Si alguna cambia el artículo, responde n; si no sabes, ?.") == 2

    inputs2 = iter(["s", "n", "2"])
    res2 = ask_pair(lambda p: next(inputs2), palabras_izq=["multifrutas"], palabras_der=["mora"])
    assert res2 is not None
    assert res2["etiqueta"] == "NON_MATCH"
    assert res2["confirmacion"] == "alguna"

    inputs3 = iter(["s", "?", "2"])
    res3 = ask_pair(lambda p: next(inputs3), palabras_izq=["multifrutas"], palabras_der=["mora"])
    assert res3 is not None
    assert res3["etiqueta"] == "UNCERTAIN"
    assert res3["confirmacion"] == "duda"

    inputs4 = iter(["s", "v", "n", "2"])
    res4 = ask_pair(lambda p: next(inputs4), palabras_izq=["multifrutas"], palabras_der=["mora"])
    assert res4 is not None
    assert res4["etiqueta"] == "NON_MATCH"
    assert res4["confirmacion"] is None

def test_segunda_pregunta_acepta_tildes():
    inputs = iter(["s", "Jazmín  jasmine"])
    res = ask_pair(lambda p: next(inputs), palabras_izq=["jazmin"], palabras_der=["jasmine"])
    assert res is not None
    assert res["etiqueta"] == "MATCH"
    assert res["confirmacion"] == "escrita"

def test_respuestas_seguidas(tmp_path):
    from scripts.referencia.etiquetar import respuestas_seguidas
    fx = tmp_path / "fixtures"
    fx.mkdir()
    base_t = datetime(2026, 11, 18, 10, 0, tzinfo=LIMA_TZ)

    lines1 = [
        json.dumps({"item_id": f"R{i:04d}", "ts": (base_t + timedelta(minutes=i)).isoformat()})
        for i in range(50)
    ]
    (fx / "etiquetas_pares.jsonl").write_text("\n".join(lines1) + "\n")
    ultimo1 = base_t + timedelta(minutes=49)

    c, u = respuestas_seguidas(fx, ultimo1 + timedelta(minutes=5))
    assert c == 50
    assert u == ultimo1

    c2, u2 = respuestas_seguidas(fx, ultimo1 + timedelta(minutes=30))
    assert c2 == 0
    assert u2 == ultimo1

    t_after_pause = ultimo1 + timedelta(minutes=40)
    lines2 = [
        json.dumps({"item_id": f"R{i:04d}", "ts": (t_after_pause + timedelta(minutes=i)).isoformat()})
        for i in range(20)
    ]
    ultimo2 = t_after_pause + timedelta(minutes=19)
    (fx / "etiquetas_pares_revision.jsonl").write_text("\n".join(lines2) + "\n")

    c3, u3 = respuestas_seguidas(fx, ultimo2 + timedelta(minutes=5))
    assert c3 == 20
    assert u3 == ultimo2

    (fx / "etiquetas_pares_tercera.jsonl").write_text(
        json.dumps({"item_id": "R9999", "ts": ultimo2.isoformat()}) + "\n" +
        json.dumps({"item_id": "R8888", "anulada": True, "ts": (ultimo2 + timedelta(minutes=1)).isoformat()}) + "\n"
    )
    c4, u4 = respuestas_seguidas(fx, ultimo2 + timedelta(minutes=5))
    assert c4 == 20
    assert u4 == ultimo2

def test_pausa_obligatoria(tmp_path, monkeypatch, capsys):
    import scripts.referencia.etiquetar as eq
    fx = tmp_path / "fixtures"
    fx.mkdir()
    items = [
        {"item_id": f"R000{i}", "orden": i, "a": {"retailer": "tottus", "raw_name": f"Item {i}", "brand": "B"}, "b": {"retailer": "metro", "raw_name": f"Item {i}", "brand": "B"}}
        for i in range(1, 4)
    ]
    (fx / "pares_entrenamiento.jsonl").write_text("\n".join(json.dumps(it) for it in items) + "\n")

    base_t = datetime(2026, 11, 18, 10, 0, tzinfo=LIMA_TZ)
    lines = [
        json.dumps({"item_id": f"REV{i:04d}", "ts": (base_t + timedelta(minutes=i)).isoformat()})
        for i in range(49)
    ]
    (fx / "etiquetas_pares_revision.jsonl").write_text("\n".join(lines) + "\n")

    current_time = base_t + timedelta(minutes=49)
    monkeypatch.setattr(eq, "ahora", lambda: current_time)
    inputs = iter(["s", "s"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    rc = eq.main(["pares", "--fixtures", str(fx)])
    assert rc == 0
    captured = capsys.readouterr().out
    assert "Ya respondiste 50 seguidas" in captured
    assert "Puedes seguir desde las" in captured
    labels = eq.load_labels(fx / "etiquetas_pares.jsonl")
    assert len(labels) == 1

    rc2 = eq.main(["pares", "--fixtures", str(fx)])
    assert rc2 == 0
    captured2 = capsys.readouterr().out
    assert "Ya respondiste 50 seguidas" in captured2
    assert len(eq.load_labels(fx / "etiquetas_pares.jsonl")) == 1

    current_time = current_time + timedelta(minutes=31)
    monkeypatch.setattr("builtins.input", lambda prompt="": "q")
    rc3 = eq.main(["pares", "--fixtures", str(fx)])
    assert rc3 == 0
    captured3 = capsys.readouterr().out
    assert "Ya respondiste 50 seguidas" not in captured3
    assert "Pares 2/3" in captured3

def test_numero_en_nombre():
    from scripts.referencia.etiquetar import numero_en_nombre
    assert not numero_en_nombre(450, "Mini Alfajores Caja 40un")
    assert numero_en_nombre(40, "Mini Alfajores Caja 40un")
    assert numero_en_nombre(1.5, "Agua 1,5 L")
    assert numero_en_nombre(1.1, "WHEY PRO 1.1 kg / 1.1 Kilos")
    assert numero_en_nombre(110, "Jabón Pack 3x110g")

def test_envase_en_nombre():
    from scripts.referencia.etiquetar import envase_en_nombre
    assert not envase_en_nombre("flexible", "Tallarin Espiga de Oro 500g")
    assert envase_en_nombre("caja", "Jabón de Tocador Karité Caja 6 Und")
    assert envase_en_nombre("rigido", "Rehidratante Sporade Pet 1.5L")
    assert envase_en_nombre("flexible", "Café Doypack 80 g")

def test_ask_name_rechaza_peso_fuera_del_texto():
    nombre = "Mini Alfajores LA FLORENCIA Caja 40un"
    inputs = iter(["n", "1", "40", "450 g", "-", "=", "", ""])
    res = ask_name(lambda p: next(inputs), brand="LA FLORENCIA", nombre=nombre)
    assert res is not None
    assert res["contenido_valor"] is None

def test_piloto_cerrado(tmp_path):
    fx = tmp_path / "fixtures"
    fx.mkdir()
    for r in (1, 2, 3, 4):
        rc_p = main(["pares", "--piloto", "--ronda", str(r), "--fixtures", str(fx)])
        assert rc_p == 1
        rc_n = main(["nombres", "--piloto", "--ronda", str(r), "--fixtures", str(fx)])
        assert rc_n == 1
    assert main(["nombres", "--piloto", "--fixtures", str(fx)]) == 1
    assert list(fx.iterdir()) == []

def test_ask_name_sin_envase():
    nombre = "Agua sin Gas SAN LUIS Botella 750ml Paquete 6un"
    prompts_shown = []
    inputs = iter(["n", "1", "6", "750 ml", "c", "=", "", ""])
    def mock_input(p):
        prompts_shown.append(p)
        return next(inputs)
    res = ask_name(mock_input, brand="SAN LUIS", nombre=nombre)
    assert res is not None
    assert "presentacion" not in res
    assert "forzado" not in res
    assert not any("envase" in p.lower() for p in prompts_shown)

def test_ask_name_rechaza_exclamacion():
    nombre = "Tallarin Espiga de Oro 500g"
    inputs = iter(["n", "1", "1", "450 g!", "500 g", "=", "", ""])
    res = ask_name(lambda p: next(inputs), brand="Espiga de Oro", nombre=nombre)
    assert res is not None
    assert res["contenido_valor"] == 500.0

def test_unidades_en_nombre():
    from scripts.referencia.etiquetar import unidades_en_nombre
    assert not unidades_en_nombre(9, "Chocolate Cacaosuyo Piura Nibs 50 % Tableta 70 g")
    assert unidades_en_nombre(1, "Chocolate Cacaosuyo Piura Nibs 50 % Tableta 70 g")
    assert unidades_en_nombre(40, "Mini Alfajores Caja 40un")
    assert unidades_en_nombre(3, "Jabón Pack 3x110g")
    assert unidades_en_nombre(6, "Jabon Camay Clasico Six Pack")
    assert unidades_en_nombre(2, "Twopack Whisky ... 750ml")
    assert not unidades_en_nombre(2, "Vino Tinto 750ml")

def test_ask_name_rechaza_unidades_fuera_del_texto():
    nombre = "Chocolate Cacaosuyo Piura Nibs 50 % Tableta 70 g"
    inputs = iter(["n", "1", "9", "1", "70 g", "=", "", ""])
    res = ask_name(lambda p: next(inputs), brand="Cacaosuyo", nombre=nombre)
    assert res is not None
    assert res["unidades"] == 1
