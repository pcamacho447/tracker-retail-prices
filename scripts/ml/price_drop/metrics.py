"""Pure-Python + Polars evaluation metrics (PR-AUC, Top-K, Brier, ECE, Pinball, disaggregation)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import polars as pl

from scripts.ml.price_drop.config import PriceDropConfig
from scripts.ml.price_drop.simulator import simulate_policy


def average_precision(y_true: Sequence[int], y_prob: Sequence[float]) -> float:
    """Compute step-wise Average Precision (PR-AUC) without numpy."""
    n = len(y_true)
    if n == 0:
        return 0.0
    n_pos = sum(1 for y in y_true if int(y) == 1)
    if n_pos == 0:
        return 0.0
    order = sorted(range(n), key=lambda i: float(y_prob[i]), reverse=True)
    tp = 0
    ap = 0.0
    for rank, idx in enumerate(order, start=1):
        if int(y_true[idx]) == 1:
            tp += 1
            ap += tp / rank
    return ap / n_pos


def precision_at_top_k(
    y_true: Sequence[int],
    y_prob: Sequence[float],
    fracs: Sequence[float] = (0.01, 0.05, 0.10),
) -> dict[str, float]:
    """Compute Precision@Top-K% for each fraction in `fracs`."""
    n = len(y_true)
    if n == 0:
        return {f"p_at_top_{int(round(f * 100))}pct": 0.0 for f in fracs}
    order = sorted(range(n), key=lambda i: float(y_prob[i]), reverse=True)
    out: dict[str, float] = {}
    for f in fracs:
        k = max(1, int(round(n * f)))
        hits = sum(1 for idx in order[:k] if int(y_true[idx]) == 1)
        out[f"p_at_top_{int(round(f * 100))}pct"] = round(hits / k, 6)
    return out


def brier_score(y_true: Sequence[int], y_prob: Sequence[float]) -> float:
    """Compute Brier score (mean squared error of probabilities)."""
    n = len(y_true)
    if n == 0:
        return 0.0
    return sum((float(y_prob[i]) - float(y_true[i])) ** 2 for i in range(n)) / n


def expected_calibration_error(
    y_true: Sequence[int],
    y_prob: Sequence[float],
    n_bins: int = 10,
) -> float:
    """Compute Expected Calibration Error (ECE) over `n_bins` uniform bins."""
    n = len(y_true)
    if n == 0:
        return 0.0
    bins_p: list[list[float]] = [[] for _ in range(n_bins)]
    bins_y: list[list[int]] = [[] for _ in range(n_bins)]
    for i in range(n):
        p = min(max(float(y_prob[i]), 0.0), 1.0)
        b = min(int(p * n_bins), n_bins - 1)
        bins_p[b].append(p)
        bins_y[b].append(int(y_true[i]))
    ece = 0.0
    for b in range(n_bins):
        cnt = len(bins_p[b])
        if cnt == 0:
            continue
        avg_p = sum(bins_p[b]) / cnt
        avg_y = sum(bins_y[b]) / cnt
        ece += (cnt / n) * abs(avg_p - avg_y)
    return ece


def pinball_loss(y_true: Sequence[float], y_pred: Sequence[float], quantile: float) -> float:
    """Compute mean Pinball (quantile) loss for a given quantile in (0, 1)."""
    n = len(y_true)
    if n == 0:
        return 0.0
    total = 0.0
    for i in range(n):
        err = float(y_true[i]) - float(y_pred[i])
        total += max(quantile * err, (quantile - 1.0) * err)
    return total / n


def quantile_metrics(
    y_true: Sequence[float],
    p10: Sequence[float],
    p50: Sequence[float],
    p90: Sequence[float],
) -> dict[str, float]:
    """Compute Pinball losses for p10/p50/p90 and empirical 80% interval coverage."""
    n = len(y_true)
    covered = sum(1 for i in range(n) if float(p10[i]) <= float(y_true[i]) <= float(p90[i]))
    return {
        "pinball_p10": round(pinball_loss(y_true, p10, 0.10), 6),
        "pinball_p50": round(pinball_loss(y_true, p50, 0.50), 6),
        "pinball_p90": round(pinball_loss(y_true, p90, 0.90), 6),
        "interval_80_coverage": round((covered / n) if n > 0 else 0.0, 6),
    }


def _eval_slice(
    df_slice: pl.DataFrame,
    probs_slice: list[float],
    label: str,
    threshold: float,
    cfg: PriceDropConfig,
) -> dict[str, Any]:
    y_true = [int(v) for v in df_slice["y_drop"].to_list()]
    sim = simulate_policy(
        df_slice,
        probs_slice,
        threshold=threshold,
        stockout_penalty=cfg.stockout_penalty,
        c_wait=cfg.c_wait,
    )
    return {
        "segment": label,
        "n_rows": df_slice.height,
        "positive_rate": round(sum(y_true) / df_slice.height, 6) if df_slice.height > 0 else 0.0,
        "pr_auc": round(average_precision(y_true, probs_slice), 6),
        "wait_rate": sim.wait_rate,
        "net_savings_pct": sim.net_savings_pct,
        "net_savings_soles": sim.net_savings_soles,
    }


def evaluate_disaggregated(
    df: pl.DataFrame,
    probs: Sequence[float],
    threshold: float,
    cfg: PriceDropConfig,
    *,
    top_depts: int = 10,
) -> dict[str, list[dict[str, Any]]]:
    """Evaluate model + economic simulator disaggregated by retailer, departamento, and cross-match."""
    if df.height == 0:
        return {"by_retailer": [], "by_departamento": [], "by_cross_match": []}

    work = df.with_columns(pl.Series("_prob", [float(p) for p in probs]))

    by_retailer: list[dict[str, Any]] = []
    for ret in sorted(work["retailer"].unique().to_list()):
        sub = work.filter(pl.col("retailer") == ret)
        by_retailer.append(_eval_slice(sub, sub["_prob"].to_list(), str(ret), threshold, cfg))

    dept_counts = (
        work.group_by("departamento_norm")
        .len()
        .sort("len", descending=True)
        .head(top_depts)["departamento_norm"]
        .to_list()
    )
    by_departamento: list[dict[str, Any]] = []
    for dept in dept_counts:
        sub = work.filter(pl.col("departamento_norm") == dept)
        by_departamento.append(_eval_slice(sub, sub["_prob"].to_list(), str(dept), threshold, cfg))

    cross_defs = [
        ("mismo_producto", (pl.col("has_mismo_producto") > 0.5)),
        ("equivalentes_only", (pl.col("has_mismo_producto") <= 0.5) & (pl.col("has_equivalentes") > 0.5)),
        ("no_cross_match", (pl.col("has_mismo_producto") <= 0.5) & (pl.col("has_equivalentes") <= 0.5)),
    ]
    by_cross_match: list[dict[str, Any]] = []
    for label, expr in cross_defs:
        sub = work.filter(expr)
        if sub.height > 0:
            by_cross_match.append(_eval_slice(sub, sub["_prob"].to_list(), label, threshold, cfg))

    return {
        "by_retailer": by_retailer,
        "by_departamento": by_departamento,
        "by_cross_match": by_cross_match,
    }
