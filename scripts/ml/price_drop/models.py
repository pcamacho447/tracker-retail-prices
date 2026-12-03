"""GBDT trainers (CatBoost + XGBoost hist), temporal calibration, quantile head, and SHAP."""

from __future__ import annotations

import json
import pickle
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl

from scripts.ml.price_drop.config import PriceDropConfig
from scripts.ml.price_drop.dataset import CATEGORICAL_FEATURES, NUMERIC_FEATURES


class CategoricalEncoder:
    """Train-only categorical vocabulary mapping unseen categories to '__UNKNOWN__'."""

    def __init__(self, vocab: dict[str, dict[str, int]] | None = None) -> None:
        self.vocab: dict[str, dict[str, int]] = vocab or {}

    def fit(self, df_train: pl.DataFrame) -> CategoricalEncoder:
        self.vocab = {}
        for col in CATEGORICAL_FEATURES:
            vals = sorted({str(v) for v in df_train[col].to_list() if v is not None})
            mapping = {"__UNKNOWN__": 0}
            for idx, val in enumerate(vals, start=1):
                if val not in mapping:
                    mapping[val] = idx
            self.vocab[col] = mapping
        return self

    def transform_codes(self, df: pl.DataFrame) -> dict[str, list[int]]:
        out: dict[str, list[int]] = {}
        for col in CATEGORICAL_FEATURES:
            mapping = self.vocab.get(col, {"__UNKNOWN__": 0})
            unk = mapping["__UNKNOWN__"]
            out[col] = [mapping.get(str(v), unk) for v in df[col].to_list()]
        return out

    def to_dict(self) -> dict[str, dict[str, int]]:
        return self.vocab

    @classmethod
    def from_dict(cls, data: dict[str, dict[str, int]]) -> CategoricalEncoder:
        return cls(vocab=data)


@dataclass
class TrainedGBDT:
    """Container for a trained GBDT classifier, its encoder, and optional temporal calibrator."""

    name: str
    model: Any
    encoder: CategoricalEncoder
    calibrator: Any | None
    feature_names: tuple[str, ...]


def _build_matrix(df: pl.DataFrame, encoder: CategoricalEncoder, *, for_xgboost: bool) -> Any:
    import numpy as np
    import pandas as pd

    num_arr = df.select(list(NUMERIC_FEATURES)).to_numpy().astype(np.float32, copy=False)
    codes = encoder.transform_codes(df)
    if for_xgboost:
        pdf = pd.DataFrame(num_arr, columns=list(NUMERIC_FEATURES))
        for col in CATEGORICAL_FEATURES:
            n_cats = len(encoder.vocab.get(col, {"__UNKNOWN__": 0}))
            pdf[col] = pd.Categorical.from_codes(codes[col], categories=[f"c{i}" for i in range(n_cats)])
        return pdf
    cat_arr = np.column_stack([np.asarray(codes[c], dtype=np.int32) for c in CATEGORICAL_FEATURES])
    return num_arr, cat_arr


def _catboost_pool(df: pl.DataFrame, encoder: CategoricalEncoder, y: Any = None) -> Any:
    import numpy as np
    import pandas as pd
    from catboost import Pool

    num_arr, cat_arr = _build_matrix(df, encoder, for_xgboost=False)
    pdf = pd.DataFrame(num_arr, columns=list(NUMERIC_FEATURES))
    for j, col in enumerate(CATEGORICAL_FEATURES):
        pdf[col] = cat_arr[:, j].astype(np.int32)
    cat_indices = list(range(len(NUMERIC_FEATURES), len(NUMERIC_FEATURES) + len(CATEGORICAL_FEATURES)))
    return Pool(pdf, label=y, cat_features=cat_indices)


