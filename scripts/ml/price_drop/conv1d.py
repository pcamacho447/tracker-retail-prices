"""Lightweight causal Conv1D (TensorFlow/Keras) with explicit is_observed gap mask."""

from __future__ import annotations

import json
import os
import pickle
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl

from scripts.ml.price_drop.config import PriceDropConfig
from scripts.ml.price_drop.dataset import NUMERIC_FEATURES

SEQ_CHANNELS: tuple[str, ...] = (
    "is_observed",
    "rel_price_norm",
    "has_promo",
    "has_card",
    "mp_gap_clipped",
    "in_campaign",
)


def build_causal_sequence_tensor(
    raw_history_df: pl.DataFrame,
    target_keys_df: pl.DataFrame,
    seq_len: int = 14,
) -> Any:
    """Build (N, seq_len, 6) float32 causal sequence tensor strictly reading d_ord <= t_ord."""
    import numpy as np

    n_rows = target_keys_df.height
    tensor = np.zeros((n_rows, seq_len, len(SEQ_CHANNELS)), dtype=np.float32)
    if n_rows == 0 or raw_history_df.is_empty():
        return tensor

    hist = raw_history_df.sort(["retailer", "sku_id", "dt"])
    h_ret = hist["retailer"].to_list()
    h_sku = hist["sku_id"].to_list()
    h_ord = np.array([d.toordinal() for d in hist["dt"].to_list()], dtype=np.int32)
    h_price = hist["target_price"].to_numpy().astype(np.float32, copy=False)
    h_promo = hist["has_promo"].to_numpy().astype(np.float32, copy=False)
    h_card = hist["has_card"].to_numpy().astype(np.float32, copy=False)
    h_mp = hist["mp_gap_clipped"].to_numpy().astype(np.float32, copy=False)
    h_camp = hist["in_campaign"].to_numpy().astype(np.float32, copy=False)

    # Index contiguous slices per (retailer, sku_id)
    sku_slices: dict[tuple[str, str], tuple[int, int]] = {}
    start_idx = 0
    prev_key = (h_ret[0], h_sku[0])
    for idx in range(1, len(h_ret)):
        key = (h_ret[idx], h_sku[idx])
        if key != prev_key:
            sku_slices[prev_key] = (start_idx, idx)
            start_idx = idx
            prev_key = key
    sku_slices[prev_key] = (start_idx, len(h_ret))

    t_ret = target_keys_df["retailer"].to_list()
    t_sku = target_keys_df["sku_id"].to_list()
    t_ord_arr = [d.toordinal() for d in target_keys_df["dt"].to_list()]
    t_price_arr = target_keys_df["target_price"].to_list()

    for i in range(n_rows):
        sl = sku_slices.get((t_ret[i], t_sku[i]))
        if sl is None:
            continue
        s0, s1 = sl
        t_ord = t_ord_arr[i]
        p_t = float(t_price_arr[i])
        if p_t <= 0.0:
            continue
        win_start = t_ord - seq_len + 1
        ords = h_ord[s0:s1]
        lo = int(np.searchsorted(ords, win_start, side="left"))
        hi = int(np.searchsorted(ords, t_ord, side="right"))
        for j in range(s0 + lo, s0 + hi):
            slot = int(h_ord[j] - win_start)
            tensor[i, slot, 0] = 1.0
            tensor[i, slot, 1] = float(np.clip((h_price[j] - p_t) / p_t, -1.0, 1.0))
            tensor[i, slot, 2] = float(h_promo[j])
            tensor[i, slot, 3] = float(h_card[j])
            tensor[i, slot, 4] = float(h_mp[j])
            tensor[i, slot, 5] = float(h_camp[j])

    return tensor


@dataclass
class TrainedConv1D:
    """Container for trained causal Conv1D model and train-fitted scaler."""

    model: Any
    scaler_mean: Any
    scaler_std: Any
    retailer_vocab: tuple[str, ...]
    seq_len: int
    feature_names: tuple[str, ...]
    calibrator: Any | None = None


