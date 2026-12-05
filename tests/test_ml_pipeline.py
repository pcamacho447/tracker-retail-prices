"""Pruebas del pipeline ML pesado (marcadas @pytest.mark.ml, ejecutadas en VENV_ML)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

np = pytest.importorskip("numpy")
pl = pytest.importorskip("polars")

from scripts.ml.features import assert_oof_fold_integrity  # noqa: E402

pytestmark = pytest.mark.ml


def _synthetic_siamese_rows(n_pairs: int = 40) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    half = n_pairs // 2
    for i in range(half):
        rows.append(
            {
                "item_id": f"M_{i}",
                "y": 1,
                "etiqueta": "MATCH",
                "text_a": f"gloria leche evaporada azul {400 + i}g",
                "text_b": f"leche gloria azul tarro {400 + i}g",
            }
        )
    for i in range(n_pairs - half):
        rows.append(
            {
                "item_id": f"NM_{i}",
                "y": 0,
                "etiqueta": "NON_MATCH",
                "text_a": f"gloria leche evaporada azul {400 + i}g",
                "text_b": f"ariel detergente liquido limon {800 + i}ml",
            }
        )
    return rows


def test_siamese_oof_deterministic_and_bounded() -> None:
    from scripts.ml.siamese_encoder import SiameseConfig, fit_predict_oof_cosine

    rows = _synthetic_siamese_rows(40)
    cfg = SiameseConfig(epochs=4, batch_size=16, seed=42)
    scores_1, meta_1 = fit_predict_oof_cosine(rows, n_splits=5, seed=42, config=cfg)
    scores_2, meta_2 = fit_predict_oof_cosine(rows, n_splits=5, seed=42, config=cfg)

    assert len(scores_1) == len(rows)
    assert all(isinstance(s, float) and np.isfinite(s) and -1.0001 <= s <= 1.0001 for s in scores_1)
    assert meta_1["n_splits"] == 5
    assert_oof_fold_integrity(meta_1["fold_assignments"], len(rows), 5)
    assert np.allclose(scores_1, scores_2, atol=1e-5)
    assert meta_1["fold_assignments"] == meta_2["fold_assignments"]


def test_siamese_save_load_and_score_parity(tmp_path: Path) -> None:
    from scripts.ml.siamese_encoder import (
        SiameseConfig,
        fit_siamese_encoder,
        load_encoder,
        save_encoder,
        score_pairs_cosine,
    )

    rows = _synthetic_siamese_rows(30)
    texts_a = [r["text_a"] for r in rows]
    texts_b = [r["text_b"] for r in rows]
    labels = [r["y"] for r in rows]

    cfg = SiameseConfig(epochs=4, batch_size=16, seed=42)
    encoder = fit_siamese_encoder(texts_a, texts_b, labels, config=cfg)
    orig_scores = score_pairs_cosine(encoder, texts_a[:6], texts_b[:6])
    assert score_pairs_cosine(encoder, [], []) == []

    saved_dir = save_encoder(encoder, tmp_path / "siamese", {"seed": 42})
    loaded_encoder, loaded_meta = load_encoder(saved_dir)
    assert loaded_meta["seed"] == 42
    loaded_scores = score_pairs_cosine(loaded_encoder, texts_a[:6], texts_b[:6])
    assert np.allclose(orig_scores, loaded_scores, atol=1e-5)


def test_extract_f3_distant_pairs_excludes_forbidden_skus(tmp_path: Path) -> None:
    from scripts.ml.siamese_encoder import extract_f3_distant_pairs

    prod_dir = tmp_path / "tablas" / "productos"
    prod_dir.mkdir(parents=True)
    df = pl.DataFrame(
        [
            {"retailer": "metro", "sku_id": "m1", "raw_name": "Leche Gloria Azul 400g", "brand": "GLORIA", "gtin": "7750001", "gtin_interno": False, "measurement_unit": "un"},
            {"retailer": "wong", "sku_id": "w1", "raw_name": "Leche Gloria Azul 400g", "brand": "GLORIA", "gtin": "7750001", "gtin_interno": False, "measurement_unit": "un"},
            {"retailer": "metro", "sku_id": "m2", "raw_name": "Arroz Costeno 750g", "brand": "COSTENO", "gtin": "7750002", "gtin_interno": False, "measurement_unit": "un"},
            {"retailer": "plazavea", "sku_id": "p2", "raw_name": "Arroz Costeno Extra 750g", "brand": "COSTENO", "gtin": "7750002", "gtin_interno": False, "measurement_unit": "un"},
            {"retailer": "wong", "sku_id": "w3", "raw_name": "Aceite Primor 1L", "brand": "PRIMOR", "gtin": "7750003", "gtin_interno": False, "measurement_unit": "un"},
            {"retailer": "plazavea", "sku_id": "p3", "raw_name": "Aceite Primor Clasico 1L", "brand": "PRIMOR", "gtin": "7750003", "gtin_interno": False, "measurement_unit": "un"},
        ]
    )
    df.write_parquet(prod_dir / "productos.parquet")

    # Prohibir ("metro", "m1") -> el par m1-w1 debe quedar excluido
    forbidden = {("metro", "m1")}
    pairs = extract_f3_distant_pairs(tmp_path, forbidden_skus=forbidden, max_pairs=20, seed=42)
    assert len(pairs) > 0
    for p in pairs:
        ka = (p["a"]["retailer"].lower(), p["a"]["sku_id"])
        kb = (p["b"]["retailer"].lower(), p["b"]["sku_id"])
        assert ka not in forbidden and kb not in forbidden
        assert p["y"] in (0, 1)
        assert isinstance(p["text_a"], str) and isinstance(p["text_b"], str)


def _synthetic_full_splits() -> dict[str, list[dict[str, Any]]]:
    splits: dict[str, list[dict[str, Any]]] = {"entrenamiento": [], "calibracion": [], "test": []}
    counts = {"entrenamiento": 40, "calibracion": 24, "test": 30}
    for div, n in counts.items():
        half = n // 2
        for i in range(n):
            is_match = i < half
            zona = "Z3" if i % 2 == 0 else ("Z4" if i % 3 == 0 else "Z1")
            splits[div].append(
                {
                    "item_id": f"{div}_{i}",
                    "division": div,
                    "zona": zona,
                    "pi": 0.5,
                    "rep_of": None,
                    "etiqueta": "MATCH" if is_match else "NON_MATCH",
                    "y": 1 if is_match else 0,
                    "a": {"retailer": "metro", "sku_id": f"{div}_a_{i}"},
                    "b": {"retailer": "wong", "sku_id": f"{div}_b_{i}"},
                    "g_combo": "e",
                    "g_al_peso": "e",
                    "has_a3_conflict": False if is_match else (i % 5 == 0),
                    "text_a": f"gloria leche azul {400 + i}g" if is_match else f"gloria leche azul {400 + i}g",
                    "text_b": f"leche gloria azul {400 + i}g" if is_match else f"ariel detergente {800 + i}ml",
                    "g_marca": "e" if is_match else "c",
                    "g_contenido": "e" if is_match else "c",
                    "g_pack": "e",
                    "g_nucleo": "exacto" if is_match else "difiere",
                    "g_envase": "e",
                    "g_cabeza": "e" if is_match else "c",
                    "g_residuo": "e" if is_match else "c",
                    "categoria": "alimentos",
                    "pareja_tiendas": "metro-wong",
                    "tfidf": 0.92 if is_match else 0.18,
                    "jaccard": 0.85 if is_match else 0.10,
                    "jaro_winkler": 0.94 if is_match else 0.35,
                    "ratio_longitud_nombre": 0.95 if is_match else 0.50,
                    "overlap_tokens": 0.90 if is_match else 0.12,
                    "ratio_contenido_num": 1.0 if is_match else 0.40,
                    "contenido_disponible": 1,
                    "cosine_sim_siamese": 0.0,
                }
            )
    return splits


def test_train_matcher_end_to_end_and_artifact_parity(tmp_path: Path) -> None:
    from scripts.ml.scorer import load_ml_scorer
    from scripts.ml.siamese_encoder import SiameseConfig
    from scripts.ml.train_matcher import run_benchmark_pipeline

    splits = _synthetic_full_splits()
    models_dir = tmp_path / "models"
    docs_dir = tmp_path / "docs"
    cfg = SiameseConfig(epochs=3, batch_size=16, seed=42)

    report = run_benchmark_pipeline(
        splits,
        models_dir=models_dir,
        docs_dir=docs_dir,
        seed=42,
        siamese_config=cfg,
    )

    assert "calibracion_metrics" in report
    assert "calibration_summary" in report
    assert report["best_model"] in report["calibration_summary"]
    assert "test_metrics" in report
    assert "z3_z6" in report["test_metrics"]
    assert "global" in report["test_metrics"]
    assert "no_a3_conflict" in report["test_metrics"]
    assert "ablation" in report
    assert "shap_top_features" in report and len(report["shap_top_features"]) > 0
    assert "error_analysis_calibracion" in report
    assert all(row["division"] == "calibracion" for row in report["error_analysis_calibracion"])

    # Verificar guardado y carga de bundles + tolerancia a categorías no vistas
    for scorer_name in ("xgboost", "catboost"):
        bundle = load_ml_scorer(models_dir / f"{scorer_name}_v2")
        assert bundle.n3_auto_enabled is False
        sample_row = dict(splits["test"][0])
        sample_row["categoria"] = "categoria_inexistente_en_train"
        probs = bundle.score_features(
            [sample_row, splits["test"][-1]],
            texts_a=[sample_row["text_a"], splits["test"][-1]["text_a"]],
            texts_b=[sample_row["text_b"], splits["test"][-1]["text_b"]],
        )
        assert len(probs) == 2
        assert all(0.0 <= p <= 1.0 for p in probs)

    # Verificar artefactos y paridad numérica JSON <-> MD <-> Model Card
    json_path = docs_dir / "benchmark-ml-v2.json"
    md_path = docs_dir / "benchmark-ml-v2.md"
    mc_path = docs_dir / "model-card-matching-v2.md"
    assert json_path.exists() and md_path.exists() and mc_path.exists()
    for png in ("ml_v2_pr_curves.png", "ml_v2_calibration.png", "ml_v2_shap_top_features.png"):
        assert (docs_dir / "assets" / png).exists()

    md_text = md_path.read_text(encoding="utf-8")
    mc_text = mc_path.read_text(encoding="utf-8")
    best_model = report["best_model"]
    best_auc_z36 = f"{report['test_metrics']['z3_z6'][best_model]['roc_auc']:.4f}"
    assert best_auc_z36 in md_text
    assert best_auc_z36 in mc_text


def test_calibration_and_n3_degrade_cleanly_on_edge_cases() -> None:
    from scripts.ml.train_matcher import search_n3_threshold

    # Caso borde: ninguna fila alcanza 97% o n=0
    res_empty = search_n3_threshold([], [])
    assert res_empty["verdict_97"] == "EVIDENCIA INSUFICIENTE"
    res_low = search_n3_threshold([0.9, 0.8, 0.7], [0, 0, 1])
    assert res_low["verdict_97"] == "NO CUMPLE"


@pytest.mark.ml
def test_gbdt_inner_cv_never_uses_x_cal_in_eval_set() -> None:
    import inspect
    from scripts.ml import train_matcher

    src = inspect.getsource(train_matcher.run_benchmark_pipeline)
    assert "fit_calibrators_on_calibracion" not in src
    assert "_fit_gbdt_with_inner_cv" in src
    assert "_fit_calibrators_oof_with_preds" in src
    assert "eval_set=[(X_cal" not in src
    assert "eval_set=(X_cal" not in src


@pytest.mark.ml
def test_fit_calibrators_oof_with_preds_returns_oof_predictions() -> None:
    from scripts.ml.train_matcher import _fit_calibrators_oof_with_preds

    y = [0, 1] * 20
    raw = [0.2 if yi == 0 else 0.8 for yi in y]
    groups = [f"g_{i // 2}" for i in range(len(y))]
    method, cal, metrics, oof_probs = _fit_calibrators_oof_with_preds(y, raw, groups=groups)
    assert method in ("identity", "platt", "isotonic")
    assert len(oof_probs) == len(y)
    assert method in metrics
