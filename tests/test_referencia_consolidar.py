"""Tests para scripts.referencia.consolidar y modo adjudicar."""

import json
from pathlib import Path
import pytest

from scripts.referencia.consolidar import (
    etiquetas_vigentes,
    grupos_y_respuestas,
    resumen_respuesta,
    main as consolidar_main,
)
import scripts.referencia.etiquetar as etiquetar


def test_resumen_respuesta():
    r1 = {"etiqueta": "MATCH", "atributos": []}
    assert resumen_respuesta(r1) == "es el mismo artículo"

    r2 = {"etiqueta": "NON_MATCH", "atributos": ["variante", "contenido"]}
    assert resumen_respuesta(r2) == "no es el mismo artículo (cambia la variante y el peso o volumen)"

    r3 = {"etiqueta": "UNCERTAIN", "atributos": ["presentacion"]}
    assert resumen_respuesta(r3) == "no lo pudiste decidir (falta confirmar el envase)"


def test_decision_exige_tercera_completa(tmp_path, capsys):
    fx = tmp_path / "fixtures"
    fx.mkdir()
    items = [{"item_id": "R0001", "rep_of": None, "a": {"raw_name": "A"}, "b": {"raw_name": "B"}}]
    (fx / "pares_entrenamiento.jsonl").write_text(json.dumps(items[0]) + "\n")
    (fx / "etiquetas_pares.jsonl").write_text(json.dumps({"item_id": "R0001", "etiqueta": "MATCH"}) + "\n")
    (fx / "revision_pares.json").write_text(json.dumps({"items": [{"item_id": "R0001"}]}) + "\n")
    (fx / "etiquetas_pares_revision.jsonl").write_text(json.dumps({"item_id": "R0001", "etiqueta": "MATCH"}) + "\n")

    # Sin tercera_pares.json -> sale 1 y muestra mensaje
    rc1 = etiquetar.main(["pares", "--adjudicar", "--fixtures", str(fx)])
    assert rc1 == 1
    out1 = capsys.readouterr().out
    assert "Primero termina la tercera revisión: make tercera-revision." in out1

    # Con tercera_pares.json pero sin respuestas en tercera -> sale 1
    (fx / "tercera_pares.json").write_text(json.dumps({"items": [{"item_id": "R0001"}]}) + "\n")
    rc2 = etiquetar.main(["pares", "--adjudicar", "--fixtures", str(fx)])
    assert rc2 == 1
    out2 = capsys.readouterr().out
    assert "Primero termina la tercera revisión: make tercera-revision." in out2


