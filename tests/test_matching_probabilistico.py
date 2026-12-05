import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching import load_rules
from scripts.matching.fs_model import load_fs_model
from scripts.matching.probabilistico import generate_probabilistic_candidates


def test_probabilistic_respects_a3_marketplace_and_human_rejections():
    rules = load_rules()
    model = load_fs_model()
    ti_gloria = "11111111-1111-1111-1111-111111111111"
    ti_own_t1 = "22222222-2222-2222-2222-222222222222"
    ti_own_t2 = "33333333-3333-3333-3333-333333333333"
    ti_own_mkt = "44444444-4444-4444-4444-444444444444"

    existing_tis = {
        ti_gloria: {
            "trade_item_id": ti_gloria, "brand": "gloria", "marca_madre": "gloria",
            "commercial_description": "Leche Evaporada Gloria Azul Lata 390g",
            "pack_units": 1, "presentation": "lata", "estado": "confirmado",
            "combo": False, "al_peso": False, "contenido_total": 390.0,
            "contenido_unidad_base": "g", "core_key": "azul evaporada leche",
        },
        ti_own_t1: {"trade_item_id": ti_own_t1, "brand": "gloria", "commercial_description": "Leche Evaporada Entera 390g", "pack_units": 1, "combo": False, "al_peso": False, "contenido_total": 390.0, "contenido_unidad_base": "g", "core_key": "entera evaporada leche"},
        ti_own_t2: {"trade_item_id": ti_own_t2, "brand": "gloria", "commercial_description": "Leche Evaporada 170g", "pack_units": 1, "combo": False, "al_peso": False, "contenido_total": 170.0, "contenido_unidad_base": "g", "core_key": "evaporada leche"},
        ti_own_mkt: {"trade_item_id": ti_own_mkt, "brand": "gloria", "commercial_description": "Leche Evaporada 390g", "pack_units": 1, "combo": False, "al_peso": False, "contenido_total": 390.0, "contenido_unidad_base": "g", "core_key": "evaporada leche"},
    }
    active_bridges = {
        ("metro", "m1"): {"trade_item_id": ti_gloria, "match_method": "N1"},
        ("tottus", "t_ok"): {"trade_item_id": ti_own_t1, "match_method": "PROVISIONAL"},
        ("tottus", "t_conflict"): {"trade_item_id": ti_own_t2, "match_method": "PROVISIONAL"},
        ("plazavea", "p_mkt"): {"trade_item_id": ti_own_mkt, "match_method": "PROVISIONAL"},
    }
    skus = [
        {"retailer": "tottus", "sku_id": "t_ok", "raw_name": "Leche Evaporada Azul Lata 390g", "brand": "GLORIA", "category_path": "/Lacteos", "gtin": None, "gtin_interno": False, "measurement_unit": "un", "mkt": False},
        # Conflicto de contenido (170g vs 390g) -> debe ser vetado por A3
        {"retailer": "tottus", "sku_id": "t_conflict", "raw_name": "Leche Evaporada Azul Lata 170g", "brand": "GLORIA", "category_path": "/Lacteos", "gtin": None, "gtin_interno": False, "measurement_unit": "un", "mkt": False},
        # Marketplace -> debe excluirse (§ 7.9)
        {"retailer": "plazavea", "sku_id": "p_mkt", "raw_name": "Leche Evaporada Azul Lata 390g", "brand": "GLORIA", "category_path": "/Lacteos", "gtin": None, "gtin_interno": False, "measurement_unit": "un", "mkt": True},
    ]

    cands = generate_probabilistic_candidates(
        skus,
        active_bridges=active_bridges,
        existing_trade_items=existing_tis,
        existing_gtins={},
        rejected_pairs=set(),
        idf={},
        rules=rules,
        model=model,
        retailer_filter=None,
    )
    assert len(cands) == 1
    assert cands[0]["sku_id"] == "t_ok"
    assert cands[0]["candidate_trade_item_id"] == ti_gloria
    assert cands[0]["reason"] == "abstencion_n3"

    # Si un humano ya rechazó (tottus, t_ok, ti_gloria), no debe reaparecer
    cands_after_rej = generate_probabilistic_candidates(
        skus,
        active_bridges=active_bridges,
        existing_trade_items=existing_tis,
        existing_gtins={},
        rejected_pairs={("tottus", "t_ok", ti_gloria)},
        idf={},
        rules=rules,
        model=model,
        retailer_filter=None,
    )
    assert cands_after_rej == []

    # Si el par ya está pendiente en match_review_queue, tampoco debe volver a proponerse
    cands_after_pending = generate_probabilistic_candidates(
        skus,
        active_bridges=active_bridges,
        existing_trade_items=existing_tis,
        existing_gtins={},
        rejected_pairs=set(),
        pending_pairs={("tottus", "t_ok", ti_gloria)},
        idf={},
        rules=rules,
        model=model,
        retailer_filter=None,
    )
    assert cands_after_pending == []


