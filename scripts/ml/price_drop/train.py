"""CLI orchestrator for 7-day price-drop training, dual-regime validation, and SSOT reporting."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from scripts.ml.price_drop.baseline import HeuristicBaseline
from scripts.ml.price_drop.config import PriceDropConfig, Regime, resolve_duckdb_path
from scripts.ml.price_drop.dataset import build_causal_history_panel, build_dataset, inspect_history_dates
from scripts.ml.price_drop.metrics import (
    average_precision,
    brier_score,
    evaluate_disaggregated,
    expected_calibration_error,
    precision_at_top_k,
    quantile_metrics,
)
from scripts.ml.price_drop.report import generate_diagnostic_plots, render_eval_report_md, render_model_card_md
from scripts.ml.price_drop.simulator import optimize_threshold, simulate_policy, simulate_sensitivity_grid
from scripts.ml.price_drop.splits import plan_temporal_splits


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="7-Day Price Drop Prediction (Buy Now vs. Wait)")
    parser.add_argument("--duckdb-path", default=None, help="Path to historial.duckdb")
    parser.add_argument("--models-dir", default="models/price_drop", help="Directory for serialized models")
    parser.add_argument("--docs-dir", default="docs/ml/price_drop", help="Directory for SSOT metrics & reports")
    parser.add_argument("--campaigns-path", default="config/analisis/campanas.json", help="Path to campanas.json")
    parser.add_argument("--price-basis", choices=["selling_price", "effective_all_in"], default="selling_price")
    parser.add_argument("--stockout-penalty", type=float, default=0.10)
    parser.add_argument("--c-wait", type=float, default=0.0)
    parser.add_argument("--max-nn-rows", type=int, default=50000)
    parser.add_argument("--nn-epochs", type=int, default=8)
    parser.add_argument("--shap-sample", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--eval-only", action="store_true", help="Reload saved models and evaluate holdout")
    return parser


def _eval_model_dict(
    df_test: pl.DataFrame,
    probs: list[float],
    threshold: float,
    cfg: PriceDropConfig,
) -> dict[str, Any]:
    y_true = [int(v) for v in df_test["y_drop"].to_list()]
    ap = average_precision(y_true, probs)
    patk = precision_at_top_k(y_true, probs)
    brier = brier_score(y_true, probs)
    ece = expected_calibration_error(y_true, probs)
    sim = simulate_policy(df_test, probs, threshold=threshold, stockout_penalty=cfg.stockout_penalty, c_wait=cfg.c_wait)
    return {
        "pr_auc": round(ap, 6),
        **patk,
        "brier": round(brier, 6),
        "ece": round(ece, 6),
        "threshold": round(threshold, 4),
        "wait_rate": sim.wait_rate,
        "net_savings_pct": sim.net_savings_pct,
        "net_savings_soles": sim.net_savings_soles,
        "oracle_savings_pct": sim.oracle_savings_pct,
        "capture_ratio": sim.capture_ratio,
        "n_trigger_hits": sim.n_trigger_hits,
        "n_deadline_fallbacks": sim.n_deadline_fallbacks,
        "n_price_increases_on_wait": sim.n_price_increases_on_wait,
        "n_stockouts_on_wait": sim.n_stockouts_on_wait,
    }


def run_pipeline(args: argparse.Namespace) -> int:
    cfg = PriceDropConfig(
        price_basis=args.price_basis,
        stockout_penalty=args.stockout_penalty,
        c_wait=args.c_wait,
        max_nn_rows=args.max_nn_rows,
        nn_epochs=args.nn_epochs,
        shap_sample=args.shap_sample,
        seed=args.seed,
    )
    db_path = resolve_duckdb_path(args.duckdb_path)
    if not db_path.exists():
        print(f"DuckDB not found: {db_path}", file=sys.stderr)
        return 2

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        available_dates = inspect_history_dates(con)
        plan = plan_temporal_splits(available_dates, cfg)
        if plan.regime == Regime.INSUFFICIENT_DATA:
            print(f"INSUFFICIENT_DATA: {plan.reason}", file=sys.stderr)
            return 2

        campaigns_path = Path(args.campaigns_path)
        df_all, audit_meta = build_dataset(con, cfg, campaigns_path)
        raw_panel = build_causal_history_panel(con, cfg, campaigns_path)
    finally:
        con.close()

    if df_all.is_empty():
        print("INSUFFICIENT_DATA: labeled dataset is empty.", file=sys.stderr)
        return 2

    df_train = df_all.filter(pl.col("dt").is_in(list(plan.train_dates)))
    df_test = df_all.filter(pl.col("dt").is_in(list(plan.test_dates)))
    if df_train.is_empty() or df_test.is_empty():
        print("INSUFFICIENT_DATA: train or test split is empty.", file=sys.stderr)
        return 2

    from scripts.ml.price_drop.conv1d import load_conv1d, predict_conv1d, save_conv1d, train_conv1d
    from scripts.ml.price_drop.models import (
        compute_shap_importance,
        fit_temporal_calibrator,
        load_gbdt_artifacts,
        load_quantile_head,
        predict_gbdt,
        predict_quantiles,
        save_gbdt_artifacts,
        save_quantile_head,
        train_catboost,
        train_quantile_head,
        train_xgboost,
    )

    models_dir = Path(args.models_dir)
    docs_dir = Path(args.docs_dir)
    models_dir.mkdir(parents=True, exist_ok=True)
    docs_dir.mkdir(parents=True, exist_ok=True)

    cv_folds_meta: list[dict[str, Any]] = []

    if args.eval_only:
        bundle = json.loads((models_dir / "bundle.json").read_text(encoding="utf-8"))
        base_model = HeuristicBaseline.from_dict(bundle["heuristic_baseline"])
        cb_model = load_gbdt_artifacts("catboost", models_dir / "catboost")
        xgb_model = load_gbdt_artifacts("xgboost", models_dir / "xgboost")
        nn_model = load_conv1d(models_dir / "conv1d_causal")
        q_head = load_quantile_head(models_dir / "quantile_head")
        thresholds = bundle["thresholds"]
        best_model = bundle["best_model"]
        best_gbdt = bundle["best_gbdt"]
        cv_folds_meta = bundle.get("cv_folds", [])
    else:
        df_inner_tr = df_all.filter(pl.col("dt").is_in(list(plan.inner_train_dates)))
        df_inner_cal = df_all.filter(pl.col("dt").is_in(list(plan.inner_cal_dates)))

        # Selection & calibration strictly inside train_dates (never holdout)
        cal_scores: dict[str, float] = {}
        cal_probs: dict[str, list[float]] = {}
        cal_y: list[int] = []

        if plan.regime == Regime.WALK_FORWARD_READY and plan.folds:
            oof_y_list: list[int] = []
            oof_probs: dict[str, list[float]] = {
                "heuristic_baseline": [],
                "catboost": [],
                "xgboost": [],
                "conv1d_causal": [],
            }
            df_oof_parts: list[pl.DataFrame] = []
            for f in plan.folds:
                f_tr = df_all.filter(pl.col("dt").is_in(list(f.train_dates)))
                f_va = df_all.filter(pl.col("dt").is_in(list(f.val_dates)))
                if f_tr.is_empty() or f_va.is_empty():
                    continue
                df_oof_parts.append(f_va)
                oof_y_list.extend(int(v) for v in f_va["y_drop"].to_list())

                b_f = HeuristicBaseline().fit(f_tr)
                p_b = b_f.predict_proba(f_va)
                cb_f = train_catboost(f_tr, None, cfg)
                p_cb = predict_gbdt(cb_f, f_va).tolist()
                xgb_f = train_xgboost(f_tr, None, cfg)
                p_xgb = predict_gbdt(xgb_f, f_va).tolist()
                nn_f = train_conv1d(raw_panel, f_tr, None, cfg)
                p_nn = predict_conv1d(nn_f, raw_panel, f_va).tolist()

                oof_probs["heuristic_baseline"].extend(p_b)
                oof_probs["catboost"].extend(p_cb)
                oof_probs["xgboost"].extend(p_xgb)
                oof_probs["conv1d_causal"].extend(p_nn)
                cv_folds_meta.append(
                    {
                        "fold_id": f.fold_id,
                        "n_train": f_tr.height,
                        "n_val": f_va.height,
                        "catboost_pr_auc": round(average_precision([int(v) for v in f_va["y_drop"].to_list()], p_cb), 6),
                        "xgboost_pr_auc": round(average_precision([int(v) for v in f_va["y_drop"].to_list()], p_xgb), 6),
                    }
                )
            df_cal_ref = pl.concat(df_oof_parts)
            cal_y = oof_y_list
            cal_probs = oof_probs
            for m_name, p_list in cal_probs.items():
                cal_scores[m_name] = average_precision(cal_y, p_list)
        else:
            df_cal_ref = df_inner_cal
            cal_y = [int(v) for v in df_inner_cal["y_drop"].to_list()]
            b_in = HeuristicBaseline().fit(df_inner_tr)
            cb_in = train_catboost(df_inner_tr, None, cfg)
            xgb_in = train_xgboost(df_inner_tr, None, cfg)
            nn_in = train_conv1d(raw_panel, df_inner_tr, None, cfg)
            cal_probs = {
                "heuristic_baseline": b_in.predict_proba(df_inner_cal),
                "catboost": predict_gbdt(cb_in, df_inner_cal).tolist(),
                "xgboost": predict_gbdt(xgb_in, df_inner_cal).tolist(),
                "conv1d_causal": predict_conv1d(nn_in, raw_panel, df_inner_cal).tolist(),
            }
            for m_name, p_list in cal_probs.items():
                cal_scores[m_name] = average_precision(cal_y, p_list)

        best_model = max(cal_scores, key=lambda k: cal_scores[k])
        best_gbdt = "catboost" if cal_scores["catboost"] >= cal_scores["xgboost"] else "xgboost"

        thresholds: dict[str, float] = {}
        for m_name, p_list in cal_probs.items():
            th, _ = optimize_threshold(df_cal_ref, p_list, stockout_penalty=cfg.stockout_penalty, c_wait=cfg.c_wait)
            thresholds[m_name] = th

        # Final fit on full train_dates (embargoed from holdout)
        base_model = HeuristicBaseline().fit(df_train)
        cb_model = train_catboost(df_train, None, cfg)
        xgb_model = train_xgboost(df_train, None, cfg)
        nn_model = train_conv1d(raw_panel, df_train, None, cfg)

        if plan.regime == Regime.WALK_FORWARD_READY and len(set(cal_y)) > 1:
            cb_model.calibrator = fit_temporal_calibrator(cal_probs["catboost"], cal_y)
            xgb_model.calibrator = fit_temporal_calibrator(cal_probs["xgboost"], cal_y)
            nn_model.calibrator = fit_temporal_calibrator(cal_probs["conv1d_causal"], cal_y)

        q_head = train_quantile_head(best_gbdt, df_train, None, cfg)

        save_gbdt_artifacts(cb_model, models_dir / "catboost")
        save_gbdt_artifacts(xgb_model, models_dir / "xgboost")
        save_conv1d(nn_model, models_dir / "conv1d_causal")
        save_quantile_head(q_head, models_dir / "quantile_head")
        (models_dir / "bundle.json").write_text(
            json.dumps(
                {
                    "heuristic_baseline": base_model.to_dict(),
                    "thresholds": thresholds,
                    "best_model": best_model,
                    "best_gbdt": best_gbdt,
                    "cv_folds": cv_folds_meta,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    probs_test = {
        "heuristic_baseline": base_model.predict_proba(df_test),
        "catboost": predict_gbdt(cb_model, df_test).tolist(),
        "xgboost": predict_gbdt(xgb_model, df_test).tolist(),
        "conv1d_causal": predict_conv1d(nn_model, raw_panel, df_test).tolist(),
    }

    models_eval = {
        name: _eval_model_dict(df_test, probs_test[name], thresholds[name], cfg)
        for name in ("heuristic_baseline", "catboost", "xgboost", "conv1d_causal")
    }

    best_probs = probs_test[best_model]
    best_th = thresholds[best_model]
    sens_grid = simulate_sensitivity_grid(
        df_test,
        best_probs,
        threshold=best_th,
        stockout_penalty=cfg.stockout_penalty,
        c_wait_grid=cfg.c_wait_sensitivity,
    )
    disagg = evaluate_disaggregated(df_test, best_probs, threshold=best_th, cfg=cfg)

    df_test_obs = df_test.filter(pl.col("obs_future_days") > 0)
    p10, p50, p90 = predict_quantiles(q_head, df_test_obs)
    y_q = [float(v) for v in df_test_obs["y_drop_pct_clipped"].to_list()]
    q_metrics = {"family": best_gbdt, **quantile_metrics(y_q, p10.tolist(), p50.tolist(), p90.tolist())}

    gbdt_obj = cb_model if best_gbdt == "catboost" else xgb_model
    shap_top = compute_shap_importance(gbdt_obj, df_test, max_samples=cfg.shap_sample, seed=cfg.seed)

    base_m = models_eval["heuristic_baseline"]
    best_m = models_eval[best_model]
    production_ready = bool(
        plan.regime == Regime.WALK_FORWARD_READY
        and best_m["net_savings_pct"] > base_m["net_savings_pct"]
        and best_m["net_savings_pct"] > 0.0
        and best_m["pr_auc"] > base_m["pr_auc"]
    )

    metrics_payload: dict[str, Any] = {
        "regime": plan.regime.value,
        "status_banner": plan.status_banner,
        "production_ready": production_ready,
        "best_model": best_model,
        "best_gbdt": best_gbdt,
        "config": {
            "horizon_days": cfg.horizon_days,
            "drop_threshold": cfg.drop_threshold,
            "max_valid_drop_pct": cfg.max_valid_drop_pct,
            "min_retailer_window_days": cfg.min_retailer_window_days,
            "price_basis": cfg.price_basis,
            "stockout_penalty": cfg.stockout_penalty,
            "c_wait": cfg.c_wait,
        },
        "splits": {
            "n_available_days": plan.n_available_days,
            "max_dt": plan.max_dt.isoformat() if plan.max_dt else None,
            "right_censor_cutoff": plan.right_censor_cutoff.isoformat() if plan.right_censor_cutoff else None,
            "train_dates": [d.isoformat() for d in plan.train_dates],
            "embargo_dates": [d.isoformat() for d in plan.embargo_dates],
            "test_dates": [d.isoformat() for d in plan.test_dates],
            "cv_folds": cv_folds_meta,
        },
        "dataset_audit": audit_meta,
        "models": models_eval,
        "c_wait_sensitivity": sens_grid,
        "disaggregated": disagg,
        "quantile_head": q_metrics,
        "shap_top_features": shap_top,
    }

    (docs_dir / "metrics.json").write_text(json.dumps(metrics_payload, indent=2), encoding="utf-8")
    (docs_dir / "eval_report.md").write_text(render_eval_report_md(metrics_payload), encoding="utf-8")
    (docs_dir / "model_card.md").write_text(render_model_card_md(metrics_payload), encoding="utf-8")
    generate_diagnostic_plots(
        {
            "y_true": [int(v) for v in df_test["y_drop"].to_list()],
            "probs_by_model": probs_test,
            "sim_by_model": models_eval,
            "shap_top_features": shap_top,
        },
        docs_dir / "assets",
    )

    print(
        f"regime={plan.regime.value} production_ready={production_ready} "
        f"status_banner={plan.status_banner} best_model={best_model}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    return run_pipeline(args)


if __name__ == "__main__":
    sys.exit(main())
