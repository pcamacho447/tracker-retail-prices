"""Wrapper de inferencia para modelos GBDT v2 (XGBoost/CatBoost + Siamesa opcional + calibración)."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from scripts.ml.features import CATEGORICAL_FEATURES, NUMERIC_FEATURES


@dataclass(frozen=True)
class ProbabilityCalibrator:
    """Calibrador serializable en JSON (isotonic, platt o identity)."""

    method: str
    params: dict[str, Any]

    def transform(self, probs: list[float] | np.ndarray) -> np.ndarray:
        arr = np.asarray(probs, dtype=np.float64)
        if arr.size == 0:
            return arr
        if self.method == "isotonic":
            xs = np.asarray(self.params["x_thresholds"], dtype=np.float64)
            ys = np.asarray(self.params["y_thresholds"], dtype=np.float64)
            out = np.interp(arr, xs, ys)
            return np.clip(out, 1e-6, 1.0 - 1e-6)
        if self.method == "platt":
            coef = float(self.params["coef"])
            intercept = float(self.params["intercept"])
            clipped = np.clip(arr, 1e-6, 1.0 - 1e-6)
            logits = np.log(clipped / (1.0 - clipped))
            z = np.clip(coef * logits + intercept, -30.0, 30.0)
            return 1.0 / (1.0 + np.exp(-z))
        if self.method == "temperature":
            temp = max(float(self.params.get("temperature", 1.0)), 1e-3)
            bias = float(self.params.get("bias", 0.0))
            clipped = np.clip(arr, 1e-6, 1.0 - 1e-6)
            logits = np.log(clipped / (1.0 - clipped))
            z = np.clip(logits / temp + bias, -30.0, 30.0)
            return 1.0 / (1.0 + np.exp(-z))
        return np.clip(arr, 1e-6, 1.0 - 1e-6)

    def to_dict(self) -> dict[str, Any]:
        return {"method": self.method, "params": self.params}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProbabilityCalibrator:
        return cls(method=str(data.get("method", "identity")), params=dict(data.get("params", {})))


def build_feature_dataframe(
    rows: list[dict[str, Any]],
    feature_columns: tuple[str, ...] | list[str],
    categorical_features: tuple[str, ...] | list[str],
    category_vocab: dict[str, list[str]],
    *,
    for_catboost: bool = False,
) -> pd.DataFrame:
    """Construye un DataFrame con tipos estrictos y manejo seguro de categorías no vistas."""
    cat_set = set(categorical_features)
    data: dict[str, Any] = {}
    for col in feature_columns:
        if col in cat_set:
            allowed = category_vocab.get(col, [])
            allowed_set = set(allowed)
            fallback = allowed[0] if allowed else "u"
            vals: list[str] = []
            for r in rows:
                v = str(r.get(col) or fallback).strip() or fallback
                if allowed_set and v not in allowed_set and not for_catboost:
                    v = fallback
                vals.append(v)
            if for_catboost:
                data[col] = pd.Series(vals, dtype="object")
            else:
                cats = allowed if allowed else sorted(set(vals))
                data[col] = pd.Categorical(vals, categories=cats)
        else:
            num_vals: list[float] = []
            for r in rows:
                raw = r.get(col, 0.0)
                try:
                    fval = float(raw) if raw is not None else 0.0
                except (TypeError, ValueError):
                    fval = 0.0
                num_vals.append(fval if math.isfinite(fval) else 0.0)
            data[col] = pd.Series(num_vals, dtype="float64")
    return pd.DataFrame(data, columns=list(feature_columns))


@dataclass
class MLMatcherBundle:
    """Bundle completo de inferencia para `scripts/matching/probabilistico.py`."""

    scorer_name: str
    model_version: str
    content_hash: str
    rules_version: str
    feature_columns: list[str]
    categorical_features: list[str]
    numeric_features: list[str]
    category_vocab: dict[str, list[str]]
    uses_siamese: bool
    umbral_abstencion_bajo: float
    umbral_n3_informativo: float | None
    n3_auto_enabled: bool
    calibrator: ProbabilityCalibrator
    _model: Any
    _siamese_encoder: Any | None = None

    def score_raw(
        self,
        rows: list[dict[str, Any]],
        texts_a: list[str] | None = None,
        texts_b: list[str] | None = None,
    ) -> list[float]:
        if not rows:
            return []
        enriched = [dict(r) for r in rows]
        if self.uses_siamese and self._siamese_encoder is not None:
            from scripts.ml.siamese_encoder import score_pairs_cosine

            ta = texts_a if texts_a is not None else [str(r.get("text_a") or "") for r in enriched]
            tb = texts_b if texts_b is not None else [str(r.get("text_b") or "") for r in enriched]
            cos_sims = score_pairs_cosine(self._siamese_encoder, ta, tb)
            for r, cs in zip(enriched, cos_sims, strict=False):
                r["cosine_sim_siamese"] = float(cs)

        df = build_feature_dataframe(
            enriched,
            feature_columns=self.feature_columns,
            categorical_features=self.categorical_features,
            category_vocab=self.category_vocab,
            for_catboost=(self.scorer_name == "catboost"),
        )
        probs = self._model.predict_proba(df)[:, 1]
        return [float(p) for p in probs]

    def score_features(
        self,
        rows: list[dict[str, Any]],
        texts_a: list[str] | None = None,
        texts_b: list[str] | None = None,
    ) -> list[float]:
        if not rows:
            return []
        raw = self.score_raw(rows, texts_a=texts_a, texts_b=texts_b)
        cal = self.calibrator.transform(raw)
        return [float(np.clip(p, 0.0, 1.0)) for p in cal]


def save_ml_bundle(
    out_dir: Path,
    *,
    scorer_name: str,
    model: Any,
    rules_version: str,
    feature_columns: list[str],
    category_vocab: dict[str, list[str]],
    uses_siamese: bool,
    calibrator: ProbabilityCalibrator,
    umbral_abstencion_bajo: float,
    umbral_n3_informativo: float | None,
    siamese_encoder: Any | None = None,
    siamese_meta: dict[str, Any] | None = None,
    version_tag: str = "v2.0.0",
    extra_meta: dict[str, Any] | None = None,
) -> Path:
    """Guarda un bundle ML reproducible en `out_dir`."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if scorer_name == "xgboost":
        model_file = "model.ubj"
        model.save_model(out_dir / model_file)
    elif scorer_name == "catboost":
        model_file = "model.cbm"
        model.save_model(str(out_dir / model_file))
    else:
        raise ValueError(f"Scorer no soportado: {scorer_name}")

    if uses_siamese and siamese_encoder is not None:
        from scripts.ml.siamese_encoder import save_encoder

        save_encoder(siamese_encoder, out_dir / "siamese", siamese_meta or {})

    cat_feats = [c for c in feature_columns if c in set(CATEGORICAL_FEATURES)]
    num_feats = [c for c in feature_columns if c in set(NUMERIC_FEATURES)]

    meta_payload: dict[str, Any] = {
        "schema_version": 2,
        "scorer_name": scorer_name,
        "model_file": model_file,
        "rules_version": rules_version,
        "feature_columns": feature_columns,
        "categorical_features": cat_feats,
        "numeric_features": num_feats,
        "category_vocab": category_vocab,
        "uses_siamese": uses_siamese,
        "umbral_abstencion_bajo": round(float(umbral_abstencion_bajo), 6),
        "umbral_n3_informativo": (
            round(float(umbral_n3_informativo), 6) if umbral_n3_informativo is not None else None
        ),
        "n3_auto_enabled": False,
        "calibrator": calibrator.to_dict(),
    }
    if extra_meta:
        for k, v in extra_meta.items():
            if k not in ("n3_auto_enabled",):
                meta_payload[k] = v
    canon = json.dumps(meta_payload, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8")
    c_hash = hashlib.sha256(canon + (out_dir / model_file).read_bytes()).hexdigest()
    meta_payload["content_hash"] = c_hash
    meta_payload["model_version"] = f"{scorer_name}-{version_tag}+{c_hash[:12]}"

    (out_dir / "bundle_meta.json").write_text(
        json.dumps(meta_payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return out_dir


def load_ml_scorer(model_dir: Path) -> MLMatcherBundle:
    """Carga un bundle ML (`xgboost_v2` o `catboost_v2`) para inferencia."""
    model_dir = Path(model_dir)
    meta = json.loads((model_dir / "bundle_meta.json").read_text(encoding="utf-8"))
    scorer_name = str(meta["scorer_name"])
    model_file = model_dir / str(meta["model_file"])

    model: Any
    if scorer_name == "xgboost":
        import xgboost as xgb

        model = xgb.XGBClassifier()
        model.load_model(model_file)
    elif scorer_name == "catboost":
        from catboost import CatBoostClassifier

        model = CatBoostClassifier()
        model.load_model(str(model_file))
    else:
        raise ValueError(f"Scorer desconocido en bundle_meta.json: {scorer_name}")

    siamese_encoder = None
    if bool(meta.get("uses_siamese", False)) and (model_dir / "siamese").exists():
        from scripts.ml.siamese_encoder import load_encoder

        siamese_encoder, _ = load_encoder(model_dir / "siamese")

    return MLMatcherBundle(
        scorer_name=scorer_name,
        model_version=str(meta["model_version"]),
        content_hash=str(meta["content_hash"]),
        rules_version=str(meta["rules_version"]),
        feature_columns=list(meta["feature_columns"]),
        categorical_features=list(meta["categorical_features"]),
        numeric_features=list(meta["numeric_features"]),
        category_vocab=dict(meta["category_vocab"]),
        uses_siamese=bool(meta.get("uses_siamese", False)),
        umbral_abstencion_bajo=float(meta["umbral_abstencion_bajo"]),
        umbral_n3_informativo=(
            float(meta["umbral_n3_informativo"]) if meta.get("umbral_n3_informativo") is not None else None
        ),
        n3_auto_enabled=False,
        calibrator=ProbabilityCalibrator.from_dict(meta["calibrator"]),
        _model=model,
        _siamese_encoder=siamese_encoder,
    )
