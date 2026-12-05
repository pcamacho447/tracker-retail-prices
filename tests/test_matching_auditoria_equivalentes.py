from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching.auditar_equivalentes import analyze_group_outliers


def test_analyze_group_outliers_mad_floor_and_severity() -> None:
    rows = [
        {"group_code": "arroz:extra:1kg", "retailer": "metro", "sku_id": "m1", "raw_name": "Arroz 1kg", "precio_por_unidad_base": 4.50, "es_marca_propia": False},
        {"group_code": "arroz:extra:1kg", "retailer": "wong", "sku_id": "w1", "raw_name": "Arroz 1kg", "precio_por_unidad_base": 4.60, "es_marca_propia": False},
        {"group_code": "arroz:extra:1kg", "retailer": "tottus", "sku_id": "t1", "raw_name": "Arroz 1kg", "precio_por_unidad_base": 4.55, "es_marca_propia": False},
        # Marca propia 12% más barata -> NO debe disparar outlier por MAD=0
        {"group_code": "arroz:extra:1kg", "retailer": "plazavea", "sku_id": "p1", "raw_name": "Arroz Bell's 1kg", "precio_por_unidad_base": 3.95, "es_marca_propia": True},
        # Outlier crítico 5x más caro
        {"group_code": "arroz:extra:1kg", "retailer": "wong", "sku_id": "w_err", "raw_name": "Arroz Error 1kg", "precio_por_unidad_base": 25.00, "es_marca_propia": False},
    ]
    res = analyze_group_outliers(rows)
    assert res["n_groups_evaluated"] == 1
    assert res["n_grupos_con_outliers"] == 1
    assert res["n_skus_outlier"] == 1
    assert res["n_critical"] == 1
    assert res["outliers"][0]["sku_id"] == "w_err"
