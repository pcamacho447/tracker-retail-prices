"""Export holdout threshold frontier, lift curves, calibration bins, and case studies for the Jupyter report."""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from scripts.ml.price_drop.baseline import HeuristicBaseline
from scripts.ml.price_drop.config import PriceDropConfig, resolve_duckdb_path
from scripts.ml.price_drop.dataset import build_causal_history_panel, build_dataset, inspect_history_dates
from scripts.ml.price_drop.simulator import simulate_policy
from scripts.ml.price_drop.splits import plan_temporal_splits


def _compute_lift_curve(y_true: list[int], probs: list[float]) -> list[dict[str, Any]]:
    n = len(y_true)
    if n == 0:
        return []
    n_pos = sum(y_true)
    base_rate = (n_pos / n) if n > 0 else 0.0
    order = sorted(range(n), key=lambda i: float(probs[i]), reverse=True)
    out: list[dict[str, Any]] = []
    for top_pct in (1, 2, 5, 10, 20, 30, 50, 100):
        k = max(1, int(round(n * (top_pct / 100.0))))
        hits = sum(y_true[idx] for idx in order[:k])
        prec = hits / k
        rec = (hits / n_pos) if n_pos > 0 else 0.0
        lift = (prec / base_rate) if base_rate > 1e-12 else 0.0
        out.append(
            {
                "top_pct": top_pct,
                "k_rows": k,
                "precision": round(prec, 6),
                "recall": round(rec, 6),
                "lift": round(lift, 4),
            }
        )
    return out


def _compute_calibration_bins(y_true: list[int], probs: list[float], n_bins: int = 10) -> list[dict[str, Any]]:
    bins_p: list[list[float]] = [[] for _ in range(n_bins)]
    bins_y: list[list[int]] = [[] for _ in range(n_bins)]
    for y, p_raw in zip(y_true, probs, strict=True):
        p = min(max(float(p_raw), 0.0), 1.0)
        b = min(int(p * n_bins), n_bins - 1)
        bins_p[b].append(p)
        bins_y[b].append(int(y))
    out: list[dict[str, Any]] = []
    for b in range(n_bins):
        cnt = len(bins_p[b])
        if cnt == 0:
            continue
        out.append(
            {
                "bin_center": round((b + 0.5) / n_bins, 2),
                "mean_pred": round(sum(bins_p[b]) / cnt, 6),
                "obs_rate": round(sum(bins_y[b]) / cnt, 6),
                "count": cnt,
            }
        )
    return out


def _compute_threshold_frontier(
    df_test: pl.DataFrame,
    probs: list[float],
    cfg: PriceDropConfig,
) -> list[dict[str, Any]]:
    y_true = [int(v) for v in df_test["y_drop"].to_list()]
    out: list[dict[str, Any]] = []
    for k in range(1, 20):
        th = round(0.05 * k, 2)
        sim = simulate_policy(
            df_test,
            probs,
            threshold=th,
            stockout_penalty=cfg.stockout_penalty,
            c_wait=cfg.c_wait,
        )
        wait_hits = sum(1 for i, p in enumerate(probs) if float(p) >= th and y_true[i] == 1)
        prec_wait = (wait_hits / sim.n_wait) if sim.n_wait > 0 else 0.0
        out.append(
            {
                "threshold": th,
                "wait_rate": sim.wait_rate,
                "n_wait": sim.n_wait,
                "precision_on_wait": round(prec_wait, 6),
                "net_savings_pct": sim.net_savings_pct,
                "net_savings_soles": sim.net_savings_soles,
                "capture_ratio": sim.capture_ratio,
                "n_trigger_hits": sim.n_trigger_hits,
                "n_price_increases_on_wait": sim.n_price_increases_on_wait,
                "n_stockouts_on_wait": sim.n_stockouts_on_wait,
            }
        )
    return out


