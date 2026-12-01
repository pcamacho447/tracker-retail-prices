from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest


def _make_ml_df(n: int = 120, *, unseen_dept: bool = False) -> pl.DataFrame:
    from scripts.ml.price_drop.dataset import NUMERIC_FEATURES

    data: dict[str, list] = {
        "retailer": ["metro" if i % 2 == 0 else "wong" for i in range(n)],
        "departamento_norm": [
            ("unseen_dept" if unseen_dept and i == 0 else ("abarrotes" if i % 3 != 0 else "limpieza"))
            for i in range(n)
        ],
        "y_drop": [1 if i % 4 == 0 else 0 for i in range(n)],
        "obs_future_days": [3 for _ in range(n)],
        "y_drop_pct_clipped": [0.15 if i % 4 == 0 else -0.02 for i in range(n)],
    }
    for idx, col in enumerate(NUMERIC_FEATURES):
        if col == "mp_brecha_vs_min_pct":
            data[col] = [0.20 if i % 4 == 0 else 0.01 for i in range(n)]
        else:
            data[col] = [float((i + idx) % 5) * 0.1 for i in range(n)]
    return pl.DataFrame(data).with_columns([pl.col(c).cast(pl.Float32) for c in NUMERIC_FEATURES])


@pytest.mark.ml
def test_catboost_and_xgboost_train_predict_unseen_categories(tmp_path: Path) -> None:
    import numpy as np

    from scripts.ml.price_drop.config import PriceDropConfig
    from scripts.ml.price_drop.models import (
        load_gbdt_artifacts,
        predict_gbdt,
        save_gbdt_artifacts,
        train_catboost,
        train_xgboost,
    )

    cfg = PriceDropConfig(seed=42)
    df_tr = _make_ml_df(160, unseen_dept=False)
    df_va = _make_ml_df(60, unseen_dept=False)
    df_te = _make_ml_df(40, unseen_dept=True)

    cb = train_catboost(df_tr, df_va, cfg)
    xgb = train_xgboost(df_tr, df_va, cfg)

    p_cb = predict_gbdt(cb, df_te)
    p_xgb = predict_gbdt(xgb, df_te)
    assert p_cb.shape == (40,) and np.all(np.isfinite(p_cb))
    assert p_xgb.shape == (40,) and np.all(np.isfinite(p_xgb))
    assert np.all((p_cb >= 0.0) & (p_cb <= 1.0))
    assert np.all((p_xgb >= 0.0) & (p_xgb <= 1.0))

    save_gbdt_artifacts(cb, tmp_path / "cb")
    cb_loaded = load_gbdt_artifacts("catboost", tmp_path / "cb")
    assert np.allclose(predict_gbdt(cb_loaded, df_te), p_cb, atol=1e-5)


@pytest.mark.ml
def test_quantile_head_monotonic_and_pinball() -> None:
    import numpy as np

    from scripts.ml.price_drop.config import PriceDropConfig
    from scripts.ml.price_drop.models import predict_quantiles, train_quantile_head

    cfg = PriceDropConfig(seed=42)
    df_tr = _make_ml_df(120)
    df_va = _make_ml_df(40)

    for family in ("catboost", "xgboost"):
        qb = train_quantile_head(family, df_tr, df_va, cfg)
        p10, p50, p90 = predict_quantiles(qb, df_va)
        assert p10.shape == (40,)
        assert np.all(np.isfinite(p10)) and np.all(np.isfinite(p50)) and np.all(np.isfinite(p90))
        assert np.all(p10 <= p50 + 1e-7) and np.all(p50 <= p90 + 1e-7)


@pytest.mark.ml
def test_shap_tree_explainer_top_features() -> None:
    from scripts.ml.price_drop.config import PriceDropConfig
    from scripts.ml.price_drop.models import compute_shap_importance, train_catboost

    cfg = PriceDropConfig(seed=42)
    df_tr = _make_ml_df(120)
    df_va = _make_ml_df(40)
    cb = train_catboost(df_tr, df_va, cfg)
    top = compute_shap_importance(cb, df_va, max_samples=25, seed=42)
    assert len(top) > 0 and len(top) <= 15
    assert all(item["mean_abs_shap"] >= 0.0 for item in top)