def train_catboost(
    df_train: pl.DataFrame,
    df_val: pl.DataFrame | None,
    cfg: PriceDropConfig,
) -> TrainedGBDT:
    """Train CatBoostClassifier with native categoricals and balanced class weights."""
    import numpy as np
    from catboost import CatBoostClassifier

    encoder = CategoricalEncoder().fit(df_train)
    y_tr = df_train["y_drop"].to_numpy().astype(np.int32)
    tr_pool = _catboost_pool(df_train, encoder, y=y_tr)

    model = CatBoostClassifier(
        iterations=300,
        depth=6,
        learning_rate=0.06,
        loss_function="Logloss",
        eval_metric="PRAUC",
        auto_class_weights="Balanced",
        random_seed=cfg.seed,
        thread_count=4,
        verbose=False,
    )
    if df_val is not None and df_val.height > 0:
        y_va = df_val["y_drop"].to_numpy().astype(np.int32)
        va_pool = _catboost_pool(df_val, encoder, y=y_va)
        model.fit(tr_pool, eval_set=va_pool, early_stopping_rounds=40, verbose=False)
    else:
        model.fit(tr_pool, verbose=False)

    return TrainedGBDT(
        name="catboost",
        model=model,
        encoder=encoder,
        calibrator=None,
        feature_names=NUMERIC_FEATURES + CATEGORICAL_FEATURES,
    )


def train_xgboost(
    df_train: pl.DataFrame,
    df_val: pl.DataFrame | None,
    cfg: PriceDropConfig,
) -> TrainedGBDT:
    """Train XGBClassifier (tree_method='hist') with train-only categorical encoding."""
    import numpy as np
    from xgboost import XGBClassifier

    encoder = CategoricalEncoder().fit(df_train)
    x_tr = _build_matrix(df_train, encoder, for_xgboost=True)
    y_tr = df_train["y_drop"].to_numpy().astype(np.int32)

    n_pos = int(y_tr.sum())
    n_neg = int(len(y_tr) - n_pos)
    spw = float(n_neg / max(n_pos, 1))

    model = XGBClassifier(
        n_estimators=300,
        max_depth=6,
        learning_rate=0.06,
        tree_method="hist",
        enable_categorical=True,
        eval_metric="aucpr",
        scale_pos_weight=spw,
        random_state=cfg.seed,
        n_jobs=4,
    )
    if df_val is not None and df_val.height > 0:
        x_va = _build_matrix(df_val, encoder, for_xgboost=True)
        y_va = df_val["y_drop"].to_numpy().astype(np.int32)
        model.fit(x_tr, y_tr, eval_set=[(x_va, y_va)], verbose=False)
    else:
        model.fit(x_tr, y_tr, verbose=False)

    return TrainedGBDT(
        name="xgboost",
        model=model,
        encoder=encoder,
        calibrator=None,
        feature_names=NUMERIC_FEATURES + CATEGORICAL_FEATURES,
    )


def fit_temporal_calibrator(oof_probs: Any, oof_y: Any) -> Any:
    """Fit logistic sigmoid calibrator strictly on OOF predictions."""
    import numpy as np
    from sklearn.linear_model import LogisticRegression

    p = np.clip(np.asarray(oof_probs, dtype=np.float64), 1e-6, 1.0 - 1e-6)
    logits = np.log(p / (1.0 - p)).reshape(-1, 1)
    y = np.asarray(oof_y, dtype=np.int32)
    lr = LogisticRegression(C=1.0, max_iter=500)
    lr.fit(logits, y)
    return lr


def predict_gbdt(trained: TrainedGBDT, df: pl.DataFrame) -> Any:
    """Predict calibrated (if calibrator attached) probabilities in [0, 1] as float32."""
    import numpy as np

    if df.height == 0:
        return np.zeros((0,), dtype=np.float32)

    if trained.name == "catboost":
        pool = _catboost_pool(df, trained.encoder)
        raw_p = trained.model.predict_proba(pool)[:, 1]
    else:
        x_df = _build_matrix(df, trained.encoder, for_xgboost=True)
        raw_p = trained.model.predict_proba(x_df)[:, 1]

    raw_p = np.clip(np.asarray(raw_p, dtype=np.float64), 1e-6, 1.0 - 1e-6)
    if trained.calibrator is not None:
        logits = np.log(raw_p / (1.0 - raw_p)).reshape(-1, 1)
        raw_p = trained.calibrator.predict_proba(logits)[:, 1]
    return np.clip(raw_p, 0.0, 1.0).astype(np.float32)