def export_diagnostics(args: argparse.Namespace) -> int:
    cfg = PriceDropConfig(seed=args.seed)
    db_path = resolve_duckdb_path(args.duckdb_path)
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        plan = plan_temporal_splits(inspect_history_dates(con), cfg)
        campaigns_path = Path(args.campaigns_path)
        df_all, _ = build_dataset(con, cfg, campaigns_path)
        raw_panel = build_causal_history_panel(con, cfg, campaigns_path)
        tables = {str(r[0]) for r in con.execute("SHOW TABLES").fetchall()}
        prod_names: dict[tuple[str, str], str] = {}
        if "productos" in tables:
            for r, s, nm in con.execute(
                "SELECT retailer, sku_id, ANY_VALUE(raw_name) AS product_name FROM productos GROUP BY 1, 2"
            ).fetchall():
                prod_names[(str(r), str(s))] = str(nm or "")
    finally:
        con.close()

    df_test = df_all.filter(pl.col("dt").is_in(list(plan.test_dates)))
    models_dir = Path(args.models_dir)
    docs_dir = Path(args.docs_dir)
    bundle = json.loads((models_dir / "bundle.json").read_text(encoding="utf-8"))

    from scripts.ml.price_drop.conv1d import load_conv1d, predict_conv1d
    from scripts.ml.price_drop.models import load_gbdt_artifacts, load_quantile_head, predict_gbdt, predict_quantiles

    base_model = HeuristicBaseline.from_dict(bundle["heuristic_baseline"])
    cb_model = load_gbdt_artifacts("catboost", models_dir / "catboost")
    xgb_model = load_gbdt_artifacts("xgboost", models_dir / "xgboost")
    nn_model = load_conv1d(models_dir / "conv1d_causal")
    q_head = load_quantile_head(models_dir / "quantile_head")

    probs_map: dict[str, list[float]] = {
        "heuristic_baseline": base_model.predict_proba(df_test),
        "catboost": predict_gbdt(cb_model, df_test).tolist(),
        "xgboost": predict_gbdt(xgb_model, df_test).tolist(),
        "conv1d_causal": predict_conv1d(nn_model, raw_panel, df_test).tolist(),
    }

    y_true = [int(v) for v in df_test["y_drop"].to_list()]
    threshold_frontier = {name: _compute_threshold_frontier(df_test, p, cfg) for name, p in probs_map.items()}
    lift_curve = {name: _compute_lift_curve(y_true, p) for name, p in probs_map.items()}
    calibration_bins = {name: _compute_calibration_bins(y_true, p) for name, p in probs_map.items()}

    p10, p50, p90 = predict_quantiles(q_head, df_test)
    p10_l, p50_l, p90_l = p10.tolist(), p50.tolist(), p90.tolist()

    obs_indices = [i for i, d in enumerate(df_test["obs_future_days"].to_list()) if int(d) > 0]
    rng = random.Random(cfg.seed)
    sample_idx = sorted(rng.sample(obs_indices, min(600, len(obs_indices))))

    rets = df_test["retailer"].to_list()
    skus = df_test["sku_id"].to_list()
    depts = df_test["departamento_norm"].to_list()
    prices = df_test["target_price"].to_list()
    raw_drops = df_test["raw_drop_pct"].to_list()
    stockouts = df_test["is_stockout_7d"].to_list()
    min_p_futs = df_test["min_p_fut"].to_list()
    last_p_futs = df_test["last_p_fut"].to_list()
    trig_p_futs = df_test["first_trigger_p_fut"].to_list()

    quantile_scatter = [
        {
            "retailer": str(rets[i]),
            "departamento": str(depts[i]),
            "target_price": round(float(prices[i]), 2),
            "raw_drop_pct": round(float(raw_drops[i]), 5),
            "p10": round(float(p10_l[i]), 5),
            "p50": round(float(p50_l[i]), 5),
            "p90": round(float(p90_l[i]), 5),
            "covered": bool(float(p10_l[i]) <= float(raw_drops[i]) <= float(p90_l[i])),
        }
        for i in sample_idx
    ]

    best_model = str(bundle["best_model"])
    best_probs = probs_map[best_model]

    def _row_case(i: int, outcome_type: str, realized_sav: float) -> dict[str, Any]:
        ret, sku = str(rets[i]), str(skus[i])
        return {
            "retailer": ret,
            "sku_id": sku,
            "product_name": prod_names.get((ret, sku), f"{ret}:{sku}"),
            "departamento": str(depts[i]),
            "target_price": round(float(prices[i]), 2),
            "pred_prob": round(float(best_probs[i]), 4),
            "p10": round(float(p10_l[i]), 4),
            "p50": round(float(p50_l[i]), 4),
            "p90": round(float(p90_l[i]), 4),
            "min_p_fut": round(float(min_p_futs[i]), 2) if min_p_futs[i] is not None else None,
            "last_p_fut": round(float(last_p_futs[i]), 2) if last_p_futs[i] is not None else None,
            "first_trigger_p_fut": round(float(trig_p_futs[i]), 2) if trig_p_futs[i] is not None else None,
            "realized_savings_pct": round(realized_sav, 4),
            "outcome_type": outcome_type,
        }

    ranked = sorted(range(df_test.height), key=lambda i: float(best_probs[i]), reverse=True)
    trigger_hits = [
        _row_case(i, "trigger_hit", (float(prices[i]) - float(trig_p_futs[i])) / float(prices[i]))
        for i in ranked
        if trig_p_futs[i] is not None
    ][:6]
    bullish_fp = [
        _row_case(i, "bullish_fp", (float(prices[i]) - float(last_p_futs[i])) / float(prices[i]))
        for i in ranked
        if not bool(stockouts[i]) and trig_p_futs[i] is None and last_p_futs[i] is not None and float(last_p_futs[i]) > float(prices[i])
    ][:5]
    stockout_cases = [
        _row_case(i, "stockout", -cfg.stockout_penalty)
        for i in ranked
        if bool(stockouts[i])
    ][:5]

    payload = {
        "best_model": best_model,
        "n_holdout_rows": df_test.height,
        "threshold_frontier": threshold_frontier,
        "lift_curve": lift_curve,
        "calibration_bins": calibration_bins,
        "quantile_scatter_sample": quantile_scatter,
        "case_studies": {
            "trigger_hits": trigger_hits,
            "bullish_fp": bullish_fp,
            "stockouts": stockout_cases,
        },
    }
    out_path = docs_dir / "notebook_diagnostics.json"
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Exported {out_path} ({df_test.height} holdout rows)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export notebook diagnostics JSON from saved price-drop models")
    parser.add_argument("--duckdb-path", default=None)
    parser.add_argument("--models-dir", default="models/price_drop")
    parser.add_argument("--docs-dir", default="docs/ml/price_drop")
    parser.add_argument("--campaigns-path", default="config/analisis/campanas.json")
    parser.add_argument("--seed", type=int, default=42)
    return export_diagnostics(parser.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