@pytest.mark.ml
def test_conv1d_sequence_mask_and_future_anti_leakage() -> None:
    from datetime import date, timedelta

    import numpy as np

    from scripts.ml.price_drop.conv1d import build_causal_sequence_tensor

    # History for sku1 with a gap on Nov 17
    hist_rows = []
    for off, p in [(0, 100.0), (1, 100.0), (3, 95.0), (4, 95.0), (5, 50.0)]:
        hist_rows.append(
            {
                "dt": date(2026, 11, 15) + timedelta(days=off),
                "retailer": "metro",
                "sku_id": "sku1",
                "target_price": p,
                "has_card": 0.0,
                "has_promo": 0.0,
                "mp_gap_clipped": 0.1,
                "in_campaign": 0.0,
            }
        )
    raw_a = pl.DataFrame(hist_rows)
    t0 = date(2026, 11, 19)
    raw_b = raw_a.with_columns(
        pl.when(pl.col("dt") > t0).then(pl.lit(999.0)).otherwise(pl.col("target_price")).alias("target_price")
    )
    keys = pl.DataFrame({"dt": [t0], "retailer": ["metro"], "sku_id": ["sku1"], "target_price": [95.0]})

    seq_a = build_causal_sequence_tensor(raw_a, keys, seq_len=14)
    seq_b = build_causal_sequence_tensor(raw_b, keys, seq_len=14)
    assert seq_a.shape == (1, 14, 6)
    assert np.array_equal(seq_a, seq_b), "Future mutation leaked into causal sequence tensor!"
    # Last step (idx 13 = Nov 19) observed; idx 11 (Nov 17) is a gap -> is_observed == 0.0
    assert seq_a[0, 13, 0] == 1.0
    assert seq_a[0, 11, 0] == 0.0
    assert seq_a[0, 11, 1] == 0.0


@pytest.mark.ml
def test_conv1d_train_predict_and_max_nn_rows_cap(tmp_path: Path) -> None:
    from datetime import date, timedelta

    import numpy as np

    from scripts.ml.price_drop.config import PriceDropConfig
    from scripts.ml.price_drop.conv1d import load_conv1d, predict_conv1d, save_conv1d, train_conv1d

    df_tr = _make_ml_df(120)
    df_va = _make_ml_df(40)
    df_tr = df_tr.with_columns(
        [
            pl.Series("dt", [date(2026, 11, 15) + timedelta(days=i % 3) for i in range(120)]),
            pl.Series("sku_id", [f"s{i % 20}" for i in range(120)]),
            pl.Series("target_price", [100.0 for _ in range(120)]),
        ]
    )
    df_va = df_va.with_columns(
        [
            pl.Series("dt", [date(2026, 11, 18) for _ in range(40)]),
            pl.Series("sku_id", [f"s{i % 20}" for i in range(40)]),
            pl.Series("target_price", [100.0 for _ in range(40)]),
        ]
    )
    raw_hist = pl.concat(
        [
            df_tr.select(["dt", "retailer", "sku_id", "target_price"]),
            df_va.select(["dt", "retailer", "sku_id", "target_price"]),
        ]
    ).with_columns(
        [
            pl.lit(0.0).cast(pl.Float32).alias("has_card"),
            pl.lit(0.0).cast(pl.Float32).alias("has_promo"),
            pl.lit(0.0).cast(pl.Float32).alias("mp_gap_clipped"),
            pl.lit(0.0).cast(pl.Float32).alias("in_campaign"),
        ]
    )

    cfg = PriceDropConfig(nn_epochs=2, max_nn_rows=80, seed=42)
    trained = train_conv1d(raw_hist, df_tr, df_va, cfg)
    preds = predict_conv1d(trained, raw_hist, df_va)
    assert preds.shape == (40,) and np.all(np.isfinite(preds))
    assert np.all((preds >= 0.0) & (preds <= 1.0))

    save_conv1d(trained, tmp_path / "conv1d")
    loaded = load_conv1d(tmp_path / "conv1d")
    preds2 = predict_conv1d(loaded, raw_hist, df_va)
    assert np.allclose(preds, preds2, atol=1e-5)