def _encode_tabular(df: pl.DataFrame, retailer_vocab: tuple[str, ...]) -> Any:
    import numpy as np

    num = df.select(list(NUMERIC_FEATURES)).to_numpy().astype(np.float32, copy=False)
    num = np.nan_to_num(num, nan=0.0, posinf=0.0, neginf=0.0)
    ret_map = {r: idx for idx, r in enumerate(retailer_vocab)}
    oh = np.zeros((df.height, len(retailer_vocab) + 1), dtype=np.float32)
    for i, r in enumerate(df["retailer"].to_list()):
        oh[i, ret_map.get(str(r), len(retailer_vocab))] = 1.0
    return np.hstack([num, oh]).astype(np.float32, copy=False)


def train_conv1d(
    raw_history_df: pl.DataFrame,
    df_train: pl.DataFrame,
    df_val: pl.DataFrame | None,
    cfg: PriceDropConfig,
) -> TrainedConv1D:
    """Train causal Conv1D + tabular branch with stratified max_nn_rows cap."""
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    import numpy as np
    import tensorflow as tf

    tf.keras.utils.set_random_seed(cfg.seed)

    if df_train.height > cfg.max_nn_rows:
        pos_df = df_train.filter(pl.col("y_drop") == 1)
        neg_df = df_train.filter(pl.col("y_drop") == 0)
        frac = cfg.max_nn_rows / df_train.height
        n_pos = max(1, int(round(pos_df.height * frac)))
        n_neg = max(1, cfg.max_nn_rows - n_pos)
        df_tr = pl.concat(
            [
                pos_df.sample(n=min(n_pos, pos_df.height), seed=cfg.seed),
                neg_df.sample(n=min(n_neg, neg_df.height), seed=cfg.seed),
            ]
        ).sample(fraction=1.0, shuffle=True, seed=cfg.seed)
    else:
        df_tr = df_train

    retailer_vocab = tuple(sorted({str(r) for r in df_tr["retailer"].to_list()}))
    x_tab_tr = _encode_tabular(df_tr, retailer_vocab)
    mean = x_tab_tr.mean(axis=0, keepdims=True)
    std = np.where(x_tab_tr.std(axis=0, keepdims=True) < 1e-6, 1.0, x_tab_tr.std(axis=0, keepdims=True))
    x_tab_tr = ((x_tab_tr - mean) / std).astype(np.float32)
    x_seq_tr = build_causal_sequence_tensor(raw_history_df, df_tr, seq_len=cfg.nn_seq_len)
    y_tr = df_tr["y_drop"].to_numpy().astype(np.float32)

    n_pos_val = float(y_tr.sum())
    n_neg_val = float(len(y_tr) - n_pos_val)
    class_weight = {0: 1.0, 1: max(1.0, n_neg_val / max(n_pos_val, 1.0))}

    seq_in = tf.keras.Input(shape=(cfg.nn_seq_len, len(SEQ_CHANNELS)), name="seq_in")
    x = tf.keras.layers.Conv1D(24, 3, padding="causal", activation="relu")(seq_in)
    x = tf.keras.layers.Conv1D(24, 3, dilation_rate=2, padding="causal", activation="relu")(x)
    x = tf.keras.layers.GlobalAveragePooling1D()(x)

    tab_in = tf.keras.Input(shape=(x_tab_tr.shape[1],), name="tab_in")
    merged = tf.keras.layers.Concatenate()([x, tab_in])
    h = tf.keras.layers.Dense(32, activation="relu")(merged)
    h = tf.keras.layers.Dropout(0.2)(h)
    out = tf.keras.layers.Dense(1, activation="sigmoid")(h)

    model = tf.keras.Model(inputs=[seq_in, tab_in], outputs=out)
    model.compile(
        optimizer=tf.keras.optimizers.Adam(learning_rate=1e-3),
        loss="binary_crossentropy",
    )

    fit_kwargs: dict[str, Any] = {
        "epochs": cfg.nn_epochs,
        "batch_size": 256,
        "class_weight": class_weight,
        "verbose": 0,
    }
    if df_val is not None and df_val.height > 0:
        x_tab_va = ((_encode_tabular(df_val, retailer_vocab) - mean) / std).astype(np.float32)
        x_seq_va = build_causal_sequence_tensor(raw_history_df, df_val, seq_len=cfg.nn_seq_len)
        y_va = df_val["y_drop"].to_numpy().astype(np.float32)
        fit_kwargs["validation_data"] = ([x_seq_va, x_tab_va], y_va)
        fit_kwargs["callbacks"] = [
            tf.keras.callbacks.EarlyStopping(monitor="val_loss", patience=2, restore_best_weights=True)
        ]

    model.fit([x_seq_tr, x_tab_tr], y_tr, **fit_kwargs)

    return TrainedConv1D(
        model=model,
        scaler_mean=mean.astype(np.float32),
        scaler_std=std.astype(np.float32),
        retailer_vocab=retailer_vocab,
        seq_len=cfg.nn_seq_len,
        feature_names=NUMERIC_FEATURES,
        calibrator=None,
    )