def test_decision_cola_por_grupos(tmp_path, monkeypatch, capsys):
    fx = tmp_path / "fixtures"
    fx.mkdir()
    items = [
        {"item_id": "R0001", "rep_of": None, "a": {"retailer": "tottus", "raw_name": "Prod 1 A", "brand": "B1"}, "b": {"retailer": "metro", "raw_name": "Prod 1 B", "brand": "B1"}},
        {"item_id": "R0002", "rep_of": None, "a": {"retailer": "tottus", "raw_name": "Prod 2 A", "brand": "B2"}, "b": {"retailer": "metro", "raw_name": "Prod 2 B", "brand": "B2"}},
        {"item_id": "R0003", "rep_of": None, "a": {"retailer": "tottus", "raw_name": "Prod 3 A", "brand": "B3"}, "b": {"retailer": "metro", "raw_name": "Prod 3 B", "brand": "B3"}},
        {"item_id": "R0004", "rep_of": "R0003", "a": {"retailer": "tottus", "raw_name": "Prod 3 A", "brand": "B3"}, "b": {"retailer": "metro", "raw_name": "Prod 3 B", "brand": "B3"}},
    ]
    (fx / "pares_entrenamiento.jsonl").write_text("\n".join(json.dumps(it) for it in items) + "\n")
    (fx / "revision_pares.json").write_text(json.dumps({"items": [{"item_id": "R0001"}, {"item_id": "R0002"}]}) + "\n")
    (fx / "tercera_pares.json").write_text(json.dumps({"items": [{"item_id": "R0001"}, {"item_id": "R0002"}]}) + "\n")

    (fx / "etiquetas_pares.jsonl").write_text("\n".join([
        json.dumps({"item_id": "R0001", "etiqueta": "MATCH", "ts": "2026-11-18T10:00:00-05:00"}),
        json.dumps({"item_id": "R0002", "etiqueta": "MATCH", "ts": "2026-11-18T10:01:00-05:00"}),
        json.dumps({"item_id": "R0003", "etiqueta": "MATCH", "ts": "2026-11-18T10:02:00-05:00"}),
        json.dumps({"item_id": "R0004", "etiqueta": "NON_MATCH", "ts": "2026-11-18T10:03:00-05:00"}),
    ]) + "\n")
    (fx / "etiquetas_pares_revision.jsonl").write_text("\n".join([
        json.dumps({"item_id": "R0001", "etiqueta": "NON_MATCH", "ts": "2026-11-18T11:00:00-05:00"}),
        json.dumps({"item_id": "R0002", "etiqueta": "MATCH", "ts": "2026-11-18T11:01:00-05:00"}),
    ]) + "\n")
    (fx / "etiquetas_pares_tercera.jsonl").write_text("\n".join([
        json.dumps({"item_id": "R0001", "etiqueta": "NON_MATCH", "ts": "2026-11-18T12:00:00-05:00"}),
        json.dumps({"item_id": "R0002", "etiqueta": "MATCH", "ts": "2026-11-18T12:01:00-05:00"}),
    ]) + "\n")

    # Hay 2 grupos en desacuerdo: R0001 y R0003 (con R0004). Total cola = 2
    # El primer item que aparezca: si es R0003, muestra "Este par te apareció dos veces"
    monkeypatch.setattr("builtins.input", lambda prompt="": "q")
    rc = etiquetar.main(["pares", "--adjudicar", "--fixtures", str(fx)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Decisión 1/2" in out


def test_decision_registro_por_id_y_nota(tmp_path, monkeypatch):
    fx = tmp_path / "fixtures"
    fx.mkdir()
    items = [
        {"item_id": "R0001", "rep_of": None, "a": {"retailer": "tottus", "raw_name": "Arroz 1kg", "brand": "B"}, "b": {"retailer": "metro", "raw_name": "Arroz 1kg", "brand": "B"}},
        {"item_id": "R0002", "rep_of": "R0001", "a": {"retailer": "tottus", "raw_name": "Arroz 1kg", "brand": "B"}, "b": {"retailer": "metro", "raw_name": "Arroz 1kg", "brand": "B"}},
    ]
    (fx / "pares_entrenamiento.jsonl").write_text("\n".join(json.dumps(it) for it in items) + "\n")
    (fx / "revision_pares.json").write_text(json.dumps({"items": []}) + "\n")
    (fx / "tercera_pares.json").write_text(json.dumps({"items": []}) + "\n")
    (fx / "etiquetas_pares_revision.jsonl").write_text("")
    (fx / "etiquetas_pares_tercera.jsonl").write_text("")

    (fx / "etiquetas_pares.jsonl").write_text("\n".join([
        json.dumps({"item_id": "R0001", "etiqueta": "MATCH", "ts": "2026-11-18T10:00:00-05:00"}),
        json.dumps({"item_id": "R0002", "etiqueta": "NON_MATCH", "ts": "2026-11-18T10:01:00-05:00"}),
    ]) + "\n")

    inputs = iter(["a", "nota con a", "s", "", "nota final obligatoria", "q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    rc = etiquetar.main(["pares", "--adjudicar", "--fixtures", str(fx)])
    assert rc == 0
    adj_path = fx / "etiquetas_pares_adjudicacion.jsonl"
    lines = [json.loads(l) for l in adj_path.read_text().splitlines() if l.strip()]
    assert len(lines) == 2
    assert lines[0]["item_id"] == "R0001"
    assert lines[1]["item_id"] == "R0002"
    assert lines[0]["ts"] == lines[1]["ts"]
    assert lines[0]["grupo"] == ["R0001", "R0002"]
    assert lines[1]["grupo"] == ["R0001", "R0002"]
    assert lines[0]["nota"] == "nota con a · nota final obligatoria"
    assert lines[1]["nota"] == "nota con a · nota final obligatoria"
    assert lines[0]["respuestas"] == lines[1]["respuestas"]


def test_decision_deshacer_anula_el_grupo(tmp_path, monkeypatch):
    fx = tmp_path / "fixtures"
    fx.mkdir()
    items = [
        {"item_id": "R0002", "rep_of": None, "a": {"retailer": "tottus", "raw_name": "Arroz 1kg", "brand": "B"}, "b": {"retailer": "metro", "raw_name": "Arroz 1kg", "brand": "B"}},
        {"item_id": "R0001", "rep_of": "R0002", "a": {"retailer": "tottus", "raw_name": "Arroz 1kg", "brand": "B"}, "b": {"retailer": "metro", "raw_name": "Arroz 1kg", "brand": "B"}},
        {"item_id": "R0003", "rep_of": None, "a": {"retailer": "tottus", "raw_name": "Fideos 500g", "brand": "F"}, "b": {"retailer": "metro", "raw_name": "Fideos 500g", "brand": "F"}},
    ]
    (fx / "pares_entrenamiento.jsonl").write_text("\n".join(json.dumps(it) for it in items) + "\n")
    (fx / "revision_pares.json").write_text(json.dumps({"items": [{"item_id": "R0003"}]}) + "\n")
    (fx / "tercera_pares.json").write_text(json.dumps({"items": [{"item_id": "R0003"}]}) + "\n")
    (fx / "etiquetas_pares_revision.jsonl").write_text(
        json.dumps({"item_id": "R0003", "etiqueta": "NON_MATCH", "ts": "2026-11-18T11:00:00-05:00"}) + "\n"
    )
    (fx / "etiquetas_pares_tercera.jsonl").write_text(
        json.dumps({"item_id": "R0003", "etiqueta": "NON_MATCH", "ts": "2026-11-18T12:00:00-05:00"}) + "\n"
    )

    (fx / "etiquetas_pares.jsonl").write_text("\n".join([
        json.dumps({"item_id": "R0002", "etiqueta": "MATCH", "ts": "2026-11-18T10:00:00-05:00"}),
        json.dumps({"item_id": "R0001", "etiqueta": "NON_MATCH", "ts": "2026-11-18T10:01:00-05:00"}),
        json.dumps({"item_id": "R0003", "etiqueta": "MATCH", "ts": "2026-11-18T10:02:00-05:00"}),
    ]) + "\n")

    # Hay 2 grupos en desacuerdo: R0002 (con repeticion R0001) y R0003.
    # Por stable_key, R0002 se muestra primero.
    # En el primer par responde "s", nota obligatoria "nota".
    # En el segundo par responde "u", luego "q".
    inputs = iter(["s", "nota", "u", "q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    rc = etiquetar.main(["pares", "--adjudicar", "--fixtures", str(fx)])
    assert rc == 0
    adj_path = fx / "etiquetas_pares_adjudicacion.jsonl"
    lines = [json.loads(l) for l in adj_path.read_text().splitlines() if l.strip()]
    assert len(lines) == 4
    assert lines[0]["item_id"] == "R0002" and not lines[0].get("anulada")
    assert lines[1]["item_id"] == "R0001" and not lines[1].get("anulada")
    assert lines[2]["item_id"] == "R0002" and lines[2].get("anulada")
    assert lines[3]["item_id"] == "R0001" and lines[3].get("anulada")


def test_etiquetas_vigentes_fuentes(tmp_path):
    fx = tmp_path / "fixtures"
    fx.mkdir()
    items = [
        {"item_id": f"R000{i}", "orden": i, "rep_of": None, "a": {"retailer": "tottus", "raw_name": f"P{i}", "brand": "B"}, "b": {"retailer": "metro", "raw_name": f"P{i}", "brand": "B"}}
        for i in range(1, 6)
    ]
    (fx / "pares_entrenamiento.jsonl").write_text("\n".join(json.dumps(it) for it in items) + "\n")
    (fx / "revision_pares.json").write_text(json.dumps({
        "items": [{"item_id": "R0001"}, {"item_id": "R0002"}, {"item_id": "R0003"}, {"item_id": "R0004"}]
    }) + "\n")
    (fx / "tercera_pares.json").write_text(json.dumps({
        "items": [{"item_id": "R0003"}]
    }) + "\n")

    (fx / "etiquetas_pares.jsonl").write_text("\n".join([
        json.dumps({"item_id": "R0001", "etiqueta": "MATCH", "ts": "2026-11-18T10:00:00"}),
        json.dumps({"item_id": "R0002", "etiqueta": "MATCH", "ts": "2026-11-18T10:01:00"}),
        json.dumps({"item_id": "R0003", "etiqueta": "MATCH", "ts": "2026-11-18T10:02:00"}),
        json.dumps({"item_id": "R0004", "etiqueta": "MATCH", "ts": "2026-11-18T10:03:00"}),
        json.dumps({"item_id": "R0005", "etiqueta": "MATCH", "ts": "2026-11-18T10:04:00"}),
    ]) + "\n")
    (fx / "etiquetas_pares_revision.jsonl").write_text("\n".join([
        json.dumps({"item_id": "R0001", "etiqueta": "NON_MATCH", "ts": "2026-11-18T11:00:00"}),
        json.dumps({"item_id": "R0002", "etiqueta": "NON_MATCH", "ts": "2026-11-18T11:01:00"}),
        json.dumps({"item_id": "R0003", "etiqueta": "MATCH", "ts": "2026-11-18T11:02:00"}),
        json.dumps({"item_id": "R0004", "etiqueta": "MATCH", "ts": "2026-11-18T11:03:00"}),
    ]) + "\n")
    (fx / "etiquetas_pares_adjudicacion.jsonl").write_text("\n".join([
        json.dumps({"item_id": "R0001", "etiqueta": "MATCH", "ts": "2026-11-18T12:00:00"}),
    ]) + "\n")

    vig = etiquetas_vigentes(fx)
    assert vig["R0001"]["fuente"] == "adjudicacion"
    assert vig["R0001"]["motivo_pendiente"] is None

    assert vig["R0002"]["fuente"] == "pendiente"
    assert vig["R0002"]["motivo_pendiente"] == "desacuerdo"

    assert vig["R0003"]["fuente"] == "pendiente"
    assert vig["R0003"]["motivo_pendiente"] == "falta_respuesta"

    assert vig["R0004"]["fuente"] == "acuerdo"
    assert vig["R0004"]["motivo_pendiente"] is None

    assert vig["R0005"]["fuente"] == "primera"
    assert vig["R0005"]["motivo_pendiente"] is None

    (fx / "tercera_pares.json").unlink()
    vig2 = etiquetas_vigentes(fx)
    assert vig2["R0003"]["fuente"] == "acuerdo"


def test_consolidar_cli_sin_nombres(tmp_path, capsys):
    fx = tmp_path / "fixtures"
    fx.mkdir()
    items = [
        {"item_id": "R0001", "orden": 1, "rep_of": None, "a": {"retailer": "tottus", "raw_name": "NombreSecreto1", "brand": "B"}, "b": {"retailer": "metro", "raw_name": "NombreSecreto2", "brand": "B"}},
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
    assert "Etiquetas vigentes por fuente:" in out
    assert "Motivo de pendientes:" in out
    assert "Cambio entre primera y revisión:" in out
