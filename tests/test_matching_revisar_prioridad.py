from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching.prioridad_cola import filter_and_rank_queue
from scripts.matching.revisar import render_review_card, run_review_session


def test_filter_and_rank_excludes_marketplace_before_limit_and_prioritizes_inei_b4() -> None:
    # 60 ítems marketplace con priority=0.90 + 2 ítems propios con priority=0.80
    queue = [
        {
            "queue_id": i + 1,
            "retailer": "plazavea",
            "sku_id": f"mkt_{i}",
            "candidate_trade_item_id": f"ti_mkt_{i}",
            "reason": "codigo_con_conflicto",
            "priority": 0.90,
            "own_channel": "marketplace",
            "cand_is_marketplace": True,
            "cand_own_retailers": "",
            "cand_description": "Producto Marketplace",
            "evidence": {"guards": {"g_residuo": "c"}},
        }
        for i in range(60)
    ]
    queue.extend([
        {
            "queue_id": 1001,
            "retailer": "tottus",
            "sku_id": "t_longtail",
            "candidate_trade_item_id": "ti_longtail",
            "reason": "abstencion_n3",
            "priority": 0.85,
            "own_channel": "own",
            "cand_is_marketplace": False,
            "cand_own_retailers": "metro",
            "cand_description": "Adorno Navideño 1u",
            "evidence": {"ml_score": 0.85},
        },
        {
            "queue_id": 1002,
            "retailer": "tottus",
            "sku_id": "t_arroz",
            "candidate_trade_item_id": "ti_arroz",
            "reason": "abstencion_n3",
            "priority": 0.80,
            "own_channel": "own",
            "cand_is_marketplace": False,
            "cand_own_retailers": "metro,plazavea,wong",
            "cand_description": "Arroz Extra Costeño 5kg",
            "evidence": {"ml_score": 0.80},
        },
    ])
    prod_map = {
        ("tottus", "t_longtail"): {"raw_name": "Adorno Navideño 1u", "category_path": "/Hogar"},
        ("tottus", "t_arroz"): {"raw_name": "Arroz Extra Costeño Bolsa 5kg", "category_path": "/Abarrotes"},
    }
    signals = {
        "has_precios_data": False,
        "sku_stats": {},
        "ti_group_type": {"ti_arroz": "arroz"},
        "inei_weights": {"arroz": 0.105},
        "cg_rules": None,
    }

    selected, stats = filter_and_rank_queue(queue, prod_map, signals, exclude_marketplace=True, limit=2)
    assert stats["excluded_marketplace"] == 60
    assert stats["filtered_total"] == 2
    assert [r["sku_id"] for r in selected] == ["t_arroz", "t_longtail"]

    # Con exclude_marketplace=False vuelven los 60 marketplace
    selected_all, stats_all = filter_and_rank_queue(queue, prod_map, signals, exclude_marketplace=False, limit=62)
    assert stats_all["filtered_total"] == 62
    assert len(selected_all) == 62


def test_solo_residuo_filter_keeps_only_residuo_conflicts() -> None:
    queue = [
        {
            "queue_id": 1,
            "retailer": "plazavea",
            "sku_id": "p1",
            "candidate_trade_item_id": "ti1",
            "reason": "codigo_con_conflicto",
            "priority": 0.90,
            "own_channel": "own",
            "cand_is_marketplace": False,
            "cand_own_retailers": "metro",
            "evidence": {"guards": {"g_marca": "e", "g_contenido": "e", "g_residuo": "c"}},
        },
        {
            "queue_id": 2,
            "retailer": "plazavea",
            "sku_id": "p2",
            "candidate_trade_item_id": "ti2",
            "reason": "codigo_con_conflicto",
            "priority": 0.90,
            "own_channel": "own",
            "cand_is_marketplace": False,
            "cand_own_retailers": "metro",
            "evidence": {"guards": {"g_marca": "c", "g_contenido": "e", "g_residuo": "c"}},
        },
    ]
    signals = {"has_precios_data": False, "sku_stats": {}, "ti_group_type": {}, "inei_weights": {}, "cg_rules": None}
    selected, _ = filter_and_rank_queue(queue, {}, signals, solo_residuo=True, limit=10)
    assert [r["sku_id"] for r in selected] == ["p1"]


def test_render_review_card_displays_ml_score_and_impact_line() -> None:
    item = {
        "queue_id": 10,
        "retailer": "tottus",
        "sku_id": "t1",
        "candidate_trade_item_id": "ti1",
        "reason": "abstencion_n3",
        "priority": 0.88,
        "cand_description": "Arroz 5kg",
        "evidence": {"ml_score": 0.912},
        "impact": {
            "impact_score": 84.5,
            "es_marketplace_any": False,
            "inei_type_id": "arroz",
            "n_tiendas_propias_cand": 3,
            "dias_obs": 14,
            "tasa_cambio_precio": 0.2,
            "precio_med": 22.5,
        },
    }
    card = render_review_card(item, {"raw_name": "Arroz 5kg"}, {"raw_name": "Arroz 5kg"}, 1, 1)
    assert "ML=0.912" in card
    assert "Impacto: Score=84.5 | Canal=propio | INEI=arroz | Tiendas=3->4" in card


def test_run_review_session_resumen_does_not_prompt(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        "scripts.matching.revisar.fetch_pending_queue",
        lambda **k: [{
            "queue_id": 1, "retailer": "tottus", "sku_id": "t1",
            "candidate_trade_item_id": "ti1", "cand_rep_retailer": "metro", "cand_rep_sku_id": "m1",
            "reason": "abstencion_n3", "priority": 0.9, "own_channel": "own", "cand_is_marketplace": False,
            "cand_own_retailers": "metro", "evidence": {"fs_score": 5.0},
        }],
    )
    res = run_review_session(tmp_path, resumen=True, input_fn=lambda _: (_ for _ in ()).throw(AssertionError("No debe pedir input")))
    assert res["reviewed"] == 0
    assert res["summary"]["filtered_total"] == 1


def test_load_inei_weights_reads_real_config() -> None:
    from scripts.matching.prioridad_cola import _load_inei_weights

    weights = _load_inei_weights(ROOT_DIR)
    assert len(weights) == 25
    assert weights["arroz"] == 0.105


def test_load_ti_group_types_prefers_group_code_and_falls_back(tmp_path: Path) -> None:
    import polars as pl
    from scripts.matching.prioridad_cola import _load_ti_group_types

    id_dir = tmp_path / "data" / "tablas" / "identidad"
    id_dir.mkdir(parents=True)

    pl.DataFrame({"trade_item_id": ["ti1"], "comparison_group_id": ["cg1"]}).write_parquet(
        id_dir / "bridge_trade_item_comparison_group.parquet"
    )
    pl.DataFrame({"comparison_group_id": ["cg1"], "group_code": ["arroz:1000g"]}).write_parquet(
        id_dir / "dim_comparison_group.parquet"
    )
    assert _load_ti_group_types(tmp_path) == {"ti1": "arroz"}

    pl.DataFrame(
        {"comparison_group_id": ["cg1"], "comparability_rule": ['{"group_code": "azucar:1000g"}']}
    ).write_parquet(id_dir / "dim_comparison_group.parquet")
    assert _load_ti_group_types(tmp_path) == {"ti1": "azucar"}
