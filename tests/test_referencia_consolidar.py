"""Tests para scripts.referencia.consolidar y modo adjudicar."""

import json
from pathlib import Path
import pytest

from scripts.referencia.consolidar import etiquetas_vigentes, resumen_respuesta, main as consolidar_main
import scripts.referencia.etiquetar as etiquetar


def test_resumen_respuesta():
    r1 = {"etiqueta": "MATCH", "atributos": []}
    assert resumen_respuesta(r1) == "es el mismo artículo"

    r2 = {"etiqueta": "NON_MATCH", "atributos": ["variante", "contenido"]}
    assert resumen_respuesta(r2) == "no es el mismo artículo (cambia la variante y el peso o volumen)"

    r3 = {"etiqueta": "UNCERTAIN", "atributos": ["presentacion"]}
    assert resumen_respuesta(r3) == "no lo pudiste decidir (falta confirmar el envase)"


def test_adjudicar_exige_revision_completa(tmp_path):
    fx = tmp_path / "fixtures"
    fx.mkdir()
    (fx / "revision_pares.json").write_text(json.dumps({
        "items": [{"item_id": "R0001", "motivos": ["ninguna"]}, {"item_id": "R0002", "motivos": ["azar"]}]
    }) + "\n")
    # Solo R0001 tiene respuesta de revisión
    (fx / "etiquetas_pares_revision.jsonl").write_text(json.dumps({"item_id": "R0001", "etiqueta": "MATCH"}) + "\n")
    (fx / "etiquetas_pares.jsonl").write_text(json.dumps({"item_id": "R0001", "etiqueta": "MATCH"}) + "\n")

    rc = etiquetar.main(["pares", "--adjudicar", "--fixtures", str(fx)])
    assert rc == 1


