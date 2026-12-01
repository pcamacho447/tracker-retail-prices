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