def predict_conv1d(trained: TrainedConv1D, raw_history_df: pl.DataFrame, df: pl.DataFrame) -> Any:
    """Predict probabilities in [0, 1] as float32."""
    import numpy as np

    if df.height == 0:
        return np.zeros((0,), dtype=np.float32)

    x_tab = ((_encode_tabular(df, trained.retailer_vocab) - trained.scaler_mean) / trained.scaler_std).astype(
        np.float32
    )
    x_seq = build_causal_sequence_tensor(raw_history_df, df, seq_len=trained.seq_len)
    raw_p = trained.model.predict([x_seq, x_tab], batch_size=512, verbose=0).reshape(-1)
    raw_p = np.clip(np.asarray(raw_p, dtype=np.float64), 1e-6, 1.0 - 1e-6)
    if trained.calibrator is not None:
        logits = np.log(raw_p / (1.0 - raw_p)).reshape(-1, 1)
        raw_p = trained.calibrator.predict_proba(logits)[:, 1]
    return np.clip(raw_p, 0.0, 1.0).astype(np.float32)


def save_conv1d(trained: TrainedConv1D, out_dir: Path) -> None:
    """Persist Keras model, scaler, and optional calibrator."""
    out_dir.mkdir(parents=True, exist_ok=True)
    trained.model.save(str(out_dir / "model.keras"))
    meta = {
        "scaler_mean": trained.scaler_mean.tolist(),
        "scaler_std": trained.scaler_std.tolist(),
        "retailer_vocab": list(trained.retailer_vocab),
        "seq_len": trained.seq_len,
        "feature_names": list(trained.feature_names),
    }
    (out_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    if trained.calibrator is not None:
        with (out_dir / "calibrator.pkl").open("wb") as fh:
            pickle.dump(trained.calibrator, fh)


def load_conv1d(out_dir: Path) -> TrainedConv1D:
    """Reload persisted causal Conv1D model, scaler, and optional calibrator."""
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    import numpy as np
    import tensorflow as tf

    model = tf.keras.models.load_model(str(out_dir / "model.keras"))
    meta = json.loads((out_dir / "meta.json").read_text(encoding="utf-8"))
    calibrator = None
    cal_path = out_dir / "calibrator.pkl"
    if cal_path.exists():
        with cal_path.open("rb") as fh:
            calibrator = pickle.load(fh)
    return TrainedConv1D(
        model=model,
        scaler_mean=np.asarray(meta["scaler_mean"], dtype=np.float32),
        scaler_std=np.asarray(meta["scaler_std"], dtype=np.float32),
        retailer_vocab=tuple(meta["retailer_vocab"]),
        seq_len=int(meta["seq_len"]),
        feature_names=tuple(meta["feature_names"]),
        calibrator=calibrator,
    )