def test_adjudicar_solo_desacuerdos_y_nota_obligatoria(tmp_path, monkeypatch, capsys):
    fx = tmp_path / "fixtures"
    fx.mkdir()
    items = [
        {"item_id": "R0001", "orden": 1, "a": {"retailer": "tottus", "raw_name": "A", "brand": "B"}, "b": {"retailer": "metro", "raw_name": "A", "brand": "B"}},
        {"item_id": "R0002", "orden": 2, "a": {"retailer": "tottus", "raw_name": "C", "brand": "D"}, "b": {"retailer": "metro", "raw_name": "C", "brand": "D"}},
        {"item_id": "R0003", "orden": 3, "a": {"retailer": "tottus", "raw_name": "E", "brand": "F"}, "b": {"retailer": "metro", "raw_name": "E", "brand": "F"}},
    ]
    (fx / "pares_entrenamiento.jsonl").write_text("\n".join(json.dumps(it) for it in items) + "\n")
    (fx / "revision_pares.json").write_text(json.dumps({
        "items": [
            {"item_id": "R0001", "motivos": ["ninguna"]},
            {"item_id": "R0002", "motivos": ["rapida"]},
            {"item_id": "R0003", "motivos": ["azar"]},
        ]
    }) + "\n")

    # Primera pasada
    (fx / "etiquetas_pares.jsonl").write_text("\n".join([
        json.dumps({"item_id": "R0001", "etiqueta": "MATCH", "atributos": []}),
        json.dumps({"item_id": "R0002", "etiqueta": "NON_MATCH", "atributos": ["variante"]}),
        json.dumps({"item_id": "R0003", "etiqueta": "MATCH", "atributos": []}),
    ]) + "\n")

    # Revisión: R0001 coincide (MATCH), R0002 difiere (MATCH vs NON_MATCH), R0003 coincide (MATCH)
    (fx / "etiquetas_pares_revision.jsonl").write_text("\n".join([
        json.dumps({"item_id": "R0001", "etiqueta": "MATCH", "atributos": []}),
        json.dumps({"item_id": "R0002", "etiqueta": "MATCH", "atributos": []}),
        json.dumps({"item_id": "R0003", "etiqueta": "MATCH", "atributos": []}),
    ]) + "\n")

    # Responder: para R0002: "s", nota vacía "", luego nota "revisé foto", luego q
    inputs = iter(["s", "", "revisé foto"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    rc = etiquetar.main(["pares", "--adjudicar", "--fixtures", str(fx)])
    assert rc == 0

    adj_path = fx / "etiquetas_pares_adjudicacion.jsonl"
    assert adj_path.exists()
    lines = [json.loads(l) for l in adj_path.read_text().splitlines() if l.strip()]
    assert len(lines) == 1
    assert lines[0]["item_id"] == "R0002"
    assert lines[0]["etiqueta"] == "MATCH"
    assert lines[0]["primera"] == "NON_MATCH"
    assert lines[0]["segunda"] == "MATCH"
    assert lines[0]["nota"] == "revisé foto"


def test_etiquetas_vigentes_fuentes(tmp_path):
    fx = tmp_path / "fixtures"
    fx.mkdir()
    items = [
        {"item_id": f"R000{i}", "orden": i, "a": {"retailer": "tottus", "raw_name": f"P{i}", "brand": "B"}, "b": {"retailer": "metro", "raw_name": f"P{i}", "brand": "B"}}
        for i in range(1, 6)
    ]
    (fx / "pares_entrenamiento.jsonl").write_text("\n".join(json.dumps(it) for it in items) + "\n")

    # 1. R0001: en cola de revisión, desacuerdo y adjudicado -> fuente adjudicacion
    # 2. R0002: en cola de revisión, coincide con primera pasada -> fuente revision
    # 3. R0003: en cola de revisión, sin respuesta de revisión -> fuente pendiente
    # 4. R0004: en cola de revisión, difiere pero sin adjudicación -> fuente pendiente
    # 5. R0005: no está en cola de revisión -> fuente primera
    (fx / "revision_pares.json").write_text(json.dumps({
        "items": [
            {"item_id": "R0001", "motivos": ["ninguna"]},
            {"item_id": "R0002", "motivos": ["azar"]},
            {"item_id": "R0003", "motivos": ["rapida"]},
            {"item_id": "R0004", "motivos": ["ninguna"]},
        ]
    }) + "\n")

    (fx / "etiquetas_pares.jsonl").write_text("\n".join([
        json.dumps({"item_id": "R0001", "etiqueta": "NON_MATCH", "atributos": ["variante"]}),
        json.dumps({"item_id": "R0002", "etiqueta": "MATCH", "atributos": []}),
        json.dumps({"item_id": "R0003", "etiqueta": "MATCH", "atributos": []}),
        json.dumps({"item_id": "R0004", "etiqueta": "MATCH", "atributos": []}),
        json.dumps({"item_id": "R0005", "etiqueta": "MATCH", "atributos": []}),
    ]) + "\n")

    (fx / "etiquetas_pares_revision.jsonl").write_text("\n".join([
        json.dumps({"item_id": "R0001", "etiqueta": "MATCH", "atributos": []}),
        json.dumps({"item_id": "R0002", "etiqueta": "MATCH", "atributos": []}),
        # R0003 falta
        json.dumps({"item_id": "R0004", "etiqueta": "NON_MATCH", "atributos": ["tipo"]}),
    ]) + "\n")

    (fx / "etiquetas_pares_adjudicacion.jsonl").write_text("\n".join([
        json.dumps({"item_id": "R0001", "etiqueta": "MATCH", "atributos": [], "nota": "ok"}),
    ]) + "\n")

    vig = etiquetas_vigentes(fx)
    assert vig["R0001"]["fuente"] == "adjudicacion"
    assert vig["R0001"]["etiqueta"] == "MATCH"

    assert vig["R0002"]["fuente"] == "revision"
    assert vig["R0002"]["etiqueta"] == "MATCH"

    assert vig["R0003"]["fuente"] == "pendiente"
    assert vig["R0003"]["etiqueta"] is None

    assert vig["R0004"]["fuente"] == "pendiente"
    assert vig["R0004"]["etiqueta"] is None

    assert vig["R0005"]["fuente"] == "primera"
    assert vig["R0005"]["etiqueta"] == "MATCH"


def test_consolidar_cli_sin_nombres(tmp_path, capsys):
    fx = tmp_path / "fixtures"
    fx.mkdir()
    items = [
        {"item_id": "R0001", "orden": 1, "a": {"retailer": "tottus", "raw_name": "NombreSecreto1", "brand": "B"}, "b": {"retailer": "metro", "raw_name": "NombreSecreto2", "brand": "B"}},
    ]
    (fx / "pares_entrenamiento.jsonl").write_text("\n".join(json.dumps(it) for it in items) + "\n")
    (fx / "revision_pares.json").write_text(json.dumps({
        "items": [{"item_id": "R0001", "motivos": ["ninguna"]}]
    }) + "\n")
    (fx / "etiquetas_pares.jsonl").write_text(json.dumps({"item_id": "R0001", "etiqueta": "MATCH", "atributos": []}) + "\n")

    rc = consolidar_main(["--fixtures", str(fx)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "NombreSecreto1" not in out
    assert "NombreSecreto2" not in out
