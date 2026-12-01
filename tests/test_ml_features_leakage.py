"""Pruebas unitarias puras (sin dependencias ML) para features y guardas anti-leakage."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from scripts.matching import load_rules
from scripts.matching.comparador import compare_extracted_v1
from scripts.matching.extractor import CompiledRules, extract_record_v1
from scripts.ml.features import (
    ALL_FEATURES,
    CATEGORICAL_FEATURES,
    FORBIDDEN_FEATURES,
    NUMERIC_FEATURES,
    assert_no_split_leakage,
    assert_oof_fold_integrity,
    build_pair_text,
    canonical_pair_key,
    extract_pair_features_for_inference,
    load_split_datasets,
    normalized_train_weights,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures" / "matching"


def test_feature_schema_excludes_forbidden_columns() -> None:
    expected_cat = (
        "g_marca",
        "g_contenido",
        "g_pack",
        "g_nucleo",
        "g_envase",
        "g_cabeza",
        "g_residuo",
        "categoria",
        "pareja_tiendas",
    )
    expected_num = (
        "tfidf",
        "jaccard",
        "jaro_winkler",
        "ratio_longitud_nombre",
        "overlap_tokens",
        "ratio_contenido_num",
        "contenido_disponible",
        "cosine_sim_siamese",
    )
    assert CATEGORICAL_FEATURES == expected_cat
    assert NUMERIC_FEATURES == expected_num
    assert ALL_FEATURES == expected_cat + expected_num
    assert FORBIDDEN_FEATURES.isdisjoint(set(ALL_FEATURES))
    for col in ("gtin", "gtin_interno", "comparte_codigo", "codigos_distintos", "rep_of"):
        assert col in FORBIDDEN_FEATURES


def test_canonical_pair_key_is_symmetric() -> None:
    a = {"retailer": "plazavea", "sku_id": "101"}
    b = {"retailer": "metro", "sku_id": "202"}
    assert canonical_pair_key(a, b) == canonical_pair_key(b, a)


def test_load_split_datasets_and_no_leakage_on_real_fixtures() -> None:
    splits = load_split_datasets(FIXTURES_DIR)
    assert len(splits["entrenamiento"]) == 388
    assert len(splits["calibracion"]) == 239
    assert len(splits["test"]) == 568

    assert_no_split_leakage(splits, feature_columns=list(ALL_FEATURES))

    for div, rows in splits.items():
        for r in rows:
            assert not r.get("rep_of"), f"rep_of encontrado en {div}"
            assert r["etiqueta"] in ("MATCH", "NON_MATCH")
            assert r["y"] in (0, 1)
            for c in CATEGORICAL_FEATURES:
                assert isinstance(r[c], str) and r[c] != ""
            for n in NUMERIC_FEATURES:
                if n == "cosine_sim_siamese":
                    continue
                val = r[n]
                assert isinstance(val, (int, float))
                assert val == val  # no NaN
            assert r["contenido_disponible"] in (0, 1)
            assert isinstance(r["text_a"], str) and isinstance(r["text_b"], str)


def test_assert_no_split_leakage_detects_overlap_and_swapped_pairs() -> None:
    p1 = {"item_id": "A1", "rep_of": None, "a": {"retailer": "metro", "sku_id": "1"}, "b": {"retailer": "wong", "sku_id": "2"}}
    p1_swapped = {"item_id": "B1", "rep_of": None, "a": {"retailer": "wong", "sku_id": "2"}, "b": {"retailer": "metro", "sku_id": "1"}}
    p2 = {"item_id": "C1", "rep_of": None, "a": {"retailer": "tottus", "sku_id": "3"}, "b": {"retailer": "metro", "sku_id": "4"}}

    with pytest.raises(ValueError, match="solapamiento"):
        assert_no_split_leakage({"entrenamiento": [p1], "calibracion": [p1_swapped], "test": [p2]})


def test_assert_no_split_leakage_detects_rep_of_and_forbidden_features() -> None:
    p1 = {"item_id": "A1", "rep_of": "R0001", "a": {"retailer": "metro", "sku_id": "1"}, "b": {"retailer": "wong", "sku_id": "2"}}
    with pytest.raises(ValueError, match="rep_of"):
        assert_no_split_leakage({"entrenamiento": [p1], "calibracion": [], "test": []})

    p_ok = {"item_id": "A1", "rep_of": None, "a": {"retailer": "metro", "sku_id": "1"}, "b": {"retailer": "wong", "sku_id": "2"}}
    with pytest.raises(ValueError, match="prohibidas"):
        assert_no_split_leakage(
            {"entrenamiento": [p_ok], "calibracion": [], "test": []},
            feature_columns=["g_marca", "gtin"],
        )


def test_assert_oof_fold_integrity() -> None:
    assert_oof_fold_integrity([0, 1, 2, 0, 1, 2], n_samples=6, n_splits=3)
    with pytest.raises(ValueError):
        assert_oof_fold_integrity([0, 1, 0, 1], n_samples=5, n_splits=2)
    with pytest.raises(ValueError):
        assert_oof_fold_integrity([0, 0, 0, 0], n_samples=4, n_splits=2)


def test_normalized_train_weights_positive_and_balanced() -> None:
    splits = load_split_datasets(FIXTURES_DIR)
    weights = normalized_train_weights(splits["entrenamiento"])
    assert len(weights) == len(splits["entrenamiento"])
    assert all(w > 0.0 for w in weights)


def test_extract_pair_features_for_inference_handles_missing_and_multi_retailer() -> None:
    compiled = CompiledRules(load_rules())
    rec: dict[str, Any] = {
        "retailer": "tottus",
        "sku_id": "999",
        "raw_name": "Leche Gloria Azul Tarro 400g",
        "brand": "GLORIA",
        "departamento": "Abarrotes",
        "measurement_unit": "un",
        "mkt": False,
        "gtin": None,
        "gtin_interno": False,
    }
    ext_a = extract_record_v1(rec["raw_name"], rec["brand"], rec["measurement_unit"], compiled)
    ti_ext_b: dict[str, Any] = {
        "marca_norm": "gloria",
        "marca_madre": "gloria",
        "brand_norm": "",
        "name_norm": "leche gloria azul tarro",
        "core_tokens": ["leche", "azul", "tarro"],
        "core_key": "azul leche tarro",
        "head": "leche",
        "contenido_estado": "missing",
        "contenido_total": None,
        "contenido_unidad_base": None,
        "unidades_estado": "ok",
        "unidades": 1,
        "envase": "lata",
        "combo": False,
        "al_peso": False,
        "canon": "gloria azul leche tarro",
    }
    side_a = {"retailer": "tottus", "sku_id": "999", "mkt": False, "gtin": None, "gtin_interno": False}
    side_b = {"retailer": "_canonical_", "sku_id": "ti-1", "mkt": False, "gtin": None, "gtin_interno": False}
    guards = compare_extracted_v1(side_a, ext_a, side_b, ti_ext_b, compiled)

    feats = extract_pair_features_for_inference(
        rec,
        ext_a,
        ti_ext_b,
        other_retailers={"metro", "wong"},
        guards=guards,
        tfidf=0.82,
    )
    for c in CATEGORICAL_FEATURES:
        assert isinstance(feats[c], str) and feats[c] != ""
    assert feats["contenido_disponible"] == 0
    assert feats["ratio_contenido_num"] == 0.0
    assert 0.0 <= feats["jaro_winkler"] <= 1.0
    assert isinstance(build_pair_text(rec["raw_name"], rec["brand"], ext_a), str)


def test_probabilistico_fs_default_does_not_import_ml_libs() -> None:
    import sys

    from scripts.matching import load_rules
    from scripts.matching.fs_model import load_fs_model
    from scripts.matching.probabilistico import generate_probabilistic_candidates

    _ = generate_probabilistic_candidates(
        [],
        active_bridges={},
        existing_trade_items={},
        existing_gtins={},
        rejected_pairs=set(),
        idf={},
        rules=load_rules(),
        model=load_fs_model(),
        scorer="fs",
    )
    for mod in ("xgboost", "catboost", "tensorflow", "sklearn"):
        assert mod not in sys.modules, f"{mod} no debe importarse con scorer='fs'"


def test_probabilistico_pluggable_ml_scorer_respects_a3_and_keeps_n3_off() -> None:
    from scripts.matching import load_rules
    from scripts.matching.fs_model import load_fs_model
    from scripts.matching.probabilistico import generate_probabilistic_candidates

    class DummyMLScorer:
        model_version = "catboost-v2.0.0+dummy123"
        umbral_abstencion_bajo = 0.25

        def score_features(
            self,
            rows: list[dict[str, Any]],
            texts_a: list[str] | None = None,
            texts_b: list[str] | None = None,
        ) -> list[float]:
            return [0.91 for _ in rows]

    ti_gloria = "11111111-1111-1111-1111-111111111111"
    ti_own = "22222222-2222-2222-2222-222222222222"
    existing_tis = {
        ti_gloria: {
            "trade_item_id": ti_gloria,
            "brand": "gloria",
            "marca_madre": "gloria",
            "commercial_description": "Leche Evaporada Gloria Azul Lata 390g",
            "pack_units": 1,
            "presentation": "lata",
            "estado": "confirmado",
            "combo": False,
            "al_peso": False,
            "contenido_total": 390.0,
            "contenido_unidad_base": "g",
            "core_key": "azul evaporada leche",
        },
        ti_own: {
            "trade_item_id": ti_own,
            "brand": "gloria",
            "commercial_description": "Leche Evaporada Entera 390g",
            "pack_units": 1,
            "combo": False,
            "al_peso": False,
            "contenido_total": 390.0,
            "contenido_unidad_base": "g",
            "core_key": "entera evaporada leche",
        },
    }
    active_bridges = {
        ("metro", "m1"): {"trade_item_id": ti_gloria, "match_method": "N1"},
        ("tottus", "t_ok"): {"trade_item_id": ti_own, "match_method": "PROVISIONAL"},
    }
    skus = [
        {
            "retailer": "tottus",
            "sku_id": "t_ok",
            "raw_name": "Leche Evaporada Azul Lata 390g",
            "brand": "GLORIA",
            "category_path": "/Lacteos",
            "gtin": None,
            "gtin_interno": False,
            "measurement_unit": "un",
            "mkt": False,
        },
        {
            "retailer": "tottus",
            "sku_id": "t_conflict",
            "raw_name": "Leche Evaporada Azul Lata 170g",
            "brand": "GLORIA",
            "category_path": "/Lacteos",
            "gtin": None,
            "gtin_interno": False,
            "measurement_unit": "un",
            "mkt": False,
        },
    ]
    active_bridges[("tottus", "t_conflict")] = {"trade_item_id": ti_own, "match_method": "PROVISIONAL"}
    cands = generate_probabilistic_candidates(
        skus,
        active_bridges=active_bridges,
        existing_trade_items=existing_tis,
        existing_gtins={},
        rejected_pairs=set(),
        idf={},
        rules=load_rules(),
        model=load_fs_model(),
        retailer_filter=None,
        scorer="catboost",
        ml_scorer=DummyMLScorer(),
    )
    assert len(cands) == 1
    assert cands[0]["reason"] == "abstencion_n3"
    assert cands[0]["evidence"]["scorer"] == "catboost"
    assert cands[0]["evidence"]["model_version"] == "catboost-v2.0.0+dummy123"
    assert cands[0]["evidence"]["ml_score"] == pytest.approx(0.91, abs=1e-5)
    assert 0.91 <= cands[0]["priority"] <= 0.9999


def test_probabilistico_missing_ml_deps_raises_actionable_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import builtins

    from scripts.matching.probabilistico import _load_ml_scorer_lazy

    real_import = builtins.__import__

    def fake_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "scripts.ml.scorer":
            raise ImportError("No module named 'xgboost'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(RuntimeError, match="make ml-setup"):
        _load_ml_scorer_lazy("catboost", None, tmp_path)
