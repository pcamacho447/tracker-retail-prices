"""Tests para scripts.referencia.revision."""

import json
from pathlib import Path
import pytest

from scripts.referencia.revision import seleccionar, seleccionar_tercera, main as revision_main
import scripts.referencia.etiquetar as etiquetar


def test_seleccionar_senales_y_azar():
    items = {}
    etiquetas = {}

    # 300 pares sintéticos sin señal
    for i in range(1, 301):
        iid = f"R{i:04d}"
        items[iid] = {"item_id": iid, "rep_of": None, "zona": "Z1", "division": "entrenamiento", "pareja": "tottus-metro"}
        etiquetas[iid] = {"item_id": iid, "etiqueta": "MATCH", "confirmacion": None, "segundos": 10.0}

    # 3 "ninguna"
    for i in (301, 302, 303):
        iid = f"R{i:04d}"
        items[iid] = {"item_id": iid, "rep_of": None, "zona": "Z1", "division": "entrenamiento", "pareja": "tottus-metro"}
        etiquetas[iid] = {"item_id": iid, "etiqueta": "MATCH", "confirmacion": "ninguna", "segundos": 10.0}

    # 2 rápidos (< 3)
    for i in (304, 305):
        iid = f"R{i:04d}"
        items[iid] = {"item_id": iid, "rep_of": None, "zona": "Z1", "division": "entrenamiento", "pareja": "tottus-metro"}
        etiquetas[iid] = {"item_id": iid, "etiqueta": "MATCH", "confirmacion": None, "segundos": 2.5}

    # 1 original/repetición en desacuerdo
    items["R0306"] = {"item_id": "R0306", "rep_of": None, "zona": "Z1", "division": "entrenamiento", "pareja": "tottus-metro"}
    etiquetas["R0306"] = {"item_id": "R0306", "etiqueta": "MATCH", "confirmacion": None, "segundos": 10.0}

    items["R0307"] = {"item_id": "R0307", "rep_of": "R0306", "zona": "Z1", "division": "entrenamiento", "pareja": "tottus-metro"}
    etiquetas["R0307"] = {"item_id": "R0307", "etiqueta": "NON_MATCH", "confirmacion": None, "segundos": 10.0}

    res = seleccionar(items, etiquetas)
    assert res["conteos"]["con_senal"] == 7
    assert res["conteos"]["azar"] == 100
    assert res["conteos"]["total"] == 107
    assert res["conteos"]["ninguna"] == 3
    assert res["conteos"]["rapida"] == 2
    assert res["conteos"]["repeticion"] == 2

    # Los de azar no tienen señal
    for it in res["items"]:
        if "azar" in it["motivos"]:
            assert it["motivos"] == ["azar"]


def test_seleccionar_no_usa_zona_ni_division():
    items1 = {}
    items2 = {}
    etiquetas = {}
    for i in range(1, 150):
        iid = f"R{i:04d}"
        items1[iid] = {"item_id": iid, "rep_of": None, "zona": "Z1", "division": "entrenamiento", "pareja": "tottus-metro"}
        items2[iid] = {"item_id": iid, "rep_of": None, "zona": "Z6", "division": "test", "pareja": "marketplace"}
        etiquetas[iid] = {"item_id": iid, "etiqueta": "MATCH", "confirmacion": "ninguna" if i % 2 == 0 else None, "segundos": 1.5 if i % 3 == 0 else 5.0}

    res1 = seleccionar(items1, etiquetas)
    res2 = seleccionar(items2, etiquetas)
    assert res1["items"] == res2["items"]
    assert res1["conteos"] == res2["conteos"]


def test_seleccionar_estable():
    items = {}
    etiquetas = {}
    for i in range(1, 100):
        iid = f"R{i:04d}"
        items[iid] = {"item_id": iid, "rep_of": None}
        etiquetas[iid] = {"item_id": iid, "etiqueta": "MATCH", "confirmacion": None, "segundos": 1.0}
    res1 = seleccionar(items, etiquetas)
    res2 = seleccionar(items, etiquetas)
    assert res1 == res2


def test_cli_no_sobrescribe(tmp_path):
    fx = tmp_path / "fixtures"
    fx.mkdir()
    items = [{"item_id": f"R{i:04d}", "orden": i, "rep_of": None, "a": {"retailer": "tottus", "raw_name": "A", "brand": "B"}, "b": {"retailer": "metro", "raw_name": "A", "brand": "B"}} for i in range(1, 5)]
    (fx / "pares_entrenamiento.jsonl").write_text("\n".join(json.dumps(it) for it in items) + "\n")
    labels = [{"item_id": f"R{i:04d}", "etiqueta": "MATCH", "confirmacion": None, "segundos": 10.0} for i in range(1, 5)]
    (fx / "etiquetas_pares.jsonl").write_text("\n".join(json.dumps(l) for l in labels) + "\n")

    rc1 = revision_main(["--fixtures", str(fx)])
    assert rc1 == 0
    p = fx / "revision_pares.json"
    assert p.exists()
    content = p.read_text()

    rc2 = revision_main(["--fixtures", str(fx)])
    assert rc2 == 1
    assert p.read_text() == content