def train_quantile_head(
    best_gbdt_name: str,
    df_train: pl.DataFrame,
    df_val: pl.DataFrame | None,
    cfg: PriceDropConfig,
) -> dict[str, Any]:
    """Train p10/p50/p90 Pinball quantile regressor on observed-future rows of best GBDT."""
    import numpy as np

    tr_obs = df_train.filter(pl.col("obs_future_days") > 0)
    encoder = CategoricalEncoder().fit(tr_obs)
    y_tr = tr_obs["y_drop_pct_clipped"].to_numpy().astype(np.float32)

    if best_gbdt_name == "catboost":
        from catboost import CatBoostRegressor

        tr_pool = _catboost_pool(tr_obs, encoder, y=y_tr)
        model = CatBoostRegressor(
            iterations=250,
            depth=6,
            learning_rate=0.06,
            loss_function="MultiQuantile:alpha=0.1,0.5,0.9",
            random_seed=cfg.seed,
            thread_count=4,
            verbose=False,
        )
        if df_val is not None:
            va_obs = df_val.filter(pl.col("obs_future_days") > 0)
            if va_obs.height > 0:
                y_va = va_obs["y_drop_pct_clipped"].to_numpy().astype(np.float32)
                model.fit(tr_pool, eval_set=_catboost_pool(va_obs, encoder, y=y_va), early_stopping_rounds=30, verbose=False)
            else:
                model.fit(tr_pool, verbose=False)
        else:
            model.fit(tr_pool, verbose=False)
        return {"family": "catboost", "model": model, "encoder": encoder}

    from xgboost import XGBRegressor

    x_tr = _build_matrix(tr_obs, encoder, for_xgboost=True)
    models: dict[str, Any] = {}
    for q_name, alpha in (("p10", 0.1), ("p50", 0.5), ("p90", 0.9)):
        reg = XGBRegressor(
            n_estimators=200,
            max_depth=5,
            learning_rate=0.06,
            tree_method="hist",
            enable_categorical=True,
            objective="reg:quantileerror",
            quantile_alpha=alpha,
            random_state=cfg.seed,
            n_jobs=4,
        )
        reg.fit(x_tr, y_tr, verbose=False)
        models[q_name] = reg
    return {"family": "xgboost", "models": models, "encoder": encoder}


def predict_quantiles(q_bundle: dict[str, Any], df: pl.DataFrame) -> tuple[Any, Any, Any]:
    """Predict monotonic (p10 <= p50 <= p90) drop-magnitude quantiles."""
    import numpy as np

    if df.height == 0:
        empty = np.zeros((0,), dtype=np.float32)
        return empty, empty, empty

    encoder: CategoricalEncoder = q_bundle["encoder"]
    if q_bundle["family"] == "catboost":
        preds = np.asarray(q_bundle["model"].predict(_catboost_pool(df, encoder)), dtype=np.float32)
    else:
        x_df = _build_matrix(df, encoder, for_xgboost=True)
        preds = np.column_stack(
            [
                np.asarray(q_bundle["models"]["p10"].predict(x_df), dtype=np.float32),
                np.asarray(q_bundle["models"]["p50"].predict(x_df), dtype=np.float32),
                np.asarray(q_bundle["models"]["p90"].predict(x_df), dtype=np.float32),
            ]
        )
    preds = np.sort(preds, axis=1)
    return preds[:, 0], preds[:, 1], preds[:, 2]


