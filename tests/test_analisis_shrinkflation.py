from __future__ import annotations

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.analisis.shrinkflation import detect_shrinkflation_events


def test_detect_shrinkflation_grammage_reduction() -> None:
    events = [
        {"dt": "2026-11-01", "sku_id": "sku_arroz", "contenido_total": 1000.0, "precio": 4.50},
        {"dt": "2026-11-20", "sku_id": "sku_arroz", "contenido_total": 900.0, "precio": 4.50},
    ]
    alerts = detect_shrinkflation_events(events)
    assert len(alerts) == 1
    assert alerts[0]["delta_contenido_pct"] == -10.0
    assert alerts[0]["alza_precio_unitario_pct"] > 10.0


def test_shrinkflation_ignores_large_pack_jumps_and_proportional_discounts() -> None:
    events = [
        # Salto de formato 1000g -> 500g (-50%, fuera del rango 3-25%)
        {"dt": "2026-11-01", "sku_id": "sku_pack", "contenido_total": 1000.0, "precio": 10.0},
        {"dt": "2026-11-10", "sku_id": "sku_pack", "contenido_total": 500.0, "precio": 6.0},
        # Reducción proporcional de precio 1000g S/ 10 -> 900g S/ 9 (alza unitaria 0%)
        {"dt": "2026-11-01", "sku_id": "sku_fair", "contenido_total": 1000.0, "precio": 10.0},
        {"dt": "2026-11-10", "sku_id": "sku_fair", "contenido_total": 900.0, "precio": 9.0},
        # Reducción real 400g -> 360g (-10%) con precio subiendo de 4.0 a 4.2 (+16.67% unitario)
        {"dt": "2026-11-15", "retailer": "metro", "sku_id": "sku_leche", "contenido_total": 360.0, "precio": 4.20},
        {"dt": "2026-11-01", "retailer": "metro", "sku_id": "sku_leche", "contenido_total": 400.0, "precio": 4.00},
    ]
    alerts = detect_shrinkflation_events(events)
    assert len(alerts) == 1
    assert alerts[0]["sku_id"] == "sku_leche"
    assert alerts[0]["delta_contenido_pct"] == -10.0
    assert alerts[0]["alza_precio_unitario_pct"] > 5.0
