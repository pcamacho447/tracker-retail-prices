import json
import sys
from datetime import date
from pathlib import Path
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.referencia.evaluar import (
    decide_v0,
    fit_fs,
    evaluate,
    pilot_report,
    write_report,
    main,
)
from scripts.referencia.muestreo import main as muestreo_main
from tests.referencia_helpers import write_day

@pytest.fixture
def populated_fixtures(tmp_path):
    rows = []
    for i in range(100):
        rows.append({"retailer": "plazavea", "sku_id": f"p_{i}", "raw_name": f"Arroz {i} 1kg", "brand": f"Marca_{i}", "departamento": "Abarrotes", "gtin": f"77500000{i:05d}", "gtin_interno": False})
        rows.append({"retailer": "metro", "sku_id": f"m_{i}", "raw_name": f"Arroz {i} 1kg", "brand": f"Marca_{i}", "departamento": "Abarrotes", "gtin": f"77500000{i:05d}", "gtin_interno": False})
    write_day(tmp_path, date(2026, 11, 15), rows)

    out = tmp_path / "fixtures"
    muestreo_main(["--dt", "2026-11-15", "--repo", str(tmp_path), "--out", str(out)])
    return out

def test_decide_v0():
    assert decide_v0({"zona": "Z1", "comparte_codigo": True, "g_marca": "e", "g_contenido": "e", "g_pack": "e", "g_envase": "e"}) == "N1"
    assert decide_v0({"zona": "Z3", "comparte_codigo": False, "g_marca": "e", "g_contenido": "e", "g_pack": "e", "g_envase": "e"}) == "N2"
    assert decide_v0({"zona": "Z5", "comparte_codigo": False, "g_marca": "e", "g_contenido": "c", "g_pack": "e", "g_envase": "e"}) == "veto"
    assert decide_v0({"zona": "Z4", "comparte_codigo": False, "g_marca": "e", "g_contenido": "e", "g_pack": "e", "g_envase": "e"}) == "abstencion"
    assert decide_v0({"zona": "Z6", "comparte_codigo": False, "g_marca": "u", "g_contenido": "u", "g_pack": "u", "g_envase": "u"}) == "no_match"

def test_end_to_end_small_sample_is_insufficient(populated_fixtures):
    fixtures = populated_fixtures
    p_train = fixtures / "pares_entrenamiento.jsonl"
    labels_file = fixtures / "etiquetas_pares.jsonl"
    labels_file.write_text("")
    with p_train.open() as f:
        for line in f:
            item = json.loads(line)
            labels_file.open("a").write(json.dumps({"item_id": item["item_id"], "etiqueta": "MATCH", "atributo": None}) + "\n")

    res = evaluate(fixtures, "entrenamiento")
    assert res["A2"]["dictamen"] == "EVIDENCIA INSUFICIENTE"

