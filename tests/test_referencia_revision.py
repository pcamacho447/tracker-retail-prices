"""Tests para scripts.referencia.revision."""

import json
from pathlib import Path
import pytest

from scripts.referencia.revision import seleccionar, main as revision_main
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
