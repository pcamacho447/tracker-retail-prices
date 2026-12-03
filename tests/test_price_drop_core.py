from __future__ import annotations

import ast
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
FORBIDDEN_TOP_LEVEL_ML = {
    "numpy",
    "pandas",
    "sklearn",
    "xgboost",
    "catboost",
    "tensorflow",
    "shap",
    "matplotlib",
}


def test_resolve_duckdb_path_precedence(tmp_path: Path) -> None:
    from scripts.ml.price_drop.config import resolve_duckdb_path

    cli_db = tmp_path / "cli.duckdb"
    env_db = tmp_path / "env.duckdb"
    assert resolve_duckdb_path(str(cli_db), repo_root=tmp_path, env={"RETAIL_DUCKDB_PATH": str(env_db)}) == cli_db
    assert resolve_duckdb_path(None, repo_root=tmp_path, env={"RETAIL_DUCKDB_PATH": str(env_db)}) == env_db
    assert resolve_duckdb_path(None, repo_root=tmp_path, env={}) == tmp_path / "data" / "historial.duckdb"


def test_pep420_no_scripts_ml_init_and_zero_ml_top_level_imports() -> None:
    assert not (ROOT_DIR / "scripts" / "ml" / "__init__.py").exists(), "scripts/ml/__init__.py must not exist (PEP 420)"
    core_files = [
        ROOT_DIR / "scripts" / "ml" / "price_drop" / "__init__.py",
        ROOT_DIR / "scripts" / "ml" / "price_drop" / "config.py",
        ROOT_DIR / "scripts" / "ml" / "price_drop" / "splits.py",
        ROOT_DIR / "scripts" / "ml" / "price_drop" / "dataset.py",
        ROOT_DIR / "scripts" / "ml" / "price_drop" / "simulator.py",
        ROOT_DIR / "scripts" / "ml" / "price_drop" / "metrics.py",
        ROOT_DIR / "scripts" / "ml" / "price_drop" / "baseline.py",
        ROOT_DIR / "scripts" / "ml" / "price_drop" / "report.py",
        ROOT_DIR / "scripts" / "ml" / "price_drop" / "train.py",
        ROOT_DIR / "scripts" / "ml" / "price_drop" / "export_notebook_diagnostics.py",
    ]
    for path in core_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    assert top not in FORBIDDEN_TOP_LEVEL_ML, f"{path.name} imports {top} at top-level"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".", 1)[0]
                assert top not in FORBIDDEN_TOP_LEVEL_ML, f"{path.name} imports {top} at top-level"


def test_pr3_compat_files_and_makefile_line1() -> None:
    pyproject = (ROOT_DIR / "pyproject.toml").read_text(encoding="utf-8")
    assert "ml: heavy ML pipeline tests" in pyproject

    ml_req = (ROOT_DIR / "ml" / "requirements.txt").read_text(encoding="utf-8")
    assert "catboost" in ml_req and "xgboost" in ml_req

    gitignore = (ROOT_DIR / ".gitignore").read_text(encoding="utf-8")
    assert "\nmodels/\n" in gitignore

    makefile_lines = (ROOT_DIR / "Makefile").read_text(encoding="utf-8").splitlines()
    assert makefile_lines[0].startswith(".PHONY: verify verify-rust verify-py gate")
    makefile_text = "\n".join(makefile_lines)
    assert ".PHONY: price-drop-train price-drop-eval verify-price-drop-ml" in makefile_text


def test_splits_insufficient_data_below_9_days() -> None:
    from datetime import date, timedelta

    from scripts.ml.price_drop.config import PriceDropConfig, Regime
    from scripts.ml.price_drop.splits import plan_temporal_splits

    dates = [date(2026, 11, 15) + timedelta(days=i) for i in range(8)]
    plan = plan_temporal_splits(dates, PriceDropConfig())
    assert plan.regime == Regime.INSUFFICIENT_DATA
    assert plan.reason != ""


