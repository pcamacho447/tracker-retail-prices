from __future__ import annotations

import json
from datetime import date
from pathlib import Path
import sys

import duckdb
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.analisis.canasta_ponderada import (
    calcular_costo_canasta_ponderada,
    comparar_canasta_lider_vs_propia,
)


def test_canasta_inei_weights_sum_to_one() -> None:
    config = json.loads(Path("config/analisis/canasta_inei.json").read_text(encoding="utf-8"))
    assert len(config["items"]) >= 25
    total_weight = sum(item["peso_relativo"] for item in config["items"])
    assert round(total_weight, 4) == 1.0000
    comp_types = {
        t["type_id"]
        for t in json.loads(Path("config/matching/comparacion.json").read_text(encoding="utf-8"))["tipos"]
    }
    for item in config["items"]:
        assert item["type_id"] in comp_types
        assert item["peso_relativo"] > 0
        assert item["cantidad_mensual_hogar"] > 0


def test_calculo_costo_canasta_mock() -> None:
    precios_tienda = {"arroz": 3.50, "aceite_cocina": 7.00, "leche_evaporada": 4.00}
    costo = calcular_costo_canasta_ponderada(precios_tienda)
    assert costo > 0.0
    assert calcular_costo_canasta_ponderada({}) == 0.0


def test_comparar_canasta_lider_vs_propia_duckdb() -> None:
    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE equivalentes (
            dt DATE,
            retailer VARCHAR,
            group_code VARCHAR,
            marca_norm VARCHAR,
            precio_por_unidad_base DOUBLE
        );
        INSERT INTO equivalentes VALUES
            ('2026-11-26', 'plazavea', 'arroz:extra:750_1050g', 'costeno', 5.00),
            ('2026-11-26', 'plazavea', 'arroz:extra:750_1050g', 'bells', 3.80),
            ('2026-11-26', 'plazavea', 'aceite_cocina:vegetal:750_1050ml', 'primor', 9.00),
            ('2026-11-26', 'plazavea', 'aceite_cocina:vegetal:750_1050ml', 'bells', 7.20),
            ('2026-11-26', 'metro', 'arroz:extra:750_1050g', 'costeno', 5.40),
            ('2026-11-26', 'metro', 'arroz:extra:750_1050g', 'metro', 4.50);
        """
    )
    res = comparar_canasta_lider_vs_propia(con, dt=date(2026, 11, 26))
    pv = next(r for r in res if r["retailer"] == "plazavea")
    assert pv["costo_lider"] > pv["costo_propia"] > 0
    assert pv["ahorro_pct"] > 15.0
