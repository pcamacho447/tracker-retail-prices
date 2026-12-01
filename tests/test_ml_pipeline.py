"""Pruebas del pipeline ML pesado (marcadas @pytest.mark.ml, ejecutadas en VENV_ML)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest

from scripts.ml.features import assert_oof_fold_integrity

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
