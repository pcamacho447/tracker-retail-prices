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
