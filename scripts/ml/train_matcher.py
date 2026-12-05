"""Entrenamiento, calibración, ablation, SHAP, Error Analysis y generación de artefactos ML v2."""

from __future__ import annotations

import argparse
import json
import math
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from catboost import CatBoostClassifier, Pool
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score
from xgboost import DMatrix, XGBClassifier

from scripts.matching import load_rules
from scripts.matching.fs_model import DEFAULT_FS_WEIGHTS_PATH, FSModel, load_fs_model
from scripts.ml.features import (
    ALL_FEATURES,
    CATEGORICAL_FEATURES,
    assert_no_split_leakage,
    load_split_datasets,
    normalized_train_weights,
)
from scripts.ml.scorer import (
    ProbabilityCalibrator,
    build_feature_dataframe,
    load_ml_scorer,
    save_ml_bundle,
)
from scripts.ml.siamese_encoder import (
    SiameseConfig,
    extract_f3_distant_pairs,
    fit_predict_oof_cosine,
    fit_siamese_encoder,
    score_pairs_cosine,
)
from scripts.referencia.estadistica import precision_verdict, wilson

LIMA_TZ = timezone(timedelta(hours=-5))
BASE_FEATURES: list[str] = [c for c in ALL_FEATURES if c != "cosine_sim_siamese"]
SIAMESE_FEATURES: list[str] = list(ALL_FEATURES)


def compute_ece(y_true: list[int] | np.ndarray, y_prob: list[float] | np.ndarray, n_bins: int = 10) -> float:
    """Expected Calibration Error (ECE) en [0, 1] con `n_bins` uniformes."""
    yt = np.asarray(y_true, dtype=np.float64)
    yp = np.asarray(y_prob, dtype=np.float64)
    if yt.size == 0:
        return 0.0
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        mask = (yp >= lo) & (yp <= hi if i == n_bins - 1 else yp < hi)
        if not np.any(mask):
            continue
        acc = float(np.mean(yt[mask]))
        conf = float(np.mean(yp[mask]))
        ece += (float(np.sum(mask)) / float(yt.size)) * abs(acc - conf)
    return float(ece)


def evaluate_binary_predictions(y_true: list[int], y_prob: list[float]) -> dict[str, Any]:
    """Calcula ROC-AUC, PR-AUC, Brier, LogLoss y ECE de forma segura ante clases únicas."""
    n = len(y_true)
    n_pos = sum(1 for y in y_true if y == 1)
    n_neg = n - n_pos
    if n == 0:
        return {"n": 0, "n_pos": 0, "n_neg": 0, "roc_auc": 0.0, "pr_auc": 0.0, "brier": 0.0, "logloss": 0.0, "ece": 0.0}
    yp = np.clip(np.asarray(y_prob, dtype=np.float64), 1e-6, 1.0 - 1e-6)
    yt = np.asarray(y_true, dtype=np.int64)
    roc = float(roc_auc_score(yt, yp)) if (n_pos > 0 and n_neg > 0) else 0.0
    pr = float(average_precision_score(yt, yp)) if n_pos > 0 else 0.0
    brier = float(brier_score_loss(yt, yp))
    ll = float(log_loss(yt, yp, labels=[0, 1]))
    ece = compute_ece(yt, yp, n_bins=10)
    return {
        "n": n,
        "n_pos": n_pos,
        "n_neg": n_neg,
        "roc_auc": round(roc, 6),
        "pr_auc": round(pr, 6),
        "brier": round(brier, 6),
        "logloss": round(ll, 6),
        "ece": round(ece, 6),
    }


def fit_calibrators_on_calibracion(
    y_cal: list[int],
    raw_probs_cal: list[float],
) -> tuple[str, ProbabilityCalibrator, dict[str, dict[str, Any]]]:
    """Ajusta Isotónica y Platt exclusivamente sobre `calibracion` y elige el menor Brier."""
    yt = np.asarray(y_cal, dtype=np.int64)
    yp = np.clip(np.asarray(raw_probs_cal, dtype=np.float64), 1e-6, 1.0 - 1e-6)
    if len(set(y_cal)) < 2 or len(y_cal) < 4:
        ident = ProbabilityCalibrator("identity", {})
        m = evaluate_binary_predictions(y_cal, raw_probs_cal)
        return "identity", ident, {"identity": m}

    # 1. Isotonic
    iso = IsotonicRegression(out_of_bounds="clip")
    iso.fit(yp, yt)
    iso_cal = ProbabilityCalibrator(
        "isotonic",
        {
            "x_thresholds": [float(x) for x in iso.X_thresholds_],
            "y_thresholds": [float(y) for y in iso.y_thresholds_],
        },
    )
    iso_probs = [float(v) for v in iso_cal.transform(yp)]
    iso_metrics = evaluate_binary_predictions(y_cal, iso_probs)

    # 2. Platt scaling (regresión logística sobre logits)
    logits = np.log(yp / (1.0 - yp)).reshape(-1, 1)
    lr = LogisticRegression(C=1.0, max_iter=1000, random_state=42)
    lr.fit(logits, yt)
    platt_cal = ProbabilityCalibrator(
        "platt",
        {"coef": float(lr.coef_[0][0]), "intercept": float(lr.intercept_[0])},
    )
    platt_probs = [float(v) for v in platt_cal.transform(yp)]
    platt_metrics = evaluate_binary_predictions(y_cal, platt_probs)

    candidates = {"isotonic": (iso_cal, iso_metrics), "platt": (platt_cal, platt_metrics)}
    best_name = min(candidates.keys(), key=lambda k: candidates[k][1]["brier"])
    return best_name, candidates[best_name][0], {"isotonic": iso_metrics, "platt": platt_metrics}