def test_pilot_report_round2_names_schema(tmp_path):
    # pilot_report(ronda=2) con registros guía 2: desconocidos por campo, combo y al_peso; sin claves de precisión
    fx = tmp_path / "fixtures"
    fx.mkdir()
    pares_piloto = [
        {"item_id": "P0001", "zona": "Z1", "pareja": "metro-wong"},
    ]
    with (fx / "pares_piloto.jsonl").open("w") as f:
        for p in pares_piloto:
            f.write(json.dumps(p) + "\n")

    etq_pares = [
        {"item_id": "P0001", "etiqueta": "MATCH", "atributo": None, "segundos": 10.0, "version_guia": "2"},
    ]
    with (fx / "etiquetas_piloto2_pares.jsonl").open("w") as f:
        for p in etq_pares:
            f.write(json.dumps(p) + "\n")

    etq_nombres = [
        {
            "item_id": "N001", "combo": False, "al_peso": False, "unidades": 1,
            "contenido_valor": 100.0, "contenido_unidad": "g", "contenido_es": "unidad",
            "marca": "Costeño", "presentacion": "flexible", "segundos": 20.0, "version_guia": "2"
        },
        {
            "item_id": "N002", "combo": True, "al_peso": None, "unidades": None,
            "contenido_valor": None, "contenido_unidad": None, "contenido_es": None,
            "marca": "Brand", "presentacion": None, "segundos": 15.0, "version_guia": "2"
        },
        {
            "item_id": "N003", "combo": False, "al_peso": True, "unidades": None,
            "contenido_valor": None, "contenido_unidad": None, "contenido_es": None,
            "marca": None, "presentacion": "otro", "segundos": 12.0, "version_guia": "2"
        },
    ]
    with (fx / "etiquetas_piloto2_nombres.jsonl").open("w") as f:
        for n in etq_nombres:
            f.write(json.dumps(n) + "\n")

    import hashlib
    sello = {"archivos": {"pares_piloto.jsonl": hashlib.sha256((fx / "pares_piloto.jsonl").read_bytes()).hexdigest()}}
    with (fx / "sello.json").open("w") as f:
        json.dump(sello, f)

    rep = pilot_report(fx, ronda=2)
    assert rep["ronda"] == 2
    assert "desconocidos_por_campo" in rep
    assert rep["conteo_combo"] == 1
    assert rep["conteo_al_peso"] == 1
    for forbidden in ("precision", "recall", "auc", "dictamen"):
        assert forbidden not in rep

def test_pilot_report_round3_names_only(tmp_path):
    # sin etiquetas de pares en ronda 3: informe sin error, con "no se repitieron"; forzado por campo; sin claves de precisión
    fx = tmp_path / "fixtures"
    fx.mkdir()
    etq_nombres = [
        {
            "item_id": "N001", "combo": False, "al_peso": False, "unidades": 1,
            "contenido_valor": 100.0, "contenido_unidad": "g", "contenido_es": "unidad",
            "marca": "Costeño", "presentacion": "flexible", "segundos": 20.0,
            "forzado": ["presentacion"], "version_guia": "3"
        },
    ]
    with (fx / "etiquetas_piloto3_nombres.jsonl").open("w") as f:
        for n in etq_nombres:
            f.write(json.dumps(n) + "\n")

    with (fx / "sello.json").open("w") as f:
        json.dump({"archivos": {}}, f)

    rep = pilot_report(fx, ronda=3)
    assert rep["ronda"] == 3
    assert "no se repitieron" in rep.get("pares", "")
    assert "forzado" in rep
    assert rep["forzado"].get("presentacion") == 1
    for forbidden in ("precision", "recall", "auc", "dictamen"):
        assert forbidden not in rep

def test_pilot_report_acepta_registro_guia4(tmp_path):
    fx = tmp_path / "fixtures"
    fx.mkdir()
    etq_nombres = [
        {
            "item_id": "N001", "combo": False, "al_peso": False, "unidades": 1,
            "contenido_valor": 100.0, "contenido_unidad": "g", "contenido_es": "unidad",
            "marca": "Costeño", "segundos": 20.0, "version_guia": "4"
        },
    ]
    with (fx / "etiquetas_piloto4_nombres.jsonl").open("w") as f:
        for n in etq_nombres:
            f.write(json.dumps(n) + "\n")

    with (fx / "sello.json").open("w") as f:
        json.dump({"archivos": {}}, f)

    rep = pilot_report(fx, ronda=4)
    assert rep["ronda"] == 4
    assert "presentacion" not in rep["desconocidos_por_campo"]