def compute_shap_importance(
    trained: TrainedGBDT,
    df_eval: pl.DataFrame,
    max_samples: int = 2000,
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Compute top-15 mean(|SHAP|) feature importance on a bounded sample."""
    import numpy as np

    if df_eval.height == 0:
        return []
    sample_df = df_eval.sample(n=min(max_samples, df_eval.height), seed=seed) if df_eval.height > max_samples else df_eval

    if trained.name == "catboost":
        pool = _catboost_pool(sample_df, trained.encoder)
        shap_vals = np.asarray(trained.model.get_feature_importance(pool, type="ShapValues"))[:, :-1]
    else:
        import xgboost as xgb

        x_df = _build_matrix(sample_df, trained.encoder, for_xgboost=True)
        dmat = xgb.DMatrix(x_df, enable_categorical=True)
        shap_vals = np.asarray(trained.model.get_booster().predict(dmat, pred_contribs=True))[:, :-1]

    mean_abs = np.mean(np.abs(shap_vals), axis=0)
    ranked = sorted(
        zip(trained.feature_names, mean_abs.tolist(), strict=True),
        key=lambda x: x[1],
        reverse=True,
    )[:15]
    return [{"feature": feat, "mean_abs_shap": round(float(val), 6)} for feat, val in ranked]


def save_gbdt_artifacts(trained: TrainedGBDT, out_dir: Path) -> None:
    """Persist GBDT model, encoder, and optional calibrator."""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "encoder.json").write_text(json.dumps(trained.encoder.to_dict()), encoding="utf-8")
    if trained.name == "catboost":
        trained.model.save_model(str(out_dir / "model.cbm"))
    else:
        trained.model.save_model(str(out_dir / "model.json"))
    if trained.calibrator is not None:
        with (out_dir / "calibrator.pkl").open("wb") as fh:
            pickle.dump(trained.calibrator, fh)


def load_gbdt_artifacts(name: str, out_dir: Path) -> TrainedGBDT:
    """Reload persisted GBDT model, encoder, and optional calibrator."""
    encoder = CategoricalEncoder.from_dict(json.loads((out_dir / "encoder.json").read_text(encoding="utf-8")))
    if name == "catboost":
        from catboost import CatBoostClassifier

        model = CatBoostClassifier()
        model.load_model(str(out_dir / "model.cbm"))
    else:
        from xgboost import XGBClassifier

        model = XGBClassifier()
        model.load_model(str(out_dir / "model.json"))
    calibrator = None
    cal_path = out_dir / "calibrator.pkl"
    if cal_path.exists():
        with cal_path.open("rb") as fh:
            calibrator = pickle.load(fh)
    return TrainedGBDT(
        name=name,
        model=model,
        encoder=encoder,
        calibrator=calibrator,
        feature_names=NUMERIC_FEATURES + CATEGORICAL_FEATURES,
    )


def save_quantile_head(q_bundle: dict[str, Any], out_dir: Path) -> None:
    """Persist p10/p50/p90 quantile head and encoder."""
    out_dir.mkdir(parents=True, exist_ok=True)
    family = str(q_bundle["family"])
    (out_dir / "meta.json").write_text(json.dumps({"family": family}), encoding="utf-8")
    (out_dir / "encoder.json").write_text(json.dumps(q_bundle["encoder"].to_dict()), encoding="utf-8")
    if family == "catboost":
        q_bundle["model"].save_model(str(out_dir / "model.cbm"))
    else:
        for q_name in ("p10", "p50", "p90"):
            q_bundle["models"][q_name].save_model(str(out_dir / f"{q_name}.json"))


def load_quantile_head(out_dir: Path) -> dict[str, Any]:
    """Reload persisted p10/p50/p90 quantile head and encoder."""
    meta = json.loads((out_dir / "meta.json").read_text(encoding="utf-8"))
    family = str(meta["family"])
    encoder = CategoricalEncoder.from_dict(json.loads((out_dir / "encoder.json").read_text(encoding="utf-8")))
    if family == "catboost":
        from catboost import CatBoostRegressor

        model = CatBoostRegressor()
        model.load_model(str(out_dir / "model.cbm"))
        return {"family": "catboost", "model": model, "encoder": encoder}

    from xgboost import XGBRegressor

    models: dict[str, Any] = {}
    for q_name in ("p10", "p50", "p90"):
        reg = XGBRegressor()
        reg.load_model(str(out_dir / f"{q_name}.json"))
        models[q_name] = reg
    return {"family": "xgboost", "models": models, "encoder": encoder}