def test_modo_revision(tmp_path, monkeypatch, capsys):
    fx = tmp_path / "fixtures"
    fx.mkdir()
    items = [
        {"item_id": "R0001", "orden": 1, "a": {"retailer": "tottus", "raw_name": "Arroz 1kg", "brand": "Costeño"}, "b": {"retailer": "metro", "raw_name": "Arroz 1kg", "brand": "Costeño"}},
        {"item_id": "R0002", "orden": 2, "a": {"retailer": "tottus", "raw_name": "Azucar 1kg", "brand": "Dulzura"}, "b": {"retailer": "metro", "raw_name": "Azucar 1kg", "brand": "Dulzura"}},
    ]
    (fx / "pares_entrenamiento.jsonl").write_text("\n".join(json.dumps(it) for it in items) + "\n")
    (fx / "etiquetas_pares.jsonl").write_text(json.dumps({"item_id": "R0001", "etiqueta": "MATCH"}) + "\n")
    (fx / "revision_pares.json").write_text(json.dumps({
        "sha256_primera_pasada": "dummy",
        "regla": "dummy",
        "conteos": {"total": 2},
        "items": [
            {"item_id": "R0001", "motivos": ["rapida"]},
            {"item_id": "R0002", "motivos": ["azar"]},
        ]
    }) + "\n")

    # input q immediately
    monkeypatch.setattr("builtins.input", lambda prompt="": "q")
    rc = etiquetar.main(["pares", "--revision", "--fixtures", str(fx)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Revisión 1/2" in out
    assert "rapida" not in out
    assert "motivo" not in out
    assert (fx / "etiquetas_pares.jsonl").read_text() == json.dumps({"item_id": "R0001", "etiqueta": "MATCH"}) + "\n"


def test_seleccionar_tercera():
    items = {
        "R0001": {"item_id": "R0001", "a": {"raw_name": "Arroz Blanco 1kg"}, "b": {"raw_name": "Arroz Integral 1kg"}},
        "R0002": {"item_id": "R0002", "a": {"raw_name": "Fideos Cortos 500g"}, "b": {"raw_name": "Fideos Largos 500g"}},
        "R0003": {"item_id": "R0003", "a": {"raw_name": "Leche Entera 1L"}, "b": {"raw_name": "Leche Descremada 1L"}},
        "R0004": {"item_id": "R0004", "a": {"raw_name": "Aceite Vegetal 1L"}, "b": {"raw_name": "Aceite Vegetal 1L"}},
    }
    primera = {
        "R0001": {"etiqueta": "MATCH"},
        "R0002": {"etiqueta": "NON_MATCH"},
        "R0003": {"etiqueta": "NON_MATCH"},
        "R0004": {"etiqueta": "MATCH"},
    }
    revision = {
        "R0001": {"etiqueta": "NON_MATCH"},
        "R0002": {"etiqueta": "MATCH"},
        "R0003": {"etiqueta": "NON_MATCH"},
        "R0004": {"etiqueta": "MATCH"},
    }

    res = seleccionar_tercera(items, primera, revision, sha256_primera="sha1", sha256_revision="sha2")
    assert res["sha256_primera_pasada"] == "sha1"
    assert res["sha256_revision"] == "sha2"
    assert res["regla"] == "Pares con palabras de un solo lado y al menos una respuesta 'es el mismo' (primera o revisión)"
    assert res["conteos"]["total"] == 2
    item_ids = [it["item_id"] for it in res["items"]]
    assert set(item_ids) == {"R0001", "R0002"}


def test_seleccionar_tercera_no_usa_zona_ni_division():
    items1 = {
        "R0001": {"item_id": "R0001", "zona": "Z1", "division": "entrenamiento", "pareja": "tottus-metro", "a": {"raw_name": "Arroz Blanco 1kg"}, "b": {"raw_name": "Arroz Integral 1kg"}},
        "R0002": {"item_id": "R0002", "zona": "Z2", "division": "calibracion", "pareja": "marketplace", "a": {"raw_name": "Fideos Cortos 500g"}, "b": {"raw_name": "Fideos Largos 500g"}},
    }
    items2 = {
        "R0001": {"item_id": "R0001", "zona": "Z9", "division": "test", "pareja": "wong-plazavea", "a": {"raw_name": "Arroz Blanco 1kg"}, "b": {"raw_name": "Arroz Integral 1kg"}},
        "R0002": {"item_id": "R0002", "zona": "Z5", "division": "entrenamiento", "pareja": "tottus-metro", "a": {"raw_name": "Fideos Cortos 500g"}, "b": {"raw_name": "Fideos Largos 500g"}},
    }
    primera = {"R0001": {"etiqueta": "MATCH"}, "R0002": {"etiqueta": "NON_MATCH"}}
    revision = {"R0001": {"etiqueta": "NON_MATCH"}, "R0002": {"etiqueta": "MATCH"}}

    res1 = seleccionar_tercera(items1, primera, revision)
    res2 = seleccionar_tercera(items2, primera, revision)
    assert res1["items"] == res2["items"]
    assert res1["conteos"] == res2["conteos"]


def test_seleccionar_tercera_estable():
    items = {
        f"R{i:04d}": {
            "item_id": f"R{i:04d}",
            "a": {"raw_name": f"Producto {i} Alfa"},
            "b": {"raw_name": f"Producto {i} Beta"},
        }
        for i in range(1, 50)
    }
    primera = {f"R{i:04d}": {"etiqueta": "MATCH"} for i in range(1, 50)}
    revision = {f"R{i:04d}": {"etiqueta": "MATCH"} for i in range(1, 50)}

    res1 = seleccionar_tercera(items, primera, revision)
    res2 = seleccionar_tercera(items, primera, revision)
    assert res1 == res2


def test_cli_tercera_no_sobrescribe_y_exige_revision(tmp_path):
    fx = tmp_path / "fixtures"
    fx.mkdir()
    items = [
        {"item_id": "R0001", "a": {"raw_name": "A"}, "b": {"raw_name": "B"}},
        {"item_id": "R0002", "a": {"raw_name": "C"}, "b": {"raw_name": "D"}},
    ]
    (fx / "pares_entrenamiento.jsonl").write_text("\n".join(json.dumps(it) for it in items) + "\n")
    (fx / "etiquetas_pares.jsonl").write_text(
        json.dumps({"item_id": "R0001", "etiqueta": "MATCH"}) + "\n" +
        json.dumps({"item_id": "R0002", "etiqueta": "MATCH"}) + "\n"
    )
    # Sin revision_pares.json -> falla
    assert revision_main(["--tercera", "--fixtures", str(fx)]) == 1

    (fx / "revision_pares.json").write_text(json.dumps({
        "items": [{"item_id": "R0001"}, {"item_id": "R0002"}]
    }) + "\n")
    # Con revision_pares.json pero sin etiquetas_pares_revision.jsonl -> falla
    assert revision_main(["--tercera", "--fixtures", str(fx)]) == 1

    # Incompleto en revision -> falla
    (fx / "etiquetas_pares_revision.jsonl").write_text(
        json.dumps({"item_id": "R0001", "etiqueta": "MATCH"}) + "\n"
    )
    assert revision_main(["--tercera", "--fixtures", str(fx)]) == 1

    # Completo en revision -> pasa
    (fx / "etiquetas_pares_revision.jsonl").write_text(
        json.dumps({"item_id": "R0001", "etiqueta": "MATCH"}) + "\n" +
        json.dumps({"item_id": "R0002", "etiqueta": "MATCH"}) + "\n"
    )
    rc1 = revision_main(["--tercera", "--fixtures", str(fx)])
    assert rc1 == 0
    ter_path = fx / "tercera_pares.json"
    assert ter_path.exists()
    content = ter_path.read_text()

    # Segunda corrida -> no sobrescribe, falla con código 1
    rc2 = revision_main(["--tercera", "--fixtures", str(fx)])
    assert rc2 == 1
    assert ter_path.read_text() == content


def test_modo_tercera(tmp_path, monkeypatch, capsys):
    fx = tmp_path / "fixtures"
    fx.mkdir()
    items = [
        {"item_id": "R0001", "orden": 1, "a": {"retailer": "tottus", "raw_name": "Arroz Blanco 1kg", "brand": "Costeño"}, "b": {"retailer": "metro", "raw_name": "Arroz Integral 1kg", "brand": "Costeño"}},
        {"item_id": "R0002", "orden": 2, "a": {"retailer": "tottus", "raw_name": "Azucar Rubia 1kg", "brand": "Dulzura"}, "b": {"retailer": "metro", "raw_name": "Azucar Blanca 1kg", "brand": "Dulzura"}},
    ]
    (fx / "pares_entrenamiento.jsonl").write_text("\n".join(json.dumps(it) for it in items) + "\n")
    (fx / "etiquetas_pares.jsonl").write_text(json.dumps({"item_id": "R0001", "etiqueta": "MATCH"}) + "\n")
    (fx / "etiquetas_pares_revision.jsonl").write_text(json.dumps({"item_id": "R0001", "etiqueta": "NON_MATCH"}) + "\n")
    (fx / "tercera_pares.json").write_text(json.dumps({
        "sha256_primera_pasada": "dummy1",
        "sha256_revision": "dummy2",
        "regla": "dummy",
        "conteos": {"total": 2},
        "items": [
            {"item_id": "R0001"},
            {"item_id": "R0002"},
        ]
    }) + "\n")

    # Responder con 'q'
    monkeypatch.setattr("builtins.input", lambda prompt="": "q")
    rc = etiquetar.main(["pares", "--tercera", "--fixtures", str(fx)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Tercera revisión 1/2" in out
    assert "Primera vez" not in out
    assert "Segunda vez" not in out
    # Verificar que no modificó primera ni revisión
    assert json.loads((fx / "etiquetas_pares.jsonl").read_text())["etiqueta"] == "MATCH"
    assert json.loads((fx / "etiquetas_pares_revision.jsonl").read_text())["etiqueta"] == "NON_MATCH"