def test_pilot_report_has_breakdowns(tmp_path):
    # claves por_zona, por_pareja, desconocidos_por_campo, segundos.media y una proyección con tope de 180 s;
    # sigue sin claves de precisión, recall, AUC ni dictamen
    fx = tmp_path / "fixtures"
    fx.mkdir()
    # Escribir fixtures mínimos válidos
    pares_piloto = [
        {"item_id": "P0001", "zona": "Z1", "pareja": "metro-wong"},
        {"item_id": "P0002", "zona": "Z2", "pareja": "plazavea-cencosud"},
    ]
    with (fx / "pares_piloto.jsonl").open("w") as f:
        for p in pares_piloto:
            f.write(json.dumps(p) + "\n")

    etq_pares = [
        {"item_id": "P0001", "etiqueta": "MATCH", "atributo": None, "segundos": 10.0},
        {"item_id": "P0002", "etiqueta": "NON_MATCH", "atributo": "presentacion", "segundos": 200.0},
    ]
    with (fx / "etiquetas_piloto_pares.jsonl").open("w") as f:
        for p in etq_pares:
            f.write(json.dumps(p) + "\n")

    etq_nombres = [
        {"item_id": "N001", "marca": None, "contenido_valor": 100.0, "contenido_unidad": "g", "pack": 1, "piezas": None, "presentacion": "lata", "segundos": 50.0},
        {"item_id": "N002", "marca": "Gloria", "contenido_valor": None, "contenido_unidad": None, "pack": None, "piezas": 10, "presentacion": None, "segundos": 250.0},
    ]
    with (fx / "etiquetas_piloto_nombres.jsonl").open("w") as f:
        for n in etq_nombres:
            f.write(json.dumps(n) + "\n")

    # sello ficticio que coincide
    import hashlib
    sello = {"archivos": {}}
    for fn in ("pares_piloto.jsonl",):
        sello["archivos"][fn] = hashlib.sha256((fx / fn).read_bytes()).hexdigest()
    with (fx / "sello.json").open("w") as f:
        json.dump(sello, f)

    rep = pilot_report(fx)
    assert "por_zona" in rep
    assert "por_pareja" in rep
    assert "desconocidos_por_campo" in rep
    assert "media" in rep["segundos_pares"]
    assert "media" in rep["segundos_nombres"]
    assert "horas_proyectadas" in rep

    for forbidden in ("precision", "recall", "auc", "dictamen"):
        assert forbidden not in rep

def test_refuses_test_with_missing_labels(populated_fixtures):
    fixtures = populated_fixtures
    with pytest.raises(SystemExit):
        main(["--division", "test", "--fixtures", str(fixtures)])

def test_refuses_on_seal_mismatch(populated_fixtures):
    fixtures = populated_fixtures
    p_test = fixtures / "pares_test.jsonl"
    p_test.open("a").write('{"extra": true}\n')
    with pytest.raises(SystemExit):
        main(["--division", "entrenamiento", "--fixtures", str(fixtures)])

def test_refuses_unknown_item_id(populated_fixtures):
    fixtures = populated_fixtures
    l_file = fixtures / "etiquetas_pares.jsonl"
    l_file.write_text(json.dumps({"item_id": "P99999", "etiqueta": "MATCH"}) + "\n")
    with pytest.raises(SystemExit):
        main(["--division", "entrenamiento", "--fixtures", str(fixtures)])

def test_test_run_is_logged(populated_fixtures):
    fixtures = populated_fixtures
    l_pares = fixtures / "etiquetas_pares.jsonl"
    with (fixtures / "pares_test.jsonl").open() as f:
        for line in f:
            it = json.loads(line)
            l_pares.open("a").write(json.dumps({"item_id": it["item_id"], "etiqueta": "MATCH"}) + "\n")

    l_nombres = fixtures / "etiquetas_nombres.jsonl"
    with (fixtures / "nombres_test.jsonl").open() as f:
        for line in f:
            it = json.loads(line)
            l_nombres.open("a").write(json.dumps({"item_id": it["item_id"], "marca": "M", "contenido_valor": 100.0, "contenido_unidad": "g", "pack": 1, "piezas": None, "presentacion": None, "combo": False}) + "\n")

    rc = main(["--division", "test", "--motivo", "test logging", "--fixtures", str(fixtures), "--out", str(fixtures / "out")])
    assert rc == 0
    reg = fixtures / "registro_test.jsonl"
    assert reg.exists()
    lines = reg.read_text().strip().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["motivo"] == "test logging"