def _make_stratified_group_folds(
    y: list[int] | np.ndarray,
    groups: list[str] | None = None,
    n_splits: int = 5,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Genera folds estratificados por grupo asegurando ambas clases en train y val."""
    from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold

    yt = np.asarray(y, dtype=np.int64)
    n_pos = int(np.sum(yt == 1))
    n_neg = int(np.sum(yt == 0))
    if len(yt) < 4 or n_pos < 2 or n_neg < 2:
        return []

    max_k = min(n_splits, n_pos, n_neg)
    if groups is not None:
        n_groups = len(set(groups))
        max_k = min(max_k, n_groups)
        for k in range(max_k, 1, -1):
            splitter = StratifiedGroupKFold(n_splits=k)
            folds = list(splitter.split(np.zeros(len(yt)), yt, groups))
            if all(len(np.unique(yt[tr])) == 2 and len(np.unique(yt[va])) == 2 for tr, va in folds):
                return folds
        return []

    for k in range(max_k, 1, -1):
        splitter = StratifiedKFold(n_splits=k, shuffle=True, random_state=42)
        folds = list(splitter.split(np.zeros(len(yt)), yt))
        if all(len(np.unique(yt[tr])) == 2 and len(np.unique(yt[va])) == 2 for tr, va in folds):
            return folds
    return []


def _fit_gbdt_with_inner_cv(
    family: str,
    X_tr: pd.DataFrame,
    y_train: list[int],
    w_train: list[float],
    groups_train: list[str] | None,
    *,
    cat_cols: list[str] | None = None,
    seed: int = 42,
    n_splits: int = 5,
) -> Any:
    """Entrena XGBoost/CatBoost usando CV interno en `entrenamiento` para elegir iteraciones; nunca usa `X_cal`."""
    y_arr = np.asarray(y_train, dtype=np.int64)
    w_arr = np.asarray(w_train, dtype=np.float64)
    folds = _make_stratified_group_folds(y_arr, groups_train, n_splits=n_splits)

    if family == "xgboost":
        from xgboost import XGBClassifier

        fold_iters: list[int] = []
        for tr_idx, va_idx in folds:
            cv_clf = XGBClassifier(
                n_estimators=400,
                max_depth=4,
                learning_rate=0.05,
                subsample=0.85,
                colsample_bytree=0.85,
                reg_lambda=1.0,
                enable_categorical=True,
                eval_metric="logloss",
                early_stopping_rounds=25,
                random_state=seed,
                n_jobs=4,
            )
            cv_clf.fit(
                X_tr.iloc[tr_idx],
                y_arr[tr_idx],
                sample_weight=w_arr[tr_idx],
                eval_set=[(X_tr.iloc[va_idx], y_arr[va_idx])],
                verbose=False,
            )
            best_it = getattr(cv_clf, "best_iteration", None)
            fold_iters.append(int(best_it) + 1 if best_it is not None else 400)

        best_n_estimators = max(10, int(np.median(fold_iters))) if fold_iters else 150
        clf = XGBClassifier(
            n_estimators=best_n_estimators,
            max_depth=4,
            learning_rate=0.05,
            subsample=0.85,
            colsample_bytree=0.85,
            reg_lambda=1.0,
            enable_categorical=True,
            eval_metric="logloss",
            random_state=seed,
            n_jobs=4,
        )
        clf.fit(X_tr, y_arr, sample_weight=w_arr, verbose=False)
        return clf

    from catboost import CatBoostClassifier

    fold_iters = []
    for tr_idx, va_idx in folds:
        cv_clf = CatBoostClassifier(
            iterations=500,
            depth=5,
            learning_rate=0.05,
            l2_leaf_reg=3.0,
            loss_function="Logloss",
            eval_metric="Logloss",
            random_seed=seed,
            thread_count=4,
            verbose=False,
        )
        cv_clf.fit(
            X_tr.iloc[tr_idx],
            y_arr[tr_idx],
            sample_weight=w_arr[tr_idx],
            cat_features=cat_cols or [],
            eval_set=(X_tr.iloc[va_idx], y_arr[va_idx]),
            early_stopping_rounds=30,
            verbose=False,
        )
        best_it = cv_clf.get_best_iteration()
        fold_iters.append(int(best_it) + 1 if best_it is not None and best_it >= 0 else 500)

    best_iterations = max(10, int(np.median(fold_iters))) if fold_iters else 200
    clf = CatBoostClassifier(
        iterations=best_iterations,
        depth=5,
        learning_rate=0.05,
        l2_leaf_reg=3.0,
        loss_function="Logloss",
        eval_metric="Logloss",
        random_seed=seed,
        thread_count=4,
        verbose=False,
    )
    clf.fit(X_tr, y_arr, sample_weight=w_arr, cat_features=cat_cols or [], verbose=False)
    return clf


def _fit_calibrators_oof_with_preds(
    y_cal: list[int],
    raw_probs_cal: list[float],
    *,
    groups: list[str] | None = None,
    sample_weights: list[float] | None = None,
    n_splits: int = 5,
    allow_isotonic: bool = True,
) -> tuple[str, ProbabilityCalibrator, dict[str, dict[str, Any]], list[float]]:
    """Evalúa `identity`, `platt` (y `isotonic` si n>=500) out-of-fold por grupo y devuelve también predicciones OOF."""
    yt = np.asarray(y_cal, dtype=np.int64)
    yp = np.clip(np.asarray(raw_probs_cal, dtype=np.float64), 1e-6, 1.0 - 1e-6)
    sw = np.asarray(sample_weights, dtype=np.float64) if sample_weights is not None else np.ones(len(yt), dtype=np.float64)

    ident = ProbabilityCalibrator("identity", {})
    ident_probs = [float(v) for v in yp]
    ident_metrics = evaluate_binary_predictions(y_cal, ident_probs)

    folds = _make_stratified_group_folds(yt, groups, n_splits=n_splits)
    if not folds or len(y_cal) < 10:
        return "identity", ident, {"identity": ident_metrics}, ident_probs

    def _fit_platt(p_tr: np.ndarray, y_tr: np.ndarray, w_tr: np.ndarray) -> ProbabilityCalibrator:
        logits = np.log(p_tr / (1.0 - p_tr)).reshape(-1, 1)
        lr = LogisticRegression(C=1.0, max_iter=1000, random_state=42)
        lr.fit(logits, y_tr, sample_weight=w_tr)
        return ProbabilityCalibrator("platt", {"coef": float(lr.coef_[0][0]), "intercept": float(lr.intercept_[0])})

    def _fit_iso(p_tr: np.ndarray, y_tr: np.ndarray, w_tr: np.ndarray) -> ProbabilityCalibrator:
        iso = IsotonicRegression(out_of_bounds="clip")
        iso.fit(p_tr, y_tr, sample_weight=w_tr)
        return ProbabilityCalibrator(
            "isotonic",
            {"x_thresholds": [float(x) for x in iso.X_thresholds_], "y_thresholds": [float(y) for y in iso.y_thresholds_]},
        )

    oof_platt = np.zeros(len(yt), dtype=np.float64)
    oof_iso = np.zeros(len(yt), dtype=np.float64)
    use_iso = allow_isotonic and len(y_cal) >= 500
    for tr_idx, va_idx in folds:
        cal_p = _fit_platt(yp[tr_idx], yt[tr_idx], sw[tr_idx])
        oof_platt[va_idx] = cal_p.transform(yp[va_idx])
        if use_iso:
            cal_i = _fit_iso(yp[tr_idx], yt[tr_idx], sw[tr_idx])
            oof_iso[va_idx] = cal_i.transform(yp[va_idx])

    oof_platt_list = [float(v) for v in oof_platt]
    metrics: dict[str, dict[str, Any]] = {
        "identity": ident_metrics,
        "platt": evaluate_binary_predictions(y_cal, oof_platt_list),
    }
    candidates: dict[str, ProbabilityCalibrator] = {
        "identity": ident,
        "platt": _fit_platt(yp, yt, sw),
    }
    oof_by_method: dict[str, list[float]] = {
        "identity": ident_probs,
        "platt": oof_platt_list,
    }
    if use_iso:
        oof_iso_list = [float(v) for v in oof_iso]
        metrics["isotonic"] = evaluate_binary_predictions(y_cal, oof_iso_list)
        candidates["isotonic"] = _fit_iso(yp, yt, sw)
        oof_by_method["isotonic"] = oof_iso_list

    best_name = min(candidates.keys(), key=lambda k: (metrics[k]["logloss"], metrics[k]["brier"]))
    return best_name, candidates[best_name], metrics, oof_by_method[best_name]


def fit_calibrators_oof(
    y_cal: list[int],
    raw_probs_cal: list[float],
    *,
    groups: list[str] | None = None,
    sample_weights: list[float] | None = None,
    n_splits: int = 5,
    allow_isotonic: bool = True,
) -> tuple[str, ProbabilityCalibrator, dict[str, dict[str, Any]]]:
    """Selecciona calibrador por OOF StratifiedGroupKFold LogLoss/Brier para evitar sobreajuste in-sample."""
    best_name, best_cal, metrics, _ = _fit_calibrators_oof_with_preds(
        y_cal,
        raw_probs_cal,
        groups=groups,
        sample_weights=sample_weights,
        n_splits=n_splits,
        allow_isotonic=allow_isotonic,
    )
    return best_name, best_cal, metrics


def search_n3_threshold(
    probs: list[float],
    labels: list[int],
    *,
    min_support: int = 10,
    require_wilson_lower: float | None = None,
) -> dict[str, Any]:
    """Busca el menor umbral t en [0, 1] con precisión >= 97% (sin auto-activar N3)."""
    if not probs or not labels:
        return {
            "threshold": None,
            "n_above": 0,
            "k_match": 0,
            "precision": 0.0,
            "wilson_95": [0.0, 1.0],
            "verdict_97": "EVIDENCIA INSUFICIENTE",
            "verdict_99": "EVIDENCIA INSUFICIENTE",
        }
    grid = sorted({round(float(p), 4) for p in probs} | {0.5, 0.7, 0.8, 0.85, 0.9, 0.93, 0.95, 0.97, 0.99})
    best: dict[str, Any] | None = None
    for t in grid:
        above_y = [y for p, y in zip(probs, labels, strict=False) if p >= t]
        n = len(above_y)
        if n < min(min_support, len(probs)):
            continue
        k = sum(1 for y in above_y if y == 1)
        prec = k / n if n > 0 else 0.0
        lo, hi = wilson(k, n)
        if prec >= 0.97 and (require_wilson_lower is None or lo >= require_wilson_lower):
            best = {
                "threshold": float(t),
                "n_above": n,
                "k_match": k,
                "precision": round(prec, 6),
                "wilson_95": [round(lo, 6), round(hi, 6)],
                "verdict_97": precision_verdict(k, n, point_min=0.97, lower_min=0.97),
                "verdict_99": precision_verdict(k, n, point_min=0.99, lower_min=0.97),
            }
            break
    if best is not None:
        return best

    # Degradación limpia: reportar el mejor punto disponible
    t_max = max(probs)
    above_y = [y for p, y in zip(probs, labels, strict=False) if p >= t_max]
    n = len(above_y)
    k = sum(1 for y in above_y if y == 1)
    lo, hi = wilson(k, n)
    return {
        "threshold": None,
        "n_above": n,
        "k_match": k,
        "precision": round(k / n if n > 0 else 0.0, 6),
        "wilson_95": [round(lo, 6), round(hi, 6)],
        "verdict_97": precision_verdict(k, n, point_min=0.97, lower_min=0.97) if n > 0 else "EVIDENCIA INSUFICIENTE",
        "verdict_99": precision_verdict(k, n, point_min=0.99, lower_min=0.97) if n > 0 else "EVIDENCIA INSUFICIENTE",
    }


def evaluate_threshold_fixed(probs: list[float], labels: list[int], threshold: float | None) -> dict[str, Any]:
    """Evalúa un umbral fijo (encontrado en `calibracion`) sobre otro split sin re-optimizar."""
    if threshold is None or not probs:
        return {
            "threshold": threshold,
            "n_above": 0,
            "k_match": 0,
            "precision": 0.0,
            "wilson_95": [0.0, 1.0],
            "verdict_97": "EVIDENCIA INSUFICIENTE",
            "verdict_99": "EVIDENCIA INSUFICIENTE",
        }
    above_y = [y for p, y in zip(probs, labels, strict=False) if p >= threshold]
    n = len(above_y)
    k = sum(1 for y in above_y if y == 1)
    lo, hi = wilson(k, n)
    return {
        "threshold": float(threshold),
        "n_above": n,
        "k_match": k,
        "precision": round(k / n if n > 0 else 0.0, 6),
        "wilson_95": [round(lo, 6), round(hi, 6)],
        "verdict_97": precision_verdict(k, n, point_min=0.97, lower_min=0.97),
        "verdict_99": precision_verdict(k, n, point_min=0.99, lower_min=0.97),
    }


def _build_category_vocab(rows: list[dict[str, Any]]) -> dict[str, list[str]]:
    vocab: dict[str, list[str]] = {}
    for col in CATEGORICAL_FEATURES:
        vals = sorted({str(r.get(col) or "u").strip() or "u" for r in rows})
        vocab[col] = vals if vals else ["u"]
    return vocab


def _compute_shap_top_features(
    model_name: str,
    model: Any,
    df_cal: pd.DataFrame,  # type: ignore[name-defined]  # noqa: F821
    feature_columns: list[str],
    cat_features: list[str],
) -> list[dict[str, Any]]:
    """Calcula importancia SHAP media absoluta (TreeExplainer con fallback nativo TreeSHAP)."""
    shap_vals: np.ndarray | None = None
    try:
        import shap

        explainer = shap.TreeExplainer(model)
        raw = explainer.shap_values(df_cal)
        if isinstance(raw, list):
            raw = raw[-1]
        arr = np.asarray(raw, dtype=np.float64)
        if arr.ndim == 3:
            arr = arr[:, :, -1]
        shap_vals = arr
    except Exception:
        if model_name.startswith("xgboost"):
            dmat = DMatrix(df_cal, enable_categorical=True)
            contribs = model.get_booster().predict(dmat, pred_contribs=True)
            shap_vals = np.asarray(contribs[:, :-1], dtype=np.float64)
        elif model_name.startswith("catboost"):
            pool = Pool(df_cal, cat_features=cat_features)
            contribs = model.get_feature_importance(pool, type="ShapValues")
            shap_vals = np.asarray(contribs[:, :-1], dtype=np.float64)

    if shap_vals is None or shap_vals.shape[1] != len(feature_columns):
        return [{"feature": f, "mean_abs_shap": 0.0} for f in feature_columns]

    mean_abs = np.mean(np.abs(shap_vals), axis=0)
    items: list[dict[str, Any]] = [
        {"feature": col, "mean_abs_shap": round(float(val), 6)}
        for col, val in zip(feature_columns, mean_abs, strict=False)
    ]
    return sorted(items, key=lambda x: float(x["mean_abs_shap"]), reverse=True)


def _fs_probs_for_rows(fs: FSModel, rows: list[dict[str, Any]]) -> list[float]:
    probs: list[float] = []
    for r in rows:
        sc = fs.score(r, tfidf=float(r.get("tfidf", 0.0)))
        p = 1.0 / (1.0 + math.exp(-0.4 * (sc - 3.0)))
        probs.append(float(p))
    return probs


def _slice_indices(rows: list[dict[str, Any]]) -> dict[str, list[int]]:
    return {
        "z3_z6": [i for i, r in enumerate(rows) if r.get("zona") in ("Z3", "Z4", "Z5", "Z6")],
        "global": list(range(len(rows))),
        "no_a3_conflict": [i for i, r in enumerate(rows) if not bool(r.get("has_a3_conflict", False))],
    }


def _plot_artifacts(
    assets_dir: Path,
    *,
    y_test_z36: list[int],
    pr_series: dict[str, list[float]],
    y_cal: list[int],
    cal_curves: dict[str, list[float]],
    shap_ranking: list[dict[str, Any]],
) -> None:
    from sklearn.metrics import precision_recall_curve

    assets_dir.mkdir(parents=True, exist_ok=True)

    # 1. PR Curves (test Z3-Z6)
    fig, ax = plt.subplots(figsize=(7, 5))
    for label, probs in pr_series.items():
        if len(set(y_test_z36)) >= 2:
            prec, rec, _ = precision_recall_curve(y_test_z36, probs)
            ap = average_precision_score(y_test_z36, probs)
            ax.plot(rec, prec, label=f"{label} (AP={ap:.4f})")
    ax.set_xlabel("Recall")
    ax.set_ylabel("Precision")
    ax.set_title("Entity Resolution v2 — Curvas Precision-Recall (Test Z3-Z6)")
    ax.legend(loc="lower left", fontsize=8)
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(assets_dir / "ml_v2_pr_curves.png", dpi=150)
    plt.close(fig)

    # 2. Calibration Reliability Diagram (calibracion)
    fig, ax = plt.subplots(figsize=(6.5, 5))
    ax.plot([0, 1], [0, 1], "k--", label="Calibración perfecta")
    bins = np.linspace(0.0, 1.0, 11)
    yt = np.asarray(y_cal, dtype=np.float64)
    for label, probs in cal_curves.items():
        yp = np.asarray(probs, dtype=np.float64)
        xs, ys = [], []
        for i in range(10):
            mask = (yp >= bins[i]) & (yp <= bins[i + 1] if i == 9 else yp < bins[i + 1])
            if np.any(mask):
                xs.append(float(np.mean(yp[mask])))
                ys.append(float(np.mean(yt[mask])))
        if xs:
            ax.plot(xs, ys, marker="o", label=label)
    ax.set_xlabel("Probabilidad predicha")
    ax.set_ylabel("Frecuencia observada")
    ax.set_title("Diagrama de Calibración (Split Calibración)")
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(assets_dir / "ml_v2_calibration.png", dpi=150)
    plt.close(fig)

    # 3. SHAP Top Features
    top = shap_ranking[:12][::-1]
    fig, ax = plt.subplots(figsize=(7, 5))
    ax.barh([t["feature"] for t in top], [t["mean_abs_shap"] for t in top], color="#2b6cb0")
    ax.set_xlabel("mean(|SHAP value|)")
    ax.set_title("Top Features por Importancia SHAP (Split Calibración)")
    ax.grid(True, axis="x", alpha=0.3)
    fig.tight_layout()
    fig.savefig(assets_dir / "ml_v2_shap_top_features.png", dpi=150)
    plt.close(fig)


def render_benchmark_markdown(report: dict[str, Any]) -> str:
    """Renderiza `benchmark-ml-v2.md` directamente desde el dict JSON (fuente única de verdad)."""
    best = report["best_model"]
    z36 = report["test_metrics"]["z3_z6"]
    glob = report["test_metrics"]["global"]
    lines = [
        "# Benchmark Entity Resolution v2 (ML CPU vs Fellegi-Sunter v1)",
        "",
        f"- **Fecha:** {report['generated_at']}",
        f"- **Seed:** `{report['seed']}`",
        f"- **Splits (sin leakage):** `entrenamiento={report['split_counts']['entrenamiento']}`, "
        f"`calibracion={report['split_counts']['calibracion']}`, `test={report['split_counts']['test']}`",
        f"- **Mejor modelo (por ROC-AUC en Z3-Z6 test):** `{best}` (`AUC={z36[best]['roc_auc']:.4f}`)",
        f"- **Referencia FS v1 (`metricas-v1-test-2026-11-25.json`):** `AUC Z3-Z6={report['fs_v1_ref_auc_z3_z6']:.4f}`",
        "",
        "## Resultados en Test — Vista Z3-Z6 (Comparación 1:1 vs FS v1)",
        "",
        "| Modelo | ROC-AUC | PR-AUC | Brier | ECE |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, m in z36.items():
        lines.append(f"| `{name}` | {m['roc_auc']:.4f} | {m['pr_auc']:.4f} | {m['brier']:.4f} | {m['ece']:.4f} |")

    lines.extend([
        "",
        "## Resultados en Test — Vista Global (Z1-Z6)",
        "",
        "| Modelo | ROC-AUC | PR-AUC | Brier | ECE |",
        "|---|---:|---:|---:|---:|",
    ])
    for name, m in glob.items():
        lines.append(f"| `{name}` | {m['roc_auc']:.4f} | {m['pr_auc']:.4f} | {m['brier']:.4f} | {m['ece']:.4f} |")

    abl = report["ablation"]
    lines.extend([
        "",
        "## Ablation Formal (Sin vs Con `cosine_sim_siamese` OOF)",
        "",
        f"- **XGBoost Δ ROC-AUC (Z3-Z6):** {abl['xgboost_delta_auc_z3_z6']:+.4f} | **Global:** {abl['xgboost_delta_auc_global']:+.4f}",
        f"- **CatBoost Δ ROC-AUC (Z3-Z6):** {abl['catboost_delta_auc_z3_z6']:+.4f} | **Global:** {abl['catboost_delta_auc_global']:+.4f}",
        "",
        "## Calibración de Probabilidades (Split `calibracion`)",
        "",
        "| Modelo | Método | Brier Raw | Brier Cal | ECE Raw | ECE Cal |",
        "|---|---|---:|---:|---:|---:|",
    ])
    for name, cs in report["calibration_summary"].items():
        lines.append(
            f"| `{name}` | `{cs['selected_method']}` | {cs['raw']['brier']:.4f} | {cs['calibrated']['brier']:.4f} | "
            f"{cs['raw']['ece']:.4f} | {cs['calibrated']['ece']:.4f} |"
        )

    n3_cal = report["n3_analysis"]["calibracion_no_a3_conflict"]
    n3_test = report["n3_analysis"]["test_no_a3_conflict"]
    lines.extend([
        "",
        "## Umbral N3 (Sin conflicto crítico A3 — `n3_auto_enabled = false`)",
        "",
        f"- **Calibración:** umbral=`{n3_cal['threshold']}`, n={n3_cal['n_above']}, k={n3_cal['k_match']}, "
        f"precisión=`{n3_cal['precision']:.4f}`, Wilson 95%=`{n3_cal['wilson_95']}`, veredicto 97%=`{n3_cal['verdict_97']}`",
        f"- **Test:** umbral=`{n3_test['threshold']}`, n={n3_test['n_above']}, k={n3_test['k_match']}, "
        f"precisión=`{n3_test['precision']:.4f}`, Wilson 95%=`{n3_test['wilson_95']}`, veredicto 97%=`{n3_test['verdict_97']}`",
        "",
        "## Top-10 Features por Importancia SHAP (Split `calibracion`)",
        "",
        "| Feature | mean(|SHAP|) |",
        "|---|---:|",
    ])
    for srow in report["shap_top_features"][:10]:
        lines.append(f"| `{srow['feature']}` | {srow['mean_abs_shap']:.6f} |")

    lines.extend([
        "",
        "## Gráficos",
        "",
        "- [Curvas Precision-Recall (Test Z3-Z6)](assets/ml_v2_pr_curves.png)",
        "- [Diagrama de Calibración (Calibración)](assets/ml_v2_calibration.png)",
        "- [Top Features SHAP (Calibración)](assets/ml_v2_shap_top_features.png)",
        "",
        "## Latencia CPU (`ms/par`)",
        "",
    ])
    for k, v in report["latency_ms_per_pair"].items():
        lines.append(f"- `{k}`: `{v:.4f} ms/par`")

    lines.extend([
        "",
        "## Error Analysis Top-15 (Exclusivo en `calibracion`)",
        "",
        "| item_id | zona | y | p_cal | abs_err |",
        "|---|---|---:|---:|---:|",
    ])
    for row in report["error_analysis_calibracion"]:
        lines.append(f"| `{row['item_id']}` | {row['zona']} | {row['y']} | {row['p_cal']:.4f} | {row['abs_err']:.4f} |")

    return "\n".join(lines) + "\n"


def render_model_card(report: dict[str, Any]) -> str:
    """Renderiza `model-card-matching-v2.md` directamente desde el dict JSON."""
    best = report["best_model"]
    m_z36 = report["test_metrics"]["z3_z6"][best]
    m_glob = report["test_metrics"]["global"][best]
    n3_test = report["n3_analysis"]["test_no_a3_conflict"]
    return "\n".join([
        "# Model Card — Entity Resolution v2 (`matching-v2`)",
        "",
        "## 1. Resumen del Modelo",
        f"- **Modelo principal seleccionado:** `{best}`",
        f"- **Fecha de generación:** {report['generated_at']}",
        f"- **Entorno:** 100% CPU local (`seed={report['seed']}`)",
        "- **Auto-aprobación N3 en producción:** **APAGADA (`n3_auto_enabled = false`)**. Los scorers ML solo priorizan la cola humana `H` respetando el veto crítico A3.",
        "",
        "## 2. Métricas en Test (Evaluación única)",
        f"- **ROC-AUC (Z3-Z6):** `{m_z36['roc_auc']:.4f}` (vs FS v1 ref `{report['fs_v1_ref_auc_z3_z6']:.4f}`)",
        f"- **PR-AUC (Z3-Z6):** `{m_z36['pr_auc']:.4f}`",
        f"- **ROC-AUC (Global Z1-Z6):** `{m_glob['roc_auc']:.4f}`",
        f"- **Brier Score (Z3-Z6):** `{m_z36['brier']:.4f}` | **ECE:** `{m_z36['ece']:.4f}`",
        "",
        "## 3. Análisis de Umbral N3 (Sin conflicto A3)",
        f"- **Umbral fijado en calibración:** `{n3_test['threshold']}`",
        f"- **Precisión en test (sin A3):** `{n3_test['precision']:.4f}` (Wilson 95%: `{n3_test['wilson_95']}`, veredicto 97%: `{n3_test['verdict_97']}`)",
        "",
        "## 4. Limitaciones y Riesgos",
        "- Entrenado sobre 388 pares de fixtures; requiere monitoreo continuo si cambian categorías o retailers.",
        "- No reemplaza los candados deterministas A3 ni la revisión humana.",
        "",
    ])


def run_benchmark_pipeline(
    splits: dict[str, list[dict[str, Any]]],
    *,
    models_dir: Path,
    docs_dir: Path,
    seed: int = 42,
    siamese_config: SiameseConfig | None = None,
    fs_model: FSModel | None = None,
    ref_v1_metrics_path: Path | None = None,
    f3_pairs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Ejecuta el pipeline completo sin leakage y exporta modelos + reportes + PNGs."""
    assert_no_split_leakage(splits, feature_columns=list(ALL_FEATURES))
    rules = load_rules()
    fs = fs_model if fs_model is not None else load_fs_model(DEFAULT_FS_WEIGHTS_PATH)

    train_rows = [dict(r) for r in splits["entrenamiento"]]
    cal_rows = [dict(r) for r in splits["calibracion"]]
    test_rows = [dict(r) for r in splits["test"]]

    # 1. Siamese OOF sobre entrenamiento + encoder final sobre 100% entrenamiento (+ F3 opcional)
    cfg = siamese_config or SiameseConfig(seed=seed)
    oof_cos, oof_meta = fit_predict_oof_cosine(train_rows, n_splits=5, seed=seed, config=cfg)
    for r, cs in zip(train_rows, oof_cos, strict=False):
        r["cosine_sim_siamese"] = float(cs)

    final_ta = [str(r["text_a"]) for r in train_rows] + ([str(p["text_a"]) for p in f3_pairs] if f3_pairs else [])
    final_tb = [str(r["text_b"]) for r in train_rows] + ([str(p["text_b"]) for p in f3_pairs] if f3_pairs else [])
    final_y = [int(r["y"]) for r in train_rows] + ([int(p["y"]) for p in f3_pairs] if f3_pairs else [])
    final_siamese = fit_siamese_encoder(final_ta, final_tb, final_y, config=cfg)

    cal_cos = score_pairs_cosine(final_siamese, [str(r["text_a"]) for r in cal_rows], [str(r["text_b"]) for r in cal_rows])
    test_cos = score_pairs_cosine(final_siamese, [str(r["text_a"]) for r in test_rows], [str(r["text_b"]) for r in test_rows])
    for r, cs in zip(cal_rows, cal_cos, strict=False):
        r["cosine_sim_siamese"] = float(cs)
    for r, cs in zip(test_rows, test_cos, strict=False):
        r["cosine_sim_siamese"] = float(cs)

    vocab = _build_category_vocab(train_rows)
    w_train = np.asarray(normalized_train_weights(train_rows), dtype=np.float64)
    y_train = np.asarray([int(r["y"]) for r in train_rows], dtype=np.int64)
    y_cal = [int(r["y"]) for r in cal_rows]
    y_test = [int(r["y"]) for r in test_rows]

    # 2. Entrenar los 4 modelos GBDT (base vs siamese)
    configs: dict[str, tuple[str, list[str], bool]] = {
        "xgboost_base": ("xgboost", BASE_FEATURES, False),
        "xgboost_siamese": ("xgboost", SIAMESE_FEATURES, True),
        "catboost_base": ("catboost", BASE_FEATURES, False),
        "catboost_siamese": ("catboost", SIAMESE_FEATURES, True),
    }

    trained_models: dict[str, Any] = {}
    calibrators: dict[str, tuple[str, ProbabilityCalibrator, dict[str, Any]]] = {}
    cal_probs_by_model: dict[str, list[float]] = {}
    raw_cal_probs_by_model: dict[str, list[float]] = {}
    test_probs_by_model: dict[str, list[float]] = {}
    calibration_summary: dict[str, dict[str, Any]] = {}

    for name, (family, feat_cols, _) in configs.items():
        is_cb = family == "catboost"
        X_tr = build_feature_dataframe(train_rows, feat_cols, CATEGORICAL_FEATURES, vocab, for_catboost=is_cb)
        X_cal = build_feature_dataframe(cal_rows, feat_cols, CATEGORICAL_FEATURES, vocab, for_catboost=is_cb)
        X_te = build_feature_dataframe(test_rows, feat_cols, CATEGORICAL_FEATURES, vocab, for_catboost=is_cb)

        groups_train = [str(r.get("entity_group") or r.get("sku_id") or i) for i, r in enumerate(train_rows)]
        groups_cal = [str(r.get("entity_group") or r.get("sku_id") or i) for i, r in enumerate(cal_rows)]

        if family == "xgboost":
            clf = _fit_gbdt_with_inner_cv(
                "xgboost",
                X_tr,
                y_train,
                w_train,
                groups_train,
                seed=seed,
            )
        else:
            cat_cols = [c for c in feat_cols if c in set(CATEGORICAL_FEATURES)]
            clf = _fit_gbdt_with_inner_cv(
                "catboost",
                X_tr,
                y_train,
                w_train,
                groups_train,
                cat_cols=cat_cols,
                seed=seed,
            )

        trained_models[name] = clf
        raw_cal = [float(p) for p in clf.predict_proba(X_cal)[:, 1]]
        raw_te = [float(p) for p in clf.predict_proba(X_te)[:, 1]]
        raw_cal_probs_by_model[name] = raw_cal
        raw_cal_metrics = evaluate_binary_predictions(y_cal, raw_cal)
        cal_method, cal_obj, cal_cmp, oof_cal_probs = _fit_calibrators_oof_with_preds(
            y_cal,
            raw_cal,
            groups=groups_cal,
        )
        calibrators[name] = (cal_method, cal_obj, cal_cmp)
        cal_probs_by_model[name] = oof_cal_probs
        test_probs_by_model[name] = [float(p) for p in cal_obj.transform(raw_te)]
        calibration_summary[name] = {
            "selected_method": cal_method,
            "raw": raw_cal_metrics,
            "calibrated": evaluate_binary_predictions(y_cal, oof_cal_probs),
            "candidates": cal_cmp,
        }

    # Agregar baselines FS v1 y Siamese-only
    cal_probs_by_model["fs_v1_prod"] = _fs_probs_for_rows(fs, cal_rows)
    test_probs_by_model["fs_v1_prod"] = _fs_probs_for_rows(fs, test_rows)
    cal_probs_by_model["siamese_only"] = [float((c + 1.0) / 2.0) for c in cal_cos]
    test_probs_by_model["siamese_only"] = [float((c + 1.0) / 2.0) for c in test_cos]

    # 3. Selección de mejor modelo ESTRICTAMENTE sobre calibracion (nunca sobre test)
    cal_slices = _slice_indices(cal_rows)
    cal_metrics: dict[str, dict[str, Any]] = {}
    for s_name, idxs in cal_slices.items():
        y_s = [y_cal[i] for i in idxs]
        cal_metrics[s_name] = {
            m_name: evaluate_binary_predictions(y_s, [probs[i] for i in idxs])
            for m_name, probs in cal_probs_by_model.items()
        }

    sel_slice = "z3_z6" if cal_slices["z3_z6"] else "global"
    gbdt_names = list(configs.keys())

    def _cal_rank_key(n: str) -> tuple[float, float]:
        m = cal_metrics[sel_slice][n]
        return (float(m["roc_auc"]), -float(m["brier"]))

    best_model = max(gbdt_names, key=_cal_rank_key)
    best_xgb = max(["xgboost_base", "xgboost_siamese"], key=_cal_rank_key)
    best_cb = max(["catboost_base", "catboost_siamese"], key=_cal_rank_key)

    # 4. Evaluación única en test por las 3 vistas (cero tuning / cero selección sobre test)
    test_slices = _slice_indices(test_rows)
    test_metrics: dict[str, dict[str, Any]] = {}
    for s_name, idxs in test_slices.items():
        y_s = [y_test[i] for i in idxs]
        test_metrics[s_name] = {
            m_name: evaluate_binary_predictions(y_s, [probs[i] for i in idxs])
            for m_name, probs in test_probs_by_model.items()
        }

    # 4. Umbral N3 y Error Analysis Top-15 exclusivamente en calibracion
    cal_no_a3_idx = [i for i, r in enumerate(cal_rows) if not bool(r.get("has_a3_conflict", False))]
    n3_cal = search_n3_threshold(
        [cal_probs_by_model[best_model][i] for i in cal_no_a3_idx],
        [y_cal[i] for i in cal_no_a3_idx],
    )
    test_no_a3_idx = test_slices["no_a3_conflict"]
    n3_test = evaluate_threshold_fixed(
        [test_probs_by_model[best_model][i] for i in test_no_a3_idx],
        [y_test[i] for i in test_no_a3_idx],
        n3_cal["threshold"],
    )

    err_rows = []
    for r, p_c in zip(cal_rows, cal_probs_by_model[best_model], strict=False):
        err_rows.append(
            {
                "item_id": r["item_id"],
                "division": "calibracion",
                "zona": r.get("zona", ""),
                "y": int(r["y"]),
                "p_cal": round(float(p_c), 6),
                "abs_err": round(abs(float(r["y"]) - float(p_c)), 6),
                "a_name": str((r.get("a") or {}).get("raw_name") or r.get("text_a") or ""),
                "b_name": str((r.get("b") or {}).get("raw_name") or r.get("text_b") or ""),
                "has_a3_conflict": bool(r.get("has_a3_conflict", False)),
                "guards": {
                    k: r.get(k, "u")
                    for k in ("g_marca", "g_contenido", "g_pack", "g_envase", "g_residuo")
                },
            }
        )
    err_rows.sort(key=lambda x: x["abs_err"], reverse=True)
    error_analysis_cal = err_rows[:15]

    # 5. SHAP sobre calibracion para el mejor GBDT
    best_family, best_feats, _ = configs[best_model]
    df_cal_best = build_feature_dataframe(
        cal_rows, best_feats, CATEGORICAL_FEATURES, vocab, for_catboost=(best_family == "catboost")
    )
    shap_ranking = _compute_shap_top_features(
        best_model,
        trained_models[best_model],
        df_cal_best,
        best_feats,
        [c for c in best_feats if c in set(CATEGORICAL_FEATURES)],
    )

    # 6. Guardar mejores bundles (xgboost_v2 y catboost_v2) + medir latencia CPU
    for alias, m_key in (("xgboost", best_xgb), ("catboost", best_cb)):
        fam, f_cols, uses_siam = configs[m_key]
        _, cal_obj, _ = calibrators[m_key]
        match_cal_probs = sorted(cal_probs_by_model[m_key][i] for i in cal_no_a3_idx if y_cal[i] == 1)
        u_bajo = float(np.percentile(match_cal_probs, 5)) if match_cal_probs else 0.15
        u_bajo = float(np.clip(u_bajo, 0.05, 0.50))
        save_ml_bundle(
            models_dir / f"{alias}_v2",
            scorer_name=fam,
            model=trained_models[m_key],
            rules_version=rules.version,
            feature_columns=f_cols,
            category_vocab=vocab,
            uses_siamese=uses_siam,
            calibrator=cal_obj,
            umbral_abstencion_bajo=u_bajo,
            umbral_n3_informativo=n3_cal["threshold"],
            siamese_encoder=final_siamese if uses_siam else None,
            siamese_meta=oof_meta if uses_siam else None,
        )

    t0 = time.perf_counter()
    _ = _fs_probs_for_rows(fs, test_rows)
    lat_fs = ((time.perf_counter() - t0) * 1000.0) / max(1, len(test_rows))

    xgb_bundle = load_ml_scorer(models_dir / "xgboost_v2")
    t0 = time.perf_counter()
    _ = xgb_bundle.score_features(test_rows)
    lat_xgb = ((time.perf_counter() - t0) * 1000.0) / max(1, len(test_rows))

    cb_bundle = load_ml_scorer(models_dir / "catboost_v2")
    t0 = time.perf_counter()
    _ = cb_bundle.score_features(test_rows)
    lat_cb = ((time.perf_counter() - t0) * 1000.0) / max(1, len(test_rows))

    fs_ref_auc = 0.9833
    if ref_v1_metrics_path is not None and ref_v1_metrics_path.exists():
        ref_data = json.loads(ref_v1_metrics_path.read_text(encoding="utf-8"))
        fs_ref_auc = float(ref_data.get("ordenadores_auc", {}).get("fs", fs_ref_auc))

    report: dict[str, Any] = {
        "generated_at": datetime.now(LIMA_TZ).isoformat(),
        "seed": seed,
        "split_counts": {
            "entrenamiento": len(train_rows),
            "calibracion": len(cal_rows),
            "test": len(test_rows),
        },
        "best_model": best_model,
        "best_xgboost": best_xgb,
        "best_catboost": best_cb,
        "fs_v1_ref_auc_z3_z6": round(fs_ref_auc, 6),
        "calibracion_metrics": cal_metrics,
        "calibration_summary": calibration_summary,
        "test_metrics": test_metrics,
        "ablation": {
            "xgboost_delta_auc_z3_z6": round(
                test_metrics["z3_z6"]["xgboost_siamese"]["roc_auc"] - test_metrics["z3_z6"]["xgboost_base"]["roc_auc"],
                6,
            ),
            "catboost_delta_auc_z3_z6": round(
                test_metrics["z3_z6"]["catboost_siamese"]["roc_auc"] - test_metrics["z3_z6"]["catboost_base"]["roc_auc"],
                6,
            ),
            "xgboost_delta_auc_global": round(
                test_metrics["global"]["xgboost_siamese"]["roc_auc"] - test_metrics["global"]["xgboost_base"]["roc_auc"],
                6,
            ),
            "catboost_delta_auc_global": round(
                test_metrics["global"]["catboost_siamese"]["roc_auc"] - test_metrics["global"]["catboost_base"]["roc_auc"],
                6,
            ),
        },
        "n3_analysis": {"calibracion_no_a3_conflict": n3_cal, "test_no_a3_conflict": n3_test},
        "shap_top_features": shap_ranking,
        "error_analysis_calibracion": error_analysis_cal,
        "latency_ms_per_pair": {
            "fs_v1_prod": round(lat_fs, 4),
            "xgboost_v2": round(lat_xgb, 4),
            "catboost_v2": round(lat_cb, 4),
        },
    }

    docs_dir.mkdir(parents=True, exist_ok=True)
    _plot_artifacts(
        docs_dir / "assets",
        y_test_z36=[y_test[i] for i in test_slices["z3_z6"]],
        pr_series={
            "FS v1": [test_probs_by_model["fs_v1_prod"][i] for i in test_slices["z3_z6"]],
            "Siamese only": [test_probs_by_model["siamese_only"][i] for i in test_slices["z3_z6"]],
            "XGBoost v2": [test_probs_by_model[best_xgb][i] for i in test_slices["z3_z6"]],
            "CatBoost v2": [test_probs_by_model[best_cb][i] for i in test_slices["z3_z6"]],
        },
        y_cal=y_cal,
        cal_curves={
            f"{best_model} (raw)": raw_cal_probs_by_model[best_model],
            f"{best_model} (cal)": cal_probs_by_model[best_model],
        },
        shap_ranking=shap_ranking,
    )
    (docs_dir / "benchmark-ml-v2.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (docs_dir / "benchmark-ml-v2.md").write_text(render_benchmark_markdown(report), encoding="utf-8")
    (docs_dir / "model-card-matching-v2.md").write_text(render_model_card(report), encoding="utf-8")
    return report


def _run_eval_only(splits: dict[str, list[dict[str, Any]]], models_dir: Path) -> dict[str, Any]:
    test_rows = splits["test"]
    y_test = [int(r["y"]) for r in test_rows]
    z36_idx = [i for i, r in enumerate(test_rows) if r.get("zona") in ("Z3", "Z4", "Z5", "Z6")]
    out: dict[str, Any] = {}
    for name in ("xgboost_v2", "catboost_v2"):
        bundle = load_ml_scorer(models_dir / name)
        probs = bundle.score_features(test_rows)
        out[name] = {
            "model_version": bundle.model_version,
            "z3_z6": evaluate_binary_predictions([y_test[i] for i in z36_idx], [probs[i] for i in z36_idx]),
            "global": evaluate_binary_predictions(y_test, probs),
        }
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Entrena y evalúa Entity Resolution v2 (XGBoost, CatBoost, Siamese).")
    parser.add_argument("--fixtures", default="tests/fixtures/matching", help="Directorio de fixtures JSONL")
    parser.add_argument("--models-dir", default="models", help="Directorio de salida para bundles")
    parser.add_argument("--docs-dir", default="docs/referencia", help="Directorio de salida para reportes y PNGs")
    parser.add_argument("--seed", type=int, default=42, help="Semilla fija")
    parser.add_argument("--use-f3-distant", action="store_true", help="Agregar pares F3 filtrados al encoder final")
    parser.add_argument("--data-dir", default="data", help="Directorio data/ para F3 distant")
    parser.add_argument("--eval-only", action="store_true", help="Solo re-evaluar modelos guardados en test")
    args = parser.parse_args(argv)

    splits = load_split_datasets(Path(args.fixtures))
    if args.eval_only:
        res = _run_eval_only(splits, Path(args.models_dir))
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    f3_pairs = None
    if args.use_f3_distant:
        forbidden = {
            (str(r[side]["retailer"]).strip().lower(), str(r[side]["sku_id"]).strip())
            for div in ("calibracion", "test")
            for r in splits[div]
            for side in ("a", "b")
        }
        f3_pairs = extract_f3_distant_pairs(Path(args.data_dir), forbidden_skus=forbidden, seed=args.seed)

    ref_path = Path(args.docs_dir) / "metricas-v1-test-2026-11-25.json"
    report = run_benchmark_pipeline(
        splits,
        models_dir=Path(args.models_dir),
        docs_dir=Path(args.docs_dir),
        seed=args.seed,
        ref_v1_metrics_path=ref_path if ref_path.exists() else None,
        f3_pairs=f3_pairs,
    )
    best = report["best_model"]
    auc_z36 = report["test_metrics"]["z3_z6"][best]["roc_auc"]
    print(f"Benchmark ML v2 completo: best={best}, AUC_Z3_Z6={auc_z36:.4f} (vs FS ref={report['fs_v1_ref_auc_z3_z6']:.4f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