def test_enqueue_probabilistic_short_circuit_and_partial_cap(tmp_path: Path, monkeypatch):
    from scripts.matching import probabilistico as prob

    # Caso 1: pending_before >= max_pending -> short-circuit sin cargar fichas
    monkeypatch.setattr(
        prob,
        "_load_pending_probabilistic_pairs",
        lambda **kw: {("tottus", f"s{i}", f"ti{i}") for i in range(500)},
    )
    monkeypatch.setattr(
        prob,
        "load_catalog_with_fichas",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("No debe cargar fichas cuando está en tope")),
    )
    res_cap = prob.enqueue_probabilistic_candidates(tmp_path, max_pending=500, dry_run=True)
    assert res_cap["skipped_at_cap"] is True
    assert res_cap["candidates_generated"] == 0
    assert res_cap["pending_before"] == 500
    assert res_cap["pending_after"] == 500

    # Caso 2: pending_before = 498, max_pending = 500 -> limit efectivo = 2
    monkeypatch.setattr(
        prob,
        "_load_pending_probabilistic_pairs",
        lambda **kw: {("tottus", f"s{i}", f"ti{i}") for i in range(498)},
    )
    monkeypatch.setattr(prob, "load_catalog_with_fichas", lambda *a, **kw: [])
    monkeypatch.setattr(prob, "load_pg_state", lambda **kw: ({}, {}, {}))
    monkeypatch.setattr(prob, "_load_human_rejected_pairs", lambda **kw: set())
    captured: dict[str, int] = {}

    def _fake_gen(*args, **kwargs):
        captured["limit"] = kwargs["limit"]
        return []

    monkeypatch.setattr(prob, "generate_probabilistic_candidates", _fake_gen)
    res_part = prob.enqueue_probabilistic_candidates(tmp_path, limit=500, max_pending=500, dry_run=True)
    assert res_part["skipped_at_cap"] is False
    assert captured["limit"] == 2


def _make_dummy_cands(scores: list[float]) -> list[dict]:
    return [
        {
            "retailer": "tottus",
            "sku_id": f"sku_{i:03d}",
            "candidate_trade_item_id": f"ti_{i:03d}",
            "priority": s,
            "fs_score": s,
            "ml_score": s,
            "evidence": {},
        }
        for i, s in enumerate(scores)
    ]


def test_select_candidates_with_exploration_exploit_census_and_bounds() -> None:
    from scripts.matching.probabilistico import _select_candidates_with_exploration

    with __import__("pytest").raises(ValueError, match="explore_frac"):
        _select_candidates_with_exploration([], limit=5, explore_frac=-0.1)
    with __import__("pytest").raises(ValueError, match="explore_frac"):
        _select_candidates_with_exploration([], limit=5, explore_frac=1.2)

    # Census mode when len <= limit
    small = _make_dummy_cands([0.90, 0.75, 0.40])
    census = _select_candidates_with_exploration(small, limit=5, explore_frac=0.25, explore_seed=42)
    assert len(census) == 3
    assert [c["evidence"]["sampling_stratum"] for c in census] == [
        "census_b1_ge_85",
        "census_b2_70_85",
        "census_b4_lt_50",
    ]
    assert all(c["evidence"]["sampling_prob"] == 1.0 for c in census)

    # Exploit-only when explore_frac == 0.0
    many = _make_dummy_cands([0.95, 0.90, 0.80, 0.60, 0.40])
    exploit = _select_candidates_with_exploration(many, limit=3, explore_frac=0.0, explore_seed=42)
    assert len(exploit) == 3
    assert [c["sku_id"] for c in exploit] == ["sku_000", "sku_001", "sku_002"]
    assert all(c["evidence"]["sampling_stratum"] == "exploit_top" for c in exploit)
    assert all(c["evidence"]["sampling_prob"] == 1.0 for c in exploit)


def test_select_candidates_with_exploration_stratified_and_deterministic() -> None:
    from scripts.matching.probabilistico import _select_candidates_with_exploration

    # 16 candidates: top 6 exploited (limit=8, explore_frac=0.25 -> n_explore=2, n_exploit=6)
    # Remaining 10 in pool: 2 in b2_70_85, 4 in b3_50_70, 4 in b4_lt_50
    scores = [
        0.99, 0.98, 0.97, 0.96, 0.95, 0.94,  # top 6 -> exploit_top
        0.80, 0.75,                          # b2_70_85 (pool=2)
        0.65, 0.60, 0.55, 0.52,              # b3_50_70 (pool=4)
        0.45, 0.40, 0.35, 0.30,              # b4_lt_50 (pool=4)
    ]
    res1 = _select_candidates_with_exploration(_make_dummy_cands(scores), limit=8, explore_frac=0.25, explore_seed=42)
    res2 = _select_candidates_with_exploration(_make_dummy_cands(scores), limit=8, explore_frac=0.25, explore_seed=42)
    assert [c["sku_id"] for c in res1] == [c["sku_id"] for c in res2]
    assert len(res1) == 8

    exploit_rows = [c for c in res1 if c["evidence"]["sampling_stratum"] == "exploit_top"]
    explore_rows = [c for c in res1 if c["evidence"]["sampling_stratum"].startswith("explore_")]
    assert len(exploit_rows) == 6
    assert len(explore_rows) == 2
    # Remainder order is b3_50_70, b2_70_85, ... so 1 from b3_50_70 (prob=1/4=0.25) and 1 from b2_70_85 (prob=1/2=0.5)
    strata_probs = {c["evidence"]["sampling_stratum"]: c["evidence"]["sampling_prob"] for c in explore_rows}
    assert strata_probs == {"explore_b3_50_70": 0.25, "explore_b2_70_85": 0.5}
