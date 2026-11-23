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


def test_evalua_con_etiqueta_vigente(populated_fixtures):
    fixtures = populated_fixtures
    p_train = [json.loads(line) for line in (fixtures / "pares_entrenamiento.jsonl").read_text().splitlines() if line.strip()]
    target = next(p for p in p_train if p["zona"] in ("Z1", "Z3"))

    # Primera pasada: todos MATCH
    with (fixtures / "etiquetas_pares.jsonl").open("w", encoding="utf-8") as f:
        for p in p_train:
            f.write(json.dumps({"item_id": p["item_id"], "etiqueta": "MATCH", "atributos": [], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")

    # Adjudicación cambia target a NON_MATCH con atributo variante
    with (fixtures / "etiquetas_pares_adjudicacion.jsonl").open("w", encoding="utf-8") as f:
        f.write(json.dumps({"item_id": target["item_id"], "etiqueta": "NON_MATCH", "atributos": ["variante"], "ts": "2026-11-22T10:00:00-05:00"}) + "\n")

    res = evaluate(fixtures, "entrenamiento")
    assert res["A1"]["dictamen"] == "NO CUMPLE"
    assert res["A1"]["errores_por_atributo"].get("variante") == 1
    assert res["fuentes"]["adjudicacion"] == 1


def test_atributos_lista_cuenta_cada_uno(populated_fixtures):
    fixtures = populated_fixtures
    p_train = [json.loads(line) for line in (fixtures / "pares_entrenamiento.jsonl").read_text().splitlines() if line.strip()]
    target = next(p for p in p_train if p["zona"] == "Z1" and not p.get("rep_of"))
    target_ids = {p["item_id"] for p in p_train if p["item_id"] == target["item_id"] or p.get("rep_of") == target["item_id"]}
    # Si alguno está en la repetición, tomamos un par sin repetición en entrenamiento
    target = next(
        p for p in p_train
        if p["zona"] == "Z1"
        and not p.get("rep_of")
        and not any(q.get("rep_of") == p["item_id"] for q in p_train)
    )

    with (fixtures / "etiquetas_pares.jsonl").open("w", encoding="utf-8") as f:
        for p in p_train:
            if p["item_id"] == target["item_id"]:
                f.write(json.dumps({"item_id": p["item_id"], "etiqueta": "NON_MATCH", "atributos": ["contenido", "presentacion"], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")
            else:
                f.write(json.dumps({"item_id": p["item_id"], "etiqueta": "MATCH", "atributos": [], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")

    res = evaluate(fixtures, "entrenamiento")
    assert res["A1"]["dictamen"] == "NO CUMPLE"
    assert res["A1"]["errores_por_atributo"].get("contenido") == 1
    assert res["A1"]["errores_por_atributo"].get("presentacion") == 1


def test_pendientes_fuera_de_metricas_y_test_se_niega(populated_fixtures):
    fixtures = populated_fixtures
    p_train = [json.loads(line) for line in (fixtures / "pares_entrenamiento.jsonl").read_text().splitlines() if line.strip()]
    p_test = [json.loads(line) for line in (fixtures / "pares_test.jsonl").read_text().splitlines() if line.strip()]
    n_test = [json.loads(line) for line in (fixtures / "nombres_test.jsonl").read_text().splitlines() if line.strip()]

    # Dejar 1 par de entrenamiento sin respuesta (falta_respuesta) y 1 en desacuerdo con revisión
    t_missing = p_train[0]["item_id"]
    t_disagree = p_train[1]["item_id"]
    test_disagree = p_test[0]["item_id"]

    with (fixtures / "revision_pares.json").open("w", encoding="utf-8") as f:
        json.dump({"items": [{"item_id": t_disagree}, {"item_id": test_disagree}]}, f)

    with (fixtures / "etiquetas_pares.jsonl").open("w", encoding="utf-8") as f:
        for p in p_train[1:]:
            f.write(json.dumps({"item_id": p["item_id"], "etiqueta": "MATCH", "atributos": [], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")
        for p in p_test:
            f.write(json.dumps({"item_id": p["item_id"], "etiqueta": "MATCH", "atributos": [], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")

    with (fixtures / "etiquetas_pares_revision.jsonl").open("w", encoding="utf-8") as f:
        f.write(json.dumps({"item_id": t_disagree, "etiqueta": "NON_MATCH", "atributos": ["variante"], "ts": "2026-11-19T10:00:00-05:00"}) + "\n")
        f.write(json.dumps({"item_id": test_disagree, "etiqueta": "NON_MATCH", "atributos": ["variante"], "ts": "2026-11-19T10:00:00-05:00"}) + "\n")

    with (fixtures / "etiquetas_nombres.jsonl").open("w", encoding="utf-8") as f:
        for n in n_test:
            f.write(json.dumps({"item_id": n["item_id"], "combo": False, "al_peso": False, "unidades": 1, "contenido_valor": 1000.0, "contenido_unidad": "g", "contenido_es": None, "marca": "M"}) + "\n")

    res_train = evaluate(fixtures, "entrenamiento")
    assert res_train["pendientes"]["falta_respuesta"] >= 1
    assert res_train["pendientes"]["desacuerdo"] >= 1
    assert res_train["fuentes"]["pendiente"] == res_train["pendientes"]["falta_respuesta"] + res_train["pendientes"]["desacuerdo"]

    # En test se niega con código != 0 y no escribe informe
    out_dir = fixtures / "out_test"
    with pytest.raises(SystemExit):
        main(["--division", "test", "--fixtures", str(fixtures), "--out", str(out_dir)])
    assert not out_dir.exists()


def test_consistencia_usa_primera_pasada(populated_fixtures):
    fixtures = populated_fixtures
    all_pairs = []
    for d in ("entrenamiento", "calibracion", "test"):
        for line in (fixtures / f"pares_{d}.jsonl").read_text().splitlines():
            if line.strip():
                all_pairs.append(json.loads(line))

    reps = [p for p in all_pairs if p.get("rep_of")]
    assert len(reps) > 0
    rep0 = reps[0]
    orig0_id = rep0["rep_of"]

    # En primera pasada: rep0 y su original difieren; pero en adjudicación ambos son MATCH
    with (fixtures / "etiquetas_pares.jsonl").open("w", encoding="utf-8") as f:
        for p in all_pairs:
            etq = "NON_MATCH" if p["item_id"] == rep0["item_id"] else "MATCH"
            f.write(json.dumps({"item_id": p["item_id"], "etiqueta": etq, "atributos": [], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")

    with (fixtures / "etiquetas_pares_adjudicacion.jsonl").open("w", encoding="utf-8") as f:
        for iid in (orig0_id, rep0["item_id"]):
            f.write(json.dumps({"item_id": iid, "etiqueta": "MATCH", "atributos": [], "ts": "2026-11-22T10:00:00-05:00"}) + "\n")

    res = evaluate(fixtures, "entrenamiento")
    assert res["consistencia"]["pares"]["acuerdo"] < 1.0


def test_id_desconocido_en_adjudicacion_aborta(populated_fixtures):
    fixtures = populated_fixtures
    (fixtures / "etiquetas_pares_adjudicacion.jsonl").write_text(
        json.dumps({"item_id": "ID_INEXISTENTE", "etiqueta": "MATCH"}) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit):
        evaluate(fixtures, "entrenamiento")


def test_registro_test_hashea_todas_las_fuentes(populated_fixtures):
    fixtures = populated_fixtures
    all_pairs = []
    for d in ("entrenamiento", "calibracion", "test"):
        for line in (fixtures / f"pares_{d}.jsonl").read_text().splitlines():
            if line.strip():
                all_pairs.append(json.loads(line))

    with (fixtures / "etiquetas_pares.jsonl").open("w", encoding="utf-8") as f:
        for p in all_pairs:
            f.write(json.dumps({"item_id": p["item_id"], "etiqueta": "MATCH", "atributos": [], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")

    for fn in ("etiquetas_pares_revision.jsonl", "etiquetas_pares_tercera.jsonl", "etiquetas_pares_adjudicacion.jsonl"):
        (fixtures / fn).write_text("", encoding="utf-8")
    for fn in ("revision_pares.json", "tercera_pares.json"):
        (fixtures / fn).write_text(json.dumps({"items": []}), encoding="utf-8")

    with (fixtures / "etiquetas_nombres.jsonl").open("w", encoding="utf-8") as f:
        for line in (fixtures / "nombres_test.jsonl").read_text().splitlines():
            if line.strip():
                it = json.loads(line)
                f.write(json.dumps({"item_id": it["item_id"], "combo": False, "al_peso": False, "unidades": 1, "contenido_valor": 1000.0, "contenido_unidad": "g", "contenido_es": None, "marca": "M"}) + "\n")

    rc = main(["--division", "test", "--motivo", "hito test", "--fixtures", str(fixtures), "--out", str(fixtures / "out")])
    assert rc == 0
    reg_lines = (fixtures / "registro_test.jsonl").read_text(encoding="utf-8").strip().splitlines()
    rec = json.loads(reg_lines[-1])
    expected_keys = {
        "etiquetas_pares.jsonl",
        "etiquetas_pares_revision.jsonl",
        "etiquetas_pares_tercera.jsonl",
        "etiquetas_pares_adjudicacion.jsonl",
        "etiquetas_nombres.jsonl",
        "revision_pares.json",
        "tercera_pares.json",
    }
    assert isinstance(rec["sha256_etiquetas"], dict)
    assert set(rec["sha256_etiquetas"].keys()) == expected_keys


def test_rasgos_recalculados_dan_la_zona_guardada(populated_fixtures):
    from scripts.referencia.evaluar import rasgos_de_pares
    fixtures = populated_fixtures
    items = []
    for d in ("entrenamiento", "calibracion", "test"):
        for line in (fixtures / f"pares_{d}.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                items.append(json.loads(line))
    rasgos = rasgos_de_pares(fixtures, items)
    assert len(rasgos) == len(items)
    for it in items:
        r = rasgos[it["item_id"]]
        assert r["zona"] == it["zona"]
        for k in ("g_marca", "g_contenido", "g_pack", "g_nucleo", "g_envase", "g_cabeza", "tfidf", "jw", "jac", "comparte_codigo", "en_blocking"):
            assert k in r


def test_zone_recomputation_matches(populated_fixtures):
    from scripts.referencia.muestreo import compute_file_sha256
    fixtures = populated_fixtures
    p_train_path = fixtures / "pares_entrenamiento.jsonl"
    lines = [json.loads(line) for line in p_train_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    # Alterar raw_name y gtin para que un par Z1 deje de ser Z1
    target = next(p for p in lines if p["zona"] == "Z1")
    target["a"]["gtin"] = None
    target["a"]["raw_name"] = "Producto completamente diferente 999ml"
    with p_train_path.open("w", encoding="utf-8") as f:
        for p in lines:
            f.write(json.dumps(p) + "\n")
    # Actualizar sello.json en tmp_path para pasar verify_fixtures_integrity
    sello = json.loads((fixtures / "sello.json").read_text(encoding="utf-8"))
    sello["archivos"]["pares_entrenamiento.jsonl"] = compute_file_sha256(p_train_path)
    (fixtures / "sello.json").write_text(json.dumps(sello), encoding="utf-8")

    with pytest.raises(SystemExit):
        evaluate(fixtures, "entrenamiento")


def test_veto_usa_candados_recalculados(populated_fixtures):
    from scripts.referencia.evaluar import rasgos_de_pares
    fixtures = populated_fixtures
    # Crear par Z5 sintético con contenido en conflicto (1kg vs 500g) y sin código común
    item_z5 = {
        "item_id": "SYN_Z5",
        "rep_of": None,
        "orden": 0,
        "division": "entrenamiento",
        "zona": "Z5",
        "pareja": "plazavea-cencosud",
        "categoria": "alimentos",
        "pi": 0.5,
        "a": {
            "retailer": "plazavea",
            "sku_id": "syn_a",
            "mkt": False,
            "raw_name": "Arroz Extra Costeno Bolsa 1kg",
            "brand": "Costeno",
            "departamento": "Abarrotes",
            "category_path": "/Abarrotes",
            "product_url": "http://example.com/a",
            "gtin": None,
            "gtin_interno": False,
            "measurement_unit": "un",
        },
        "b": {
            "retailer": "metro",
            "sku_id": "syn_b",
            "mkt": False,
            "raw_name": "Arroz Extra Costeno Bolsa 500g",
            "brand": "Costeno",
            "departamento": "Abarrotes",
            "category_path": "/Abarrotes",
            "product_url": "http://example.com/b",
            "gtin": None,
            "gtin_interno": False,
            "measurement_unit": "un",
        },
    }
    rasgos = rasgos_de_pares(fixtures, [item_z5])
    r = rasgos["SYN_Z5"]
    assert r["g_contenido"] == "c"
    assert r["zona"] == "Z5"
    merged = {**item_z5, **r}
    assert decide_v0(merged) == "veto"


