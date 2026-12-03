"""Siamese Text Encoder en TensorFlow/Keras (100% CPU, sin Lambda layers, OOF stacking)."""

from __future__ import annotations

import json
import os
import random
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import numpy as np
import polars as pl
import tensorflow as tf
from sklearn.model_selection import StratifiedKFold, StratifiedShuffleSplit
from tensorflow import keras
from tensorflow.keras import layers, ops, regularizers

from scripts.matching import load_rules
from scripts.matching.extractor import CompiledRules, extract_record_v1
from scripts.ml.features import assert_oof_fold_integrity, build_pair_text


@dataclass(frozen=True)
class SiameseConfig:
    """Hiperparámetros compactos y regularizados del Siamese Text Encoder en CPU."""

    max_tokens: int = 2500
    seq_len: int = 24
    embed_dim: int = 32
    conv_filters: int = 32
    dense_dim: int = 32
    dropout: float = 0.2
    l2_reg: float = 1e-4
    margin: float = 1.0
    epochs: int = 25
    batch_size: int = 32
    lr: float = 1e-3
    seed: int = 42
    patience: int = 4


def _set_all_seeds(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    tf.keras.utils.set_random_seed(seed)


def _to_tf_strings(texts: list[str]) -> tf.Tensor:
    return tf.constant([[str(t or "")] for t in texts], dtype=tf.string)


def build_shared_encoder(train_texts: list[str], config: SiameseConfig) -> keras.Model:
    """Construye y adapta la torre compartida exclusivamente sobre `train_texts`."""
    vec = layers.TextVectorization(
        max_tokens=config.max_tokens,
        output_mode="int",
        output_sequence_length=config.seq_len,
        standardize="lower_and_strip_punctuation",
        name="text_vec",
    )
    vec.adapt(_to_tf_strings(train_texts))

    inp = keras.Input(shape=(1,), dtype="string", name="text_input")
    x = vec(inp)
    x = layers.Embedding(
        input_dim=config.max_tokens,
        output_dim=config.embed_dim,
        mask_zero=False,
        name="token_embedding",
    )(x)
    x = layers.SpatialDropout1D(config.dropout)(x)
    x = layers.Conv1D(
        filters=config.conv_filters,
        kernel_size=3,
        padding="same",
        activation="relu",
        kernel_regularizer=regularizers.l2(config.l2_reg),
        name="conv1d_encoder",
    )(x)
    x = layers.GlobalAveragePooling1D(name="gap")(x)
    x = layers.Dropout(config.dropout)(x)
    x = layers.Dense(
        config.dense_dim,
        activation=None,
        kernel_regularizer=regularizers.l2(config.l2_reg),
        name="proj_dense",
    )(x)
    out = layers.UnitNormalization(axis=-1, name="l2_norm")(x)
    return keras.Model(inputs=inp, outputs=out, name="shared_encoder")


def _make_contrastive_loss(margin: float) -> Any:
    def contrastive_loss(y_true: tf.Tensor, y_pred: tf.Tensor) -> tf.Tensor:
        y_t = ops.cast(y_true, "float32")
        cos_sim = ops.clip(ops.squeeze(y_pred, axis=-1), -1.0, 1.0)
        dist_sq = ops.maximum(2.0 - 2.0 * cos_sim, 1e-7)
        dist = ops.sqrt(dist_sq)
        pos_loss = y_t * dist_sq
        neg_loss = (1.0 - y_t) * ops.square(ops.maximum(margin - dist, 0.0))
        return ops.mean(pos_loss + neg_loss)

    return contrastive_loss


def fit_siamese_encoder(
    texts_a: list[str],
    texts_b: list[str],
    labels: list[int],
    val_data: tuple[list[str], list[str], list[int]] | None = None,
    config: SiameseConfig | None = None,
) -> keras.Model:
    """Entrena el Siamese Text Encoder con Contrastive Loss y devuelve `shared_encoder`."""
    cfg = config or SiameseConfig()
    _set_all_seeds(cfg.seed)

    y_arr = np.asarray(labels, dtype=np.float32)
    if val_data is not None:
        tr_a, tr_b, tr_y = texts_a, texts_b, y_arr
        va_a, va_b, va_y = val_data[0], val_data[1], np.asarray(val_data[2], dtype=np.float32)
    elif len(labels) >= 10 and len(set(labels)) >= 2 and min(labels.count(0), labels.count(1)) >= 2:
        splitter = StratifiedShuffleSplit(n_splits=1, test_size=0.15, random_state=cfg.seed)
        tr_idx, va_idx = next(splitter.split(np.zeros(len(labels)), labels))
        tr_a = [texts_a[i] for i in tr_idx]
        tr_b = [texts_b[i] for i in tr_idx]
        tr_y = y_arr[tr_idx]
        va_a = [texts_a[i] for i in va_idx]
        va_b = [texts_b[i] for i in va_idx]
        va_y = y_arr[va_idx]
    else:
        tr_a, tr_b, tr_y = texts_a, texts_b, y_arr
        va_a, va_b, va_y = texts_a, texts_b, y_arr

    shared_encoder = build_shared_encoder(tr_a + tr_b, cfg)

    in_a = keras.Input(shape=(1,), dtype="string", name="side_a")
    in_b = keras.Input(shape=(1,), dtype="string", name="side_b")
    emb_a = shared_encoder(in_a)
    emb_b = shared_encoder(in_b)
    cos_out = layers.Dot(axes=-1, normalize=False, name="cosine_sim")([emb_a, emb_b])

    siamese_net = keras.Model(inputs=[in_a, in_b], outputs=cos_out, name="siamese_net")
    siamese_net.compile(
        optimizer=keras.optimizers.Adam(learning_rate=cfg.lr),
        loss=_make_contrastive_loss(cfg.margin),
    )

    early_stop = keras.callbacks.EarlyStopping(
        monitor="val_loss",
        patience=cfg.patience,
        restore_best_weights=True,
    )
    siamese_net.fit(
        x=[_to_tf_strings(tr_a), _to_tf_strings(tr_b)],
        y=tr_y,
        validation_data=([_to_tf_strings(va_a), _to_tf_strings(va_b)], va_y),
        epochs=cfg.epochs,
        batch_size=cfg.batch_size,
        callbacks=[early_stop],
        verbose=0,
        shuffle=True,
    )
    return shared_encoder


def score_pairs_cosine(
    encoder: keras.Model,
    texts_a: list[str],
    texts_b: list[str],
    batch_size: int = 256,
) -> list[float]:
    """Calcula similitud coseno en [-1, 1] entre pares de textos usando `shared_encoder`."""
    if not texts_a:
        return []
    emb_a = encoder.predict(_to_tf_strings(texts_a), batch_size=batch_size, verbose=0)
    emb_b = encoder.predict(_to_tf_strings(texts_b), batch_size=batch_size, verbose=0)
    sims = np.sum(emb_a * emb_b, axis=-1)
    return [float(np.clip(s, -1.0, 1.0)) for s in sims]


def fit_predict_oof_cosine(
    train_rows: list[dict[str, Any]],
    n_splits: int = 5,
    seed: int = 42,
    config: SiameseConfig | None = None,
) -> tuple[list[float], dict[str, Any]]:
    """Genera `cosine_sim_siamese` Out-of-Fold estrictamente dentro de `entrenamiento`."""
    cfg = config or SiameseConfig(seed=seed)
    n_samples = len(train_rows)
    y = np.asarray([int(r["y"]) for r in train_rows], dtype=np.int64)
    texts_a = [str(r["text_a"]) for r in train_rows]
    texts_b = [str(r["text_b"]) for r in train_rows]

    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    oof_scores = [0.0] * n_samples
    fold_assignments = [-1] * n_samples

    for fold_id, (tr_idx, va_idx) in enumerate(skf.split(np.zeros(n_samples), y)):
        fold_cfg = SiameseConfig(
            max_tokens=cfg.max_tokens,
            seq_len=cfg.seq_len,
            embed_dim=cfg.embed_dim,
            conv_filters=cfg.conv_filters,
            dense_dim=cfg.dense_dim,
            dropout=cfg.dropout,
            l2_reg=cfg.l2_reg,
            margin=cfg.margin,
            epochs=cfg.epochs,
            batch_size=cfg.batch_size,
            lr=cfg.lr,
            seed=seed + fold_id,
            patience=cfg.patience,
        )
        tr_a = [texts_a[i] for i in tr_idx]
        tr_b = [texts_b[i] for i in tr_idx]
        tr_y = [int(y[i]) for i in tr_idx]
        va_a = [texts_a[i] for i in va_idx]
        va_b = [texts_b[i] for i in va_idx]
        va_y = [int(y[i]) for i in va_idx]

        encoder = fit_siamese_encoder(
            tr_a,
            tr_b,
            tr_y,
            val_data=(va_a, va_b, va_y),
            config=fold_cfg,
        )
        preds = score_pairs_cosine(encoder, va_a, va_b)
        for idx, pred in zip(va_idx, preds, strict=False):
            oof_scores[int(idx)] = float(pred)
            fold_assignments[int(idx)] = fold_id

    assert_oof_fold_integrity(fold_assignments, n_samples=n_samples, n_splits=n_splits)
    meta = {
        "n_splits": n_splits,
        "seed": seed,
        "n_samples": n_samples,
        "fold_assignments": fold_assignments,
        "config": asdict(cfg),
    }
    return oof_scores, meta


def save_encoder(encoder: keras.Model, out_dir: Path, metadata: dict[str, Any]) -> Path:
    """Guarda `shared_encoder.keras` y `siamese_meta.json` en `out_dir`."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    encoder.save(out_dir / "shared_encoder.keras")
    (out_dir / "siamese_meta.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return out_dir


def load_encoder(model_dir: Path) -> tuple[keras.Model, dict[str, Any]]:
    """Carga `shared_encoder.keras` y `siamese_meta.json` desde `model_dir`."""
    model_dir = Path(model_dir)
    encoder = keras.models.load_model(model_dir / "shared_encoder.keras")
    meta_path = model_dir / "siamese_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    return encoder, meta


def extract_f3_distant_pairs(
    data_dir: Path,
    forbidden_skus: set[tuple[str, str]],
    max_pairs: int = 2000,
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Extrae pares F3 (distant supervision por GTIN global) filtrando SKUs de calibracion/test."""
    prod_dir = Path(data_dir) / "tablas" / "productos"
    parquets = sorted(prod_dir.glob("*.parquet"))
    if not parquets:
        return []

    df = pl.concat([pl.read_parquet(p) for p in parquets], how="diagonal_relaxed")
    needed = ["retailer", "sku_id", "raw_name", "brand", "gtin", "gtin_interno", "measurement_unit"]
    for col in needed:
        if col not in df.columns:
            df = df.with_columns(pl.lit(None).alias(col))

    rows = df.select(needed).unique(subset=["retailer", "sku_id"], keep="last").to_dicts()
    compiled = CompiledRules(load_rules())

    by_gtin: dict[str, list[dict[str, Any]]] = {}
    clean_skus: list[dict[str, Any]] = []
    for r in rows:
        ret = str(r.get("retailer") or "").strip().lower()
        sid = str(r.get("sku_id") or "").strip()
        if not ret or not sid or (ret, sid) in forbidden_skus:
            continue
        gtin = str(r.get("gtin") or "").strip()
        if not gtin or bool(r.get("gtin_interno", False)):
            continue
        ext = extract_record_v1(r.get("raw_name"), r.get("brand"), r.get("measurement_unit"), compiled)
        item = {
            "retailer": ret,
            "sku_id": sid,
            "raw_name": r.get("raw_name") or "",
            "brand": r.get("brand") or "",
            "gtin": gtin,
            "text": build_pair_text(r.get("raw_name"), r.get("brand"), ext),
        }
        by_gtin.setdefault(gtin, []).append(item)
        clean_skus.append(item)

    positives: list[dict[str, Any]] = []
    for _gtin, group in sorted(by_gtin.items()):
        per_ret: dict[str, dict[str, Any]] = {}
        for item in group:
            per_ret.setdefault(item["retailer"], item)
        rets = sorted(per_ret.keys())
        for i in range(len(rets)):
            for j in range(i + 1, len(rets)):
                a, b = per_ret[rets[i]], per_ret[rets[j]]
                positives.append(
                    {
                        "a": {"retailer": a["retailer"], "sku_id": a["sku_id"]},
                        "b": {"retailer": b["retailer"], "sku_id": b["sku_id"]},
                        "text_a": a["text"],
                        "text_b": b["text"],
                        "y": 1,
                        "source": "f3_distant",
                    }
                )

    rng = random.Random(seed)
    rng.shuffle(positives)
    half_cap = max(1, max_pairs // 2)
    positives = positives[:half_cap]

    negatives: list[dict[str, Any]] = []
    if len(clean_skus) >= 2 and positives:
        target_neg = len(positives)
        attempts = 0
        while len(negatives) < target_neg and attempts < target_neg * 20:
            attempts += 1
            a = rng.choice(clean_skus)
            b = rng.choice(clean_skus)
            if a["retailer"] == b["retailer"] or a["gtin"] == b["gtin"]:
                continue
            negatives.append(
                {
                    "a": {"retailer": a["retailer"], "sku_id": a["sku_id"]},
                    "b": {"retailer": b["retailer"], "sku_id": b["sku_id"]},
                    "text_a": a["text"],
                    "text_b": b["text"],
                    "y": 0,
                    "source": "f3_distant",
                }
            )

    combined = positives + negatives
    rng.shuffle(combined)
    return combined[:max_pairs]