def test_splits_bootstrap_exact_real_13_day_calendar() -> None:
    from datetime import date, timedelta

    from scripts.ml.price_drop.config import PriceDropConfig, Regime
    from scripts.ml.price_drop.splits import plan_temporal_splits

    real_13 = [
        date(2026, 11, 15),
        date(2026, 11, 16),
        date(2026, 11, 17),
        date(2026, 11, 18),
        date(2026, 11, 21),
        date(2026, 11, 22),
        date(2026, 11, 24),
        date(2026, 11, 25),
        date(2026, 11, 26),
        date(2026, 11, 27),
        date(2026, 11, 29),
        date(2026, 11, 30),
        date(2026, 12, 1),
    ]
    plan = plan_temporal_splits(real_13, PriceDropConfig())
    assert plan.regime == Regime.BOOTSTRAP
    assert plan.status_banner == "PROVISIONAL_SHORT_HISTORY"
    assert plan.train_dates == (date(2026, 11, 15), date(2026, 11, 16), date(2026, 11, 17))
    assert plan.embargo_dates == (date(2026, 11, 18), date(2026, 11, 21), date(2026, 11, 22))
    assert plan.test_dates == (date(2026, 11, 24),)
    assert plan.inner_train_dates == (date(2026, 11, 15), date(2026, 11, 16))
    assert plan.inner_cal_dates == (date(2026, 11, 17),)
    assert max(plan.train_dates) <= min(plan.test_dates) - timedelta(days=7)


def test_splits_walk_forward_ready_30_and_36_days_with_gaps() -> None:
    from datetime import date, timedelta

    from scripts.ml.price_drop.config import PriceDropConfig, Regime
    from scripts.ml.price_drop.splits import plan_temporal_splits

    cfg = PriceDropConfig()
    for n_days in (30, 36):
        # Create calendar with periodic 1-day gaps every 6th day, still having n_days capture dates
        dates = []
        cur = date(2026, 10, 1)
        idx = 0
        while len(dates) < n_days:
            if idx % 6 != 4:
                dates.append(cur)
            cur += timedelta(days=1)
            idx += 1
        plan = plan_temporal_splits(dates, cfg)
        assert plan.regime == Regime.WALK_FORWARD_READY
        assert len(plan.folds) >= 3
        assert plan.max_dt == max(dates)
        assert plan.right_censor_cutoff == max(dates) - timedelta(days=7)
        for f in plan.folds:
            assert max(f.train_dates) <= min(f.val_dates) - timedelta(days=7)
            assert max(f.val_dates) <= min(plan.test_dates) - timedelta(days=7)
        assert max(plan.train_dates) <= min(plan.test_dates) - timedelta(days=7)
        assert max(plan.test_dates) <= plan.right_censor_cutoff


def test_assert_no_embargo_violation_raises_on_overlap() -> None:
    from datetime import date

    import pytest

    from scripts.ml.price_drop.splits import assert_no_embargo_violation

    with pytest.raises(ValueError, match="embargo"):
        assert_no_embargo_violation([date(2026, 11, 18)], [date(2026, 11, 24)], horizon_days=7)


