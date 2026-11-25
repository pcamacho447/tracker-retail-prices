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


def test_uncertain_counts_as_error_in_strict_precision(populated_fixtures):
    fixtures = populated_fixtures
    p_train = [json.loads(line) for line in (fixtures / "pares_entrenamiento.jsonl").read_text().splitlines() if line.strip()]
    z1_pairs = [p for p in p_train if p["zona"] == "Z1" and not p.get("rep_of") and not any(q.get("rep_of") == p["item_id"] for q in p_train)]
    target_unc = z1_pairs[0]["item_id"]

    with (fixtures / "etiquetas_pares.jsonl").open("w", encoding="utf-8") as f:
        for p in p_train:
            etq = "UNCERTAIN" if p["item_id"] == target_unc else "MATCH"
            f.write(json.dumps({"item_id": p["item_id"], "etiqueta": etq, "atributos": ["contenido"] if etq == "UNCERTAIN" else [], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")

    res = evaluate(fixtures, "entrenamiento")
    n1 = res["A2"]["niveles"]["N1"]
    assert n1["estricta"]["sin_pesos"]["p"] < 1.0
    assert n1["sin_uncertain"]["sin_pesos"]["p"] == 1.0
    assert res["A1"]["uncertain_aprobados"]["total"] == 1


def test_precision_sin_uncertain_y_sin_pesos(populated_fixtures):
    fixtures = populated_fixtures
    p_train = [json.loads(line) for line in (fixtures / "pares_entrenamiento.jsonl").read_text().splitlines() if line.strip()]
    with (fixtures / "etiquetas_pares.jsonl").open("w", encoding="utf-8") as f:
        for p in p_train:
            f.write(json.dumps({"item_id": p["item_id"], "etiqueta": "MATCH", "atributos": [], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")

    res = evaluate(fixtures, "entrenamiento")
    for lvl in ("N1", "N2"):
        info = res["A2"]["niveles"][lvl]
        assert "estricta" in info and "sin_uncertain" in info
        assert "sin_pesos" in info["estricta"] and "ponderada" in info["estricta"]
        assert "por_pareja" in info and "por_categoria" in info


def test_a1_flags_any_auto_approved_non_match(populated_fixtures):
    fixtures = populated_fixtures
    p_train = [json.loads(line) for line in (fixtures / "pares_entrenamiento.jsonl").read_text().splitlines() if line.strip()]
    z1_pairs = [p for p in p_train if p["zona"] == "Z1" and not p.get("rep_of") and not any(q.get("rep_of") == p["item_id"] for q in p_train)]
    target_nm = z1_pairs[0]["item_id"]

    with (fixtures / "etiquetas_pares.jsonl").open("w", encoding="utf-8") as f:
        for p in p_train:
            etq = "NON_MATCH" if p["item_id"] == target_nm else "MATCH"
            f.write(json.dumps({"item_id": p["item_id"], "etiqueta": etq, "atributos": ["variante"] if etq == "NON_MATCH" else [], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")

    res = evaluate(fixtures, "entrenamiento")
    assert res["A1"]["dictamen"] == "NO CUMPLE"
    assert res["A1"]["errores_por_atributo"]["variante"] == 1


def test_falsos_conflictos_y_cobertura_de_vetos(populated_fixtures):
    fixtures = populated_fixtures
    p_train = [json.loads(line) for line in (fixtures / "pares_entrenamiento.jsonl").read_text().splitlines() if line.strip()]
    with (fixtures / "etiquetas_pares.jsonl").open("w", encoding="utf-8") as f:
        for i, p in enumerate(p_train):
            if i == 0:
                f.write(json.dumps({"item_id": p["item_id"], "etiqueta": "NON_MATCH", "atributos": ["contenido"], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")
            else:
                f.write(json.dumps({"item_id": p["item_id"], "etiqueta": "MATCH", "atributos": [], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")

    res = evaluate(fixtures, "entrenamiento")
    assert "falsos_conflictos" in res
    assert "por_candado" in res["falsos_conflictos"]
    assert "cobertura_vetos" in res
    assert "contenido" in res["cobertura_vetos"]
    assert "regla_ausencia" in res
    assert "recall_blocking" in res
    assert "ordenadores_auc" in res
    assert "fellegi_sunter" in res
    assert "distribucion_etiquetas" in res


def test_fs_uses_only_training(populated_fixtures):
    fixtures = populated_fixtures
    p_train = [json.loads(line) for line in (fixtures / "pares_entrenamiento.jsonl").read_text().splitlines() if line.strip()]
    p_cal = [json.loads(line) for line in (fixtures / "pares_calibracion.jsonl").read_text().splitlines() if line.strip()]

    with (fixtures / "etiquetas_pares.jsonl").open("w", encoding="utf-8") as f:
        for i, p in enumerate(p_train):
            etq = "MATCH" if i % 2 == 0 else "NON_MATCH"
            f.write(json.dumps({"item_id": p["item_id"], "etiqueta": etq, "atributos": [], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")
        for p in p_cal:
            f.write(json.dumps({"item_id": p["item_id"], "etiqueta": "MATCH", "atributos": [], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")

    res1 = evaluate(fixtures, "entrenamiento")
    w1 = res1["fellegi_sunter"]["pesos"]
    assert "tfidf_bin" in w1

    # Cambiar todas las etiquetas de calibración a NON_MATCH no cambia los pesos de fit_fs
    with (fixtures / "etiquetas_pares.jsonl").open("w", encoding="utf-8") as f:
        for i, p in enumerate(p_train):
            etq = "MATCH" if i % 2 == 0 else "NON_MATCH"
            f.write(json.dumps({"item_id": p["item_id"], "etiqueta": etq, "atributos": [], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")
        for p in p_cal:
            f.write(json.dumps({"item_id": p["item_id"], "etiqueta": "NON_MATCH", "atributos": ["variante"], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")

    res2 = evaluate(fixtures, "entrenamiento")
    w2 = res2["fellegi_sunter"]["pesos"]
    assert w1 == w2


def test_fs_umbral_o_sin_umbral(populated_fixtures):
    fixtures = populated_fixtures
    p_train = [json.loads(line) for line in (fixtures / "pares_entrenamiento.jsonl").read_text().splitlines() if line.strip()]
    with (fixtures / "etiquetas_pares.jsonl").open("w", encoding="utf-8") as f:
        for p in p_train:
            f.write(json.dumps({"item_id": p["item_id"], "etiqueta": "MATCH", "atributos": [], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")

    res = evaluate(fixtures, "entrenamiento")
    assert res["fellegi_sunter"]["umbral_calibracion"] == "sin umbral" or isinstance(res["fellegi_sunter"]["umbral_calibracion"], float)


def test_f1_contenido_cada_o_total(populated_fixtures):
    from scripts.referencia.evaluar import evaluar_f1
    items = [
        {
            "item_id": "N_CADA",
            "tienda": "plazavea",
            "producto": {
                "retailer": "plazavea",
                "sku_id": "s1",
                "mkt": False,
                "raw_name": "Agua sin Gas SAN LUIS Botella 750ml Paquete 6un",
                "brand": "SAN LUIS",
                "departamento": "Bebidas",
                "category_path": "/Bebidas",
                "product_url": "http://x",
                "gtin": None,
                "gtin_interno": False,
                "measurement_unit": "un",
            },
        },
        {
            "item_id": "N_TOTAL",
            "tienda": "tottus",
            "producto": {
                "retailer": "tottus",
                "sku_id": "s2",
                "mkt": False,
                "raw_name": "Te Negro HERBI Pack 100 Und 120 g",
                "brand": "HERBI",
                "departamento": "Abarrotes",
                "category_path": "/Abarrotes",
                "product_url": "http://y",
                "gtin": None,
                "gtin_interno": False,
                "measurement_unit": "un",
            },
        },
    ]
    labels = {
        "N_CADA": {
            "item_id": "N_CADA",
            "combo": False,
            "al_peso": False,
            "unidades": 6,
            "contenido_valor": 750.0,
            "contenido_unidad": "ml",
            "contenido_es": "c",
            "marca": "SAN LUIS",
        },
        "N_TOTAL": {
            "item_id": "N_TOTAL",
            "combo": False,
            "al_peso": False,
            "unidades": 100,
            "contenido_valor": 120.0,
            "contenido_unidad": "g",
            "contenido_es": "t",
            "marca": "HERBI",
        },
    }
    f1 = evaluar_f1(items, labels)
    # En N_CADA: etiqueta = 6 * 750 = 4500 ml; v0: c_qty=750, n_pack=6 -> 4500 ml (acierto)
    # En N_TOTAL: etiqueta = 120 g (total); v0: c_qty=120, n_pack=100 -> 12000 g (desacuerdo en contenido_total, acierto en contenido_por_entrada si se compara c_qty, veamos)
    assert f1["por_atributo"]["marca"]["aciertos"] == 2
    assert f1["por_atributo"]["unidades"]["aciertos"] == 2
    assert f1["por_atributo"]["unidad_medida"]["aciertos"] == 2
    assert f1["por_atributo"]["contenido_total"]["aciertos"] == 1


def test_f1_combo_y_al_peso_excluidos():
    from scripts.referencia.evaluar import evaluar_f1
    items = [
        {
            "item_id": "N_COMBO",
            "tienda": "plazavea",
            "producto": {
                "retailer": "plazavea",
                "sku_id": "sc",
                "mkt": False,
                "raw_name": "Pack Shampoo + Acondicionador PANTENE 400ml",
                "brand": "PANTENE",
                "departamento": "Higiene",
                "category_path": "/Higiene",
                "product_url": "http://x",
                "gtin": None,
                "gtin_interno": False,
                "measurement_unit": "un",
            },
        },
        {
            "item_id": "N_PESO",
            "tienda": "metro",
            "producto": {
                "retailer": "metro",
                "sku_id": "sp",
                "mkt": False,
                "raw_name": "Corazon de Pollo x kg",
                "brand": None,
                "departamento": "Carnes",
                "category_path": "/Carnes",
                "product_url": "http://y",
                "gtin": None,
                "gtin_interno": False,
                "measurement_unit": "kg",
            },
        },
    ]
    labels = {
        "N_COMBO": {
            "item_id": "N_COMBO",
            "combo": True,
            "al_peso": None,
            "unidades": None,
            "contenido_valor": None,
            "contenido_unidad": None,
            "contenido_es": None,
            "marca": "PANTENE",
        },
        "N_PESO": {
            "item_id": "N_PESO",
            "combo": False,
            "al_peso": True,
            "unidades": None,
            "contenido_valor": None,
            "contenido_unidad": None,
            "contenido_es": None,
            "marca": None,
        },
    }
    f1 = evaluar_f1(items, labels)
    assert f1["por_atributo"]["marca"]["n"] == 2
    assert f1["por_atributo"]["unidades"]["n"] == 0
    assert f1["por_atributo"]["contenido_total"]["n"] == 0
    assert f1["distribucion_combo"]["true"] == 1
    assert f1["distribucion_al_peso"]["true"] == 1


def test_f1_desconocido_igual_desconocido_es_acierto():
    from scripts.referencia.evaluar import evaluar_f1
    items = [
        {
            "item_id": "N_DESC",
            "tienda": "wong",
            "producto": {
                "retailer": "wong",
                "sku_id": "sd",
                "mkt": False,
                "raw_name": "Escoba Clasica",
                "brand": None,
                "departamento": "Limpieza",
                "category_path": "/Limpieza",
                "product_url": "http://z",
                "gtin": None,
                "gtin_interno": False,
                "measurement_unit": "un",
            },
        },
    ]
    labels = {
        "N_DESC": {
            "item_id": "N_DESC",
            "combo": False,
            "al_peso": False,
            "unidades": 1,
            "contenido_valor": None,
            "contenido_unidad": None,
            "contenido_es": None,
            "marca": None,
        },
    }
    f1 = evaluar_f1(items, labels)
    assert f1["por_atributo"]["marca"]["aciertos"] == 1
    assert f1["por_atributo"]["contenido_total"]["aciertos"] == 1
    assert f1["por_atributo"]["unidad_medida"]["aciertos"] == 1
    assert f1["por_atributo"]["presentacion"]["veredicto"] == "EVIDENCIA INSUFICIENTE"


def test_pilot_report_never_measures_the_model(populated_fixtures):
    fixtures = populated_fixtures
    rep = pilot_report(fixtures, ronda=3)
    for forbidden in ("precision", "recall", "auc", "dictamen", "A1", "A2", "F1"):
        assert forbidden not in rep


def test_verificar_no_escribe_ni_mide(populated_fixtures, capsys):
    fixtures = populated_fixtures
    out_dir = fixtures / "out_verif"
    before_files = sorted(p.name for p in fixtures.iterdir())
    rc = main(["--verificar", "--fixtures", str(fixtures), "--out", str(out_dir)])
    assert rc == 0
    after_files = sorted(p.name for p in fixtures.iterdir())
    assert before_files == after_files
    assert not out_dir.exists()
    captured = capsys.readouterr().out
    assert "sello: OK" in captured
    assert "ids desconocidos: 0" in captured
    assert "zonas:" in captured
    assert "pares pendientes" in captured
    assert "nombres etiquetados" in captured
    for forbidden in ("A1", "A2", "AUC", "precisión", "precision"):
        assert forbidden not in captured


def test_repeticiones_excluidas_de_metricas_modelo(populated_fixtures):
    fixtures = populated_fixtures
    p_train = [json.loads(line) for line in (fixtures / "pares_entrenamiento.jsonl").read_text().splitlines() if line.strip()]
    n_train = [json.loads(line) for line in (fixtures / "nombres_entrenamiento.jsonl").read_text().splitlines() if line.strip()]
    orig_z1 = [p for p in p_train if p["zona"] == "Z1" and not p.get("rep_of")]
    orig_n = [n for n in n_train if not n.get("rep_of")]

    with (fixtures / "etiquetas_pares.jsonl").open("w", encoding="utf-8") as f:
        for p in p_train:
            f.write(json.dumps({"item_id": p["item_id"], "etiqueta": "MATCH", "atributos": [], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")
    with (fixtures / "etiquetas_nombres.jsonl").open("w", encoding="utf-8") as f:
        for n in n_train:
            f.write(json.dumps({"item_id": n["item_id"], "combo": False, "al_peso": False, "unidades": 1, "contenido_valor": 1000.0, "contenido_unidad": "g", "contenido_es": "unidad", "marca": n["producto"]["brand"]}) + "\n")

    res = evaluate(fixtures, "entrenamiento")
    assert res["A2"]["niveles"]["N1"]["n_evaluados"] == len(orig_z1)
    assert res["F1"]["n_etiquetados"] == len(orig_n)


def test_fit_fs_signos_no_invertidos_con_z6_extremo():
    # Simula entrenamiento con 50 MATCH en Z1 (pi=0.5), 1 MATCH en Z6 (pi=1e-5) y 50 NON_MATCH en Z6 (pi=1e-5)
    rows = []
    for i in range(50):
        rows.append({
            "item_id": f"M{i}", "rep_of": None, "zona": "Z1", "division": "entrenamiento",
            "pi": 0.5, "etiqueta": "MATCH",
            "g_marca": "e", "g_contenido": "e", "g_pack": "e", "g_nucleo": "igual",
            "g_envase": "e", "g_cabeza": "e", "tfidf": 0.95,
        })
    rows.append({
        "item_id": "MZ6", "rep_of": None, "zona": "Z6", "division": "entrenamiento",
        "pi": 1e-5, "etiqueta": "MATCH",
        "g_marca": "e", "g_contenido": "u", "g_pack": "u", "g_nucleo": "subconjunto",
        "g_envase": "u", "g_cabeza": "e", "tfidf": 0.45,
    })
    for i in range(50):
        rows.append({
            "item_id": f"N{i}", "rep_of": None, "zona": "Z6", "division": "entrenamiento",
            "pi": 1e-5, "etiqueta": "NON_MATCH",
            "g_marca": "c", "g_contenido": "c", "g_pack": "c", "g_nucleo": "difiere",
            "g_envase": "c", "g_cabeza": "c", "tfidf": 0.2,
        })
    w = fit_fs(rows)
    assert w["g_envase"]["e"] > w["g_envase"]["c"]
    assert w["g_marca"]["e"] > w["g_marca"]["c"]
    assert w["g_cabeza"]["e"] > w["g_cabeza"]["c"]
    assert w["g_contenido"]["e"] > w["g_contenido"]["c"]


def test_write_report_markdown_sin_linea_vacia_en_tabla(populated_fixtures, tmp_path):
    fixtures = populated_fixtures
    p_train = [json.loads(line) for line in (fixtures / "pares_entrenamiento.jsonl").read_text().splitlines() if line.strip()]
    with (fixtures / "etiquetas_pares.jsonl").open("w", encoding="utf-8") as f:
        for p in p_train:
            f.write(json.dumps({"item_id": p["item_id"], "etiqueta": "MATCH", "atributos": [], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")
    res = evaluate(fixtures, "entrenamiento")
    md_path = write_report(res, tmp_path)
    text = md_path.read_text(encoding="utf-8")
    assert "|---|---|---:|---:|---:|---|---|\n| **A1**" in text


def test_evaluate_motor_v1_and_subpopulation_a2(populated_fixtures):
    fixtures = populated_fixtures
    p_train = [json.loads(line) for line in (fixtures / "pares_entrenamiento.jsonl").read_text().splitlines() if line.strip()]
    n_train = [json.loads(line) for line in (fixtures / "nombres_entrenamiento.jsonl").read_text().splitlines() if line.strip()]
    with (fixtures / "etiquetas_pares.jsonl").open("w", encoding="utf-8") as f:
        for p in p_train:
            f.write(json.dumps({"item_id": p["item_id"], "etiqueta": "MATCH", "atributos": [], "ts": "2026-11-18T10:00:00-05:00"}) + "\n")
    with (fixtures / "etiquetas_nombres.jsonl").open("w", encoding="utf-8") as f:
        for n in n_train:
            f.write(json.dumps({"item_id": n["item_id"], "combo": False, "al_peso": False, "unidades": 1, "contenido_valor": 1000.0, "contenido_unidad": "g", "contenido_es": "unidad", "marca": n["producto"]["brand"]}) + "\n")

    res = evaluate(fixtures, "entrenamiento", motor="v1")
    assert res["motor"] == "v1"
    assert res["baseline"].startswith("v1.0.0+")
    assert "decisiones" in res
    assert res["A1"]["dictamen"] == "CUMPLE"
    assert res["F1"]["por_atributo"]["unidades"]["acierto"]["p"] == 1.0