def _create_synthetic_e2e_duckdb(db_path: Path, n_days: int) -> None:
    from datetime import date, timedelta

    import duckdb

    con = duckdb.connect(str(db_path))
    con.execute(
        """
        CREATE TABLE precios (
            dt DATE,
            retailer VARCHAR,
            sku_id VARCHAR,
            departamento VARCHAR,
            selling_price DOUBLE,
            list_price DOUBLE,
            card_price DOUBLE,
            promociones VARCHAR[],
            es_marketplace BOOLEAN
        )
        """
    )
    rows = []
    start = date(2026, 11, 15)
    for d in range(n_days):
        dt = start + timedelta(days=d)
        for ret in ("metro", "wong"):
            for k in range(15):
                sku = f"{ret}_s{k}"
                # Learnable drop pattern every 7 days for even k
                p = 85.0 if (k % 2 == 0 and d % 7 == 6) else 100.0
                rows.append((dt, ret, sku, "Abarrotes" if k < 8 else "Limpieza", p, 120.0, None, None, False))
    con.executemany("INSERT INTO precios VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    con.close()


@pytest.mark.ml
def test_end_to_end_bootstrap_regime_and_eval_only(tmp_path: Path) -> None:
    import json

    from scripts.ml.price_drop.train import main

    db_path = tmp_path / "boot.duckdb"
    _create_synthetic_e2e_duckdb(db_path, n_days=17)
    m_dir = tmp_path / "models"
    d_dir = tmp_path / "docs"

    rc = main(
        [
            "--duckdb-path",
            str(db_path),
            "--models-dir",
            str(m_dir),
            "--docs-dir",
            str(d_dir),
            "--nn-epochs",
            "1",
            "--max-nn-rows",
            "200",
        ]
    )
    assert rc == 0
    metrics = json.loads((d_dir / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["regime"] == "BOOTSTRAP"
    assert metrics["production_ready"] is False
    assert set(metrics["models"].keys()) == {"heuristic_baseline", "catboost", "xgboost", "conv1d_causal"}
    assert "quantile_head" in metrics and "c_wait_sensitivity" in metrics
    assert (d_dir / "eval_report.md").exists() and (d_dir / "model_card.md").exists()
    for png in ("pr_curves.png", "calibration_curves.png", "simulator_savings.png", "shap_top_features.png"):
        assert (d_dir / "assets" / png).exists()

    rc_eval = main(["--duckdb-path", str(db_path), "--models-dir", str(m_dir), "--docs-dir", str(d_dir), "--eval-only"])
    assert rc_eval == 0


@pytest.mark.ml
def test_end_to_end_walk_forward_ready_regime(tmp_path: Path) -> None:
    import json

    from scripts.ml.price_drop.train import main

    db_path = tmp_path / "wf.duckdb"
    _create_synthetic_e2e_duckdb(db_path, n_days=34)
    m_dir = tmp_path / "models"
    d_dir = tmp_path / "docs"

    rc = main(
        [
            "--duckdb-path",
            str(db_path),
            "--models-dir",
            str(m_dir),
            "--docs-dir",
            str(d_dir),
            "--nn-epochs",
            "1",
            "--max-nn-rows",
            "200",
        ]
    )
    assert rc == 0
    metrics = json.loads((d_dir / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["regime"] == "WALK_FORWARD_READY"
    assert len(metrics["splits"]["cv_folds"]) >= 3