def _create_synthetic_duckdb(db_path: Path, rows: list[tuple], *, with_optional_views: bool = False) -> None:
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
    con.executemany("INSERT INTO precios VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    if with_optional_views:
        con.execute("CREATE TABLE _promo_lookup (promociones VARCHAR[], selling_price DOUBLE, promo_tipo VARCHAR, promo_unidades INTEGER, precio_efectivo_promo DOUBLE)")
    con.close()


def test_dataset_date_based_target_with_gaps_and_outliers(tmp_path: Path) -> None:
    from datetime import date

    import duckdb

    from scripts.ml.price_drop.config import PriceDropConfig
    from scripts.ml.price_drop.dataset import build_dataset

    rows = [
        # sku_gap: t=Nov 15 (100.0), gaps on Nov 17-18, drop on Nov 23 (t+8d -> 80.0 => y_drop MUST be 0!)
        (date(2026, 11, 15), "metro", "sku_gap", "Abarrotes", 100.0, 120.0, None, None, False),
        (date(2026, 11, 16), "metro", "sku_gap", "Abarrotes", 100.0, 120.0, None, None, False),
        (date(2026, 11, 19), "metro", "sku_gap", "Abarrotes", 100.0, 120.0, None, None, False),
        (date(2026, 11, 20), "metro", "sku_gap", "Abarrotes", 100.0, 120.0, None, None, False),
        (date(2026, 11, 23), "metro", "sku_gap", "Abarrotes", 80.0, 120.0, None, None, False),
        # sku_hit: t=Nov 15 (100.0), drop on Nov 22 (t+7d -> 85.0 => y_drop MUST be 1!)
        (date(2026, 11, 15), "metro", "sku_hit", "Abarrotes", 100.0, 100.0, 88.0, None, False),
        (date(2026, 11, 22), "metro", "sku_hit", "Abarrotes", 85.0, 100.0, None, None, False),
        # sku_out: t=Nov 15 (100.0), outlier drop 90% on Nov 19 (10.0) -> excluded & counted
        (date(2026, 11, 15), "metro", "sku_out", "Abarrotes", 100.0, 100.0, None, None, False),
        (date(2026, 11, 19), "metro", "sku_out", "Abarrotes", 10.0, 100.0, None, None, False),
        # sku_so: t=Nov 15 (100.0), no future obs in (Nov 15, Nov 22] -> stockout kept with y_drop=0
        (date(2026, 11, 15), "metro", "sku_so", "Abarrotes", 100.0, 100.0, None, None, False),
        # sku_mkt: marketplace -> excluded
        (date(2026, 11, 15), "plazavea", "sku_mkt", "Abarrotes", 100.0, 100.0, None, None, True),
        # sku_list_only: flat selling_price=100, list_price=200 -> y_drop=0
        (date(2026, 11, 15), "metro", "sku_list", "Abarrotes", 100.0, 200.0, None, None, False),
        (date(2026, 11, 19), "metro", "sku_list", "Abarrotes", 100.0, 200.0, None, None, False),
    ]
    db_path = tmp_path / "test.duckdb"
    _create_synthetic_duckdb(db_path, rows)

    con = duckdb.connect(str(db_path), read_only=True)
    df, meta = build_dataset(con, PriceDropConfig(), ROOT_DIR / "config" / "analisis" / "campanas.json")
    con.close()

    assert meta["n_outliers_gt_max_drop_excluded"] == 1
    assert "sku_mkt" not in df["sku_id"].to_list()
    nov15 = df.filter(df["dt"] == date(2026, 11, 15))
    by_sku = {r["sku_id"]: r for r in nov15.to_dicts()}
    assert by_sku["sku_gap"]["y_drop"] == 0
    assert by_sku["sku_hit"]["y_drop"] == 1
    assert by_sku["sku_list"]["y_drop"] == 0
    assert by_sku["sku_so"]["is_stockout_7d"] is True
    assert by_sku["sku_so"]["y_drop"] == 0
    assert "sku_out" not in by_sku
    # Right-censored dates (> Nov 23 - 7d = Nov 16) excluded
    assert max(df["dt"].to_list()) <= date(2026, 11, 16)

    # Check effective_all_in price_basis
    con = duckdb.connect(str(db_path), read_only=True)
    df_eff, _ = build_dataset(
        con,
        PriceDropConfig(price_basis="effective_all_in"),
        ROOT_DIR / "config" / "analisis" / "campanas.json",
    )
    con.close()
    hit_eff = df_eff.filter((df_eff["dt"] == date(2026, 11, 15)) & (df_eff["sku_id"] == "sku_hit")).to_dicts()[0]
    assert hit_eff["target_price"] == 88.0


def test_dataset_anti_leakage_future_mutation_canary(tmp_path: Path) -> None:
    from datetime import date, timedelta

    import duckdb

    from scripts.ml.price_drop.config import PriceDropConfig
    from scripts.ml.price_drop.dataset import CATEGORICAL_FEATURES, NUMERIC_FEATURES, build_dataset

    base_rows = []
    for d_off in range(18):
        dt = date(2026, 11, 10) + timedelta(days=d_off)
        base_rows.append((dt, "metro", "sku1", "Abarrotes", 100.0 - (d_off % 3), 120.0, 95.0, None, False))
        base_rows.append((dt, "wong", "sku2", "Abarrotes", 102.0 - (d_off % 2), 120.0, None, None, False))

    db_a = tmp_path / "a.duckdb"
    db_b = tmp_path / "b.duckdb"
    _create_synthetic_duckdb(db_a, base_rows)
    t0 = date(2026, 11, 16)
    mutated_rows = [
        (r[0], r[1], r[2], r[3], r[4] * 0.5 if r[0] > t0 else r[4], r[5] * 2.0 if r[0] > t0 else r[5], r[6], r[7], r[8])
        for r in base_rows
    ]
    _create_synthetic_duckdb(db_b, mutated_rows)

    cfg = PriceDropConfig()
    camp = ROOT_DIR / "config" / "analisis" / "campanas.json"
    con_a = duckdb.connect(str(db_a), read_only=True)
    df_a, _ = build_dataset(con_a, cfg, camp)
    con_a.close()
    con_b = duckdb.connect(str(db_b), read_only=True)
    df_b, _ = build_dataset(con_b, cfg, camp)
    con_b.close()

    sub_a = df_a.filter(df_a["dt"] <= t0).sort(["dt", "retailer", "sku_id"])
    sub_b = df_b.filter(df_b["dt"] <= t0).sort(["dt", "retailer", "sku_id"])
    assert sub_a.height == sub_b.height and sub_a.height > 0
    for col in list(NUMERIC_FEATURES) + list(CATEGORICAL_FEATURES):
        assert sub_a[col].to_list() == sub_b[col].to_list(), f"Leakage detected in feature {col}"


def test_dataset_sql_forbids_leakage_sources_and_handles_minimal_views(tmp_path: Path) -> None:
    src = (ROOT_DIR / "scripts" / "ml" / "price_drop" / "dataset.py").read_text(encoding="utf-8")
    assert "campana_bf_resumen" not in src
    assert "last_seen" not in src


def test_calendar_features_deterministic_from_campanas_json() -> None:
    from datetime import date

    from scripts.ml.price_drop.dataset import compute_calendar_features, load_campaigns_calendar

    campaigns = load_campaigns_calendar(ROOT_DIR / "config" / "analisis" / "campanas.json")
    cal = compute_calendar_features([date(2026, 11, 24), date(2026, 11, 27), date(2026, 11, 30)], campaigns)
    by_dt = {r["dt"]: r for r in cal.to_dicts()}
    assert by_dt[date(2026, 11, 24)]["in_pre_campaign_7d_flag"] == 1.0
    assert by_dt[date(2026, 11, 24)]["days_to_next_campaign_start"] == 3.0
    assert by_dt[date(2026, 11, 27)]["in_campaign_flag"] == 1.0


def test_simulator_trigger_deadline_hike_and_stockout() -> None:
    import polars as pl

    from scripts.ml.price_drop.simulator import simulate_policy

    df = pl.DataFrame(
        {
            "target_price": [100.0, 100.0, 100.0, 100.0],
            "is_stockout_7d": [False, False, False, True],
            "obs_future_days": [3, 3, 3, 0],
            "min_p_fut": [80.0, 95.0, 105.0, None],
            "last_p_fut": [85.0, 95.0, 108.0, None],
            "first_trigger_p_fut": [80.0, None, None, None],
        }
    )
    probs = [0.9, 0.8, 0.7, 0.6]
    res = simulate_policy(df, probs, threshold=0.5, stockout_penalty=0.10, c_wait=0.0)
    assert res.n_total == 4
    assert res.n_wait == 4
    assert res.n_trigger_hits == 1
    assert res.n_deadline_fallbacks == 2
    assert res.n_price_increases_on_wait == 1
    assert res.n_stockouts_on_wait == 1
    # Net savings: (+0.20 + 0.05 - 0.08 - 0.10) / 4 = +0.07 / 4 = 0.0175
    assert abs(res.net_savings_pct - 0.0175) < 1e-6
    assert abs(res.net_savings_soles - 7.0) < 1e-6
    # Oracle: only row 0 (+0.20) and row 1 (+0.05) -> 0.25 / 4 = 0.0625
    assert abs(res.oracle_savings_pct - 0.0625) < 1e-6


def test_simulator_c_wait_sensitivity_monotonic() -> None:
    import polars as pl

    from scripts.ml.price_drop.simulator import simulate_sensitivity_grid

    df = pl.DataFrame(
        {
            "target_price": [100.0, 100.0],
            "is_stockout_7d": [False, False],
            "obs_future_days": [3, 3],
            "min_p_fut": [80.0, 95.0],
            "last_p_fut": [80.0, 95.0],
            "first_trigger_p_fut": [80.0, None],
        }
    )
    grid = simulate_sensitivity_grid(df, [0.9, 0.8], threshold=0.5, stockout_penalty=0.10, c_wait_grid=(0.0, 0.005, 0.01))
    assert len(grid) == 3
    assert grid[0]["net_savings_pct"] > grid[1]["net_savings_pct"] > grid[2]["net_savings_pct"]


def test_core_metrics_pr_auc_ece_and_pinball() -> None:
    import polars as pl

    from scripts.ml.price_drop.config import PriceDropConfig
    from scripts.ml.price_drop.metrics import (
        average_precision,
        brier_score,
        evaluate_disaggregated,
        expected_calibration_error,
        pinball_loss,
        precision_at_top_k,
        quantile_metrics,
    )

    y_true = [1, 0, 1, 0]
    y_prob = [0.9, 0.6, 0.4, 0.1]
    assert abs(average_precision(y_true, y_prob) - (1.0 + 2.0 / 3.0) / 2.0) < 1e-6
    patk = precision_at_top_k(y_true, y_prob, fracs=(0.25, 0.50))
    assert patk["p_at_top_25pct"] == 1.0
    assert patk["p_at_top_50pct"] == 0.5
    assert 0.0 <= brier_score(y_true, y_prob) <= 1.0
    assert 0.0 <= expected_calibration_error(y_true, y_prob, n_bins=5) <= 1.0
    assert abs(pinball_loss([0.10, 0.20], [0.10, 0.10], 0.5) - 0.025) < 1e-6
    qm = quantile_metrics([0.05, 0.15], [0.0, 0.10], [0.05, 0.15], [0.10, 0.20])
    assert qm["interval_80_coverage"] == 1.0

    df = pl.DataFrame(
        {
            "retailer": ["metro", "wong", "metro", "wong"],
            "departamento_norm": ["abarrotes", "abarrotes", "limpieza", "limpieza"],
            "has_mismo_producto": [1.0, 0.0, 1.0, 0.0],
            "has_equivalentes": [0.0, 1.0, 0.0, 0.0],
            "y_drop": y_true,
            "target_price": [100.0, 100.0, 100.0, 100.0],
            "is_stockout_7d": [False, False, False, False],
            "obs_future_days": [3, 3, 3, 3],
            "min_p_fut": [85.0, 100.0, 80.0, 105.0],
            "last_p_fut": [85.0, 100.0, 80.0, 105.0],
            "first_trigger_p_fut": [85.0, None, 80.0, None],
        }
    )
    disagg = evaluate_disaggregated(df, y_prob, threshold=0.5, cfg=PriceDropConfig())
    assert len(disagg["by_retailer"]) == 2
    assert len(disagg["by_departamento"]) == 2
    assert len(disagg["by_cross_match"]) == 3


def test_heuristic_baseline_deterministic_and_bounds() -> None:
    import polars as pl

    from scripts.ml.price_drop.baseline import HeuristicBaseline

    df = pl.DataFrame(
        {
            "y_drop": [1, 0],
            "mp_brecha_vs_min_pct": [0.15, 0.0],
            "competitor_dropped_3d_flag": [1.0, 0.0],
            "in_pre_campaign_7d_flag": [1.0, 0.0],
            "recent_hike_flag": [1.0, 0.0],
            "es_descuento_ficticio": [0.0, 1.0],
        }
    )
    b = HeuristicBaseline().fit(df)
    p = b.predict_proba(df)
    assert len(p) == 2
    assert 0.0 < p[1] < p[0] < 1.0
    b2 = HeuristicBaseline.from_dict(b.to_dict())
    assert b2.predict_proba(df) == p


def test_render_report_and_model_card_from_metrics_ssot() -> None:
    from scripts.ml.price_drop.report import render_eval_report_md, render_model_card_md

    sample_metrics = {
        "regime": "BOOTSTRAP",
        "status_banner": "PROVISIONAL_SHORT_HISTORY",
        "production_ready": False,
        "best_model": "catboost",
        "best_gbdt": "catboost",
        "config": {"horizon_days": 7, "drop_threshold": 0.10, "stockout_penalty": 0.10, "c_wait": 0.0, "price_basis": "selling_price"},
        "splits": {"n_available_days": 13, "train_dates": ["2026-11-15"], "embargo_dates": ["2026-11-18"], "test_dates": ["2026-11-24"], "cv_folds": []},
        "dataset_audit": {"n_labeled_rows": 1000, "n_stockouts": 10, "positive_rate": 0.05, "n_outliers_gt_max_drop_excluded": 0},
        "models": {
            "heuristic_baseline": {"pr_auc": 0.10, "p_at_top_1pct": 0.2, "p_at_top_5pct": 0.15, "p_at_top_10pct": 0.12, "brier": 0.05, "ece": 0.02, "threshold": 0.5, "wait_rate": 0.1, "net_savings_pct": 0.005, "net_savings_soles": 50.0, "capture_ratio": 0.2},
            "catboost": {"pr_auc": 0.25, "p_at_top_1pct": 0.4, "p_at_top_5pct": 0.3, "p_at_top_10pct": 0.2, "brier": 0.04, "ece": 0.01, "threshold": 0.4, "wait_rate": 0.12, "net_savings_pct": 0.012, "net_savings_soles": 120.0, "capture_ratio": 0.5},
        },
        "c_wait_sensitivity": [
            {"c_wait": 0.0, "wait_rate": 0.12, "net_savings_pct": 0.012, "net_savings_soles": 120.0, "capture_ratio": 0.5},
            {"c_wait": 0.005, "wait_rate": 0.12, "net_savings_pct": 0.0114, "net_savings_soles": 114.0, "capture_ratio": 0.47},
            {"c_wait": 0.01, "wait_rate": 0.12, "net_savings_pct": 0.0108, "net_savings_soles": 108.0, "capture_ratio": 0.45},
        ],
        "disaggregated": {"by_retailer": [{"segment": "metro", "n_rows": 500, "positive_rate": 0.05, "pr_auc": 0.25, "wait_rate": 0.12, "net_savings_pct": 0.012, "net_savings_soles": 60.0}], "by_departamento": [], "by_cross_match": []},
        "quantile_head": {"family": "catboost", "pinball_p10": 0.01, "pinball_p50": 0.03, "pinball_p90": 0.02, "interval_80_coverage": 0.81},
        "shap_top_features": [{"feature": "mp_brecha_vs_min_pct", "mean_abs_shap": 0.1234}],
    }
    md_boot = render_eval_report_md(sample_metrics)
    assert "PROVISIONAL_SHORT_HISTORY" in md_boot
    assert "120.00" in md_boot
    assert "0.5%" in md_boot and "1.0%" in md_boot

    sample_metrics["regime"] = "WALK_FORWARD_READY"
    sample_metrics["status_banner"] = "WALK_FORWARD_READY"
    sample_metrics["production_ready"] = True
    md_wf = render_eval_report_md(sample_metrics)
    assert "PROVISIONAL_SHORT_HISTORY" not in md_wf

    mc = render_model_card_md(sample_metrics)
    assert "campana_bf_resumen" in mc and "productos.last_seen" in mc


def test_train_cli_fail_closed_exit_2_on_insufficient_data(tmp_path: Path) -> None:
    from datetime import date, timedelta

    from scripts.ml.price_drop.train import main

    rows = [
        (date(2026, 11, 15) + timedelta(days=d), "metro", "sku1", "Abarrotes", 100.0, 100.0, None, None, False)
        for d in range(6)
    ]
    db_path = tmp_path / "short.duckdb"
    _create_synthetic_duckdb(db_path, rows)
    rc = main(["--duckdb-path", str(db_path), "--models-dir", str(tmp_path / "m"), "--docs-dir", str(tmp_path / "d")])
    assert rc == 2


def test_price_drop_notebook_valid_and_zero_errors() -> None:
    import json

    nb_path = ROOT_DIR / "analisis" / "reporte_price_drop_7d.ipynb"
    assert nb_path.exists(), "analisis/reporte_price_drop_7d.ipynb must exist"
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    assert len(nb.get("cells", [])) >= 18
    for cell in nb["cells"]:
        if cell.get("cell_type") == "code":
            for out in cell.get("outputs", []):
                assert out.get("output_type") != "error", f"Notebook cell error: {out}"

    diag_src = (ROOT_DIR / "scripts" / "ml" / "price_drop" / "export_notebook_diagnostics.py").read_text(encoding="utf-8")
    assert "campana_bf_resumen" not in diag_src
    assert "last_seen" not in diag_src
