# 7-Day Price Drop Prediction ("Buy Now vs. Wait") Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a leakage-free, CPU-local 7-day price-drop prediction and "Buy Now vs. Wait" economic decision pipeline over `historial.duckdb` supporting 4 model families, a `p10/p50/p90` quantile head on the best GBDT, dual-regime temporal validation (`BOOTSTRAP` -> `WALK_FORWARD_READY`), SSOT reporting, and 2-layer CI-safe testing.

**Architecture:** DuckDB pushdown (`memory_limit='4GB'`) builds strictly causal `<= t` features and calendar-date-based 7-day targets into Polars `Float32` tables, separated cleanly into CI-safe core modules (stdlib + `duckdb` + `polars`, zero `numpy`/ML top-level imports) and lazy-imported ML trainers (`CatBoost`, `XGBoost hist`, `TensorFlow/Keras` causal `Conv1D`, `SHAP`). All reports and plots render solely from `metrics.json` (SSOT).

**Tech Stack:** Python 3.12, DuckDB 2.0, Polars 2.1, CatBoost 1.2, XGBoost 3.0, TensorFlow-CPU 2.19, SHAP 0.47, scikit-learn, Matplotlib, pytest, ruff, mypy.

**Spec:** `docs/superpowers/specs/2026-12-01-price-drop-7d-design.md`

## Global Constraints

- **PR 3 zero-conflict layout:** Place all code under `scripts/ml/price_drop/` using PEP 420. NEVER create `scripts/ml/__init__.py`.
- **Byte-identical compatibility files:** `pyproject.toml`, `ml/requirements.txt`, and the `models/` hunk in `.gitignore` MUST be byte-identical to commit `067df16`.
- **Makefile isolation:** Append a dedicated block at the end of `Makefile` with its own `.PHONY: price-drop-train price-drop-eval verify-price-drop-ml`; NEVER touch line 1 of `Makefile`.
- **Forbidden file edits:** NEVER modify `requirements.lock.txt`, `.github/workflows/ci.yml`, or `state/tottus_ean_cache.json`.
- **CI base-venv isolation:** `requirements.lock.txt` contains ONLY `duckdb`, `polars`, `pyarrow`, `pytest` (NO `numpy`, NO ML libraries). Core modules (`config.py`, `dataset.py`, `splits.py`, `simulator.py`, `metrics.py`, `baseline.py`, `report.py` text renderer) and `tests/test_price_drop_core.py` MUST NOT import `numpy` or any ML library at top-level. `tests/test_price_drop_ml.py` MUST NOT import ML libraries at top-level either (import inside test functions/fixtures and mark with `@pytest.mark.ml`).
- **Strict anti-leakage:** Target MUST be DATE-based (`b.dt > a.dt AND b.dt <= a.dt + INTERVAL H DAY`), NEVER `ROWS`/`LEAD`, NEVER use `list_price` in target, NEVER read `campana_bf_resumen` or `productos.last_seen`, ALWAYS enforce right-censoring (`dt <= max_dt - H`), retailer window coverage (`>= 3` capture days), outlier cap (`<= 0.85`), and strict embargo (`train_dt <= test_start - H`).
- **DB path precedence:** `--duckdb-path` > `RETAIL_DUCKDB_PATH` > `<repo>/data/historial.duckdb`.
- **Memory & CPU caps:** DuckDB `SET memory_limit='4GB'`, `Float32` numeric features, `--max-nn-rows 50000`, `--shap-sample 2000`.

## Review Focus

1. **Calendar gap vs row count (DATE-based windowing):** A drop occurring at `t + 8` calendar days when `t + 2..t + 3` are missing capture dates MUST yield `y_drop = 0` (pinned in Task 3).
2. **Future-mutation anti-leakage canary:** Mutating `precios` rows strictly after date `t0` (`dt > t0`) MUST NOT alter ANY feature at `dt <= t0`, including cross-retailer contagion and Conv1D sequence windows `[t-13d..t]` (pinned in Task 3 and Task 6).
3. **Embargo & right-censoring boundaries + fail-closed exit code 2:** Training dates MUST satisfy `max(train_dates) <= min(test_dates) - H`, labeled dates MUST satisfy `dt <= max_dt - H`, and `< 9` days (or empty embargo split) MUST return `INSUFFICIENT_DATA` and CLI exit code `2` (pinned in Task 2 and Task 7).
4. **Stockout & bullish false-positive accounting + `c_wait` sensitivity:** Waiting on a stockout (`obs_future_days == 0`) MUST incur `-(stockout_penalty + c_wait)`; waiting when price rises by deadline MUST record negative savings; increasing `c_wait` from `0.0%` -> `0.5%` -> `1.0%` MUST monotonically reduce (or equal) net savings when `wait_rate > 0` (pinned in Task 4).
5. **CI base-venv isolation & optional DuckDB views:** Core modules + `tests/test_price_drop_core.py` MUST pass under the base CI venv (without `numpy`/ML libs), and `build_dataset()` MUST succeed on minimal DuckDB tables lacking optional views while rejecting forbidden sources (pinned in Task 1 and Task 3).

---

## File Map

- Create: `pyproject.toml` (byte-identical to `067df16`)
- Create: `ml/requirements.txt` (byte-identical to `067df16`)
- Modify: `.gitignore` (byte-identical `models/` hunk from `067df16`)
- Modify: `Makefile` (append `price-drop-*` targets & `.PHONY` at EOF, leaving line 1 untouched)
- Create: `scripts/ml/price_drop/__init__.py`
- Create: `scripts/ml/price_drop/config.py`
- Create: `scripts/ml/price_drop/splits.py`
- Create: `scripts/ml/price_drop/dataset.py`
- Create: `scripts/ml/price_drop/simulator.py`
- Create: `scripts/ml/price_drop/metrics.py`
- Create: `scripts/ml/price_drop/baseline.py`
- Create: `scripts/ml/price_drop/models.py`
- Create: `scripts/ml/price_drop/conv1d.py`
- Create: `scripts/ml/price_drop/report.py`
- Create: `scripts/ml/price_drop/train.py`
- Create: `tests/test_price_drop_core.py`
- Create: `tests/test_price_drop_ml.py`
- Generate (Task 8): `docs/ml/price_drop/metrics.json`, `docs/ml/price_drop/eval_report.md`, `docs/ml/price_drop/model_card.md`, `docs/ml/price_drop/assets/*.png`

---

### Task 1: Compatibility Scaffolding & Pure-Python Config

**Files:**
- Create: `pyproject.toml`, `ml/requirements.txt`
- Modify: `.gitignore`, `Makefile` (append block at EOF only)
- Create: `scripts/ml/price_drop/__init__.py`, `scripts/ml/price_drop/config.py`
- Test: `tests/test_price_drop_core.py`

**Interfaces:**
- Produces in `scripts/ml/price_drop/config.py`:
  - `Regime(str, Enum)`: `INSUFFICIENT_DATA`, `BOOTSTRAP`, `WALK_FORWARD_READY`
  - `FORBIDDEN_SOURCES: tuple[str, ...] = ("campana_bf_resumen", "productos.last_seen")`
  - `PriceDropConfig` dataclass (`horizon_days=7`, `drop_threshold=0.10`, `max_valid_drop_pct=0.85`, `min_retailer_window_days=3`, `price_basis="selling_price"`, `stockout_penalty=0.10`, `c_wait=0.0`, `c_wait_sensitivity=(0.0, 0.005, 0.01)`, `min_bootstrap_days=9`, `min_wf_days=30`, `min_wf_folds=3`, `val_window_days=3`, `nn_seq_len=14`, `max_nn_rows=50000`, `nn_epochs=8`, `shap_sample=2000`, `seed=42`, `duckdb_memory_limit="4GB"`)
  - `resolve_duckdb_path(cli_path: str | None = None, repo_root: Path | None = None, env: Mapping[str, str] | None = None) -> Path`

- [ ] **Step 1: Write failing tests in `tests/test_price_drop_core.py`**
  - `test_resolve_duckdb_path_precedence(tmp_path)`: verifies CLI arg > `RETAIL_DUCKDB_PATH` > `<repo_root>/data/historial.duckdb`.
  - `test_pep420_no_scripts_ml_init_and_zero_ml_top_level_imports()`: asserts `(repo / "scripts/ml/__init__.py").exists() is False`, and parses AST of `scripts/ml/price_drop/config.py` ensuring zero top-level imports from `{"numpy", "pandas", "sklearn", "xgboost", "catboost", "tensorflow", "shap", "matplotlib"}`.
  - `test_pr3_compat_files_and_makefile_line1()`: asserts `pyproject.toml` and `ml/requirements.txt` exist with `ml` pytest marker, `.gitignore` contains `models/`, and `Makefile` line 1 is unchanged while EOF defines `.PHONY: price-drop-train price-drop-eval verify-price-drop-ml`.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `/home/balonzifer/projects/tracker_retail_prices/.venv/bin/pytest -q tests/test_price_drop_core.py`
  - Expected: FAIL (`ModuleNotFoundError` / missing files).
- [ ] **Step 3: Create compatibility files and `scripts/ml/price_drop/{__init__,config}.py`**
  - Copy `pyproject.toml` and `ml/requirements.txt` byte-identically from `git show 067df16:pyproject.toml` and `git show 067df16:ml/requirements.txt`.
  - Update `.gitignore` with the byte-identical `models/` hunk from `067df16:.gitignore`.
  - Append the `VENV_ML` + `.PHONY: price-drop-train price-drop-eval verify-price-drop-ml` + 3 target recipes to the end of `Makefile` (leaving line 1 untouched).
  - Implement `scripts/ml/price_drop/__init__.py` (docstring + `__version__ = "0.1.0"`) and `scripts/ml/price_drop/config.py`.
- [ ] **Step 4: Run tests to verify they pass**
  - Run: `/home/balonzifer/projects/tracker_retail_prices/.venv/bin/pytest -q tests/test_price_drop_core.py`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add pyproject.toml ml/requirements.txt .gitignore Makefile scripts/ml/price_drop/__init__.py scripts/ml/price_drop/config.py tests/test_price_drop_core.py`
  - `git commit -m "chore(price-drop): add PR3-compatible scaffolding and pure-Python config"`

---

### Task 2: Temporal State Machine & Embargo Planner

**Files:**
- Create: `scripts/ml/price_drop/splits.py`
- Modify: `tests/test_price_drop_core.py`

**Interfaces:**
- Consumes: `Regime`, `PriceDropConfig` from `scripts.ml.price_drop.config`
- Produces in `scripts/ml/price_drop/splits.py`:
  - `FoldSpec` dataclass (`fold_id: int`, `train_dates: tuple[date, ...]`, `embargo_dates: tuple[date, ...]`, `val_dates: tuple[date, ...]`)
  - `SplitPlan` dataclass (`regime: Regime`, `status_banner: str`, `n_available_days: int`, `max_dt: date | None`, `right_censor_cutoff: date | None`, `folds: tuple[FoldSpec, ...]`, `train_dates: tuple[date, ...]`, `inner_train_dates: tuple[date, ...]`, `inner_cal_dates: tuple[date, ...]`, `embargo_dates: tuple[date, ...]`, `test_dates: tuple[date, ...]`, `reason: str`)
  - `plan_temporal_splits(available_dates: Sequence[date], cfg: PriceDropConfig) -> SplitPlan`
  - `assert_no_embargo_violation(train_dates: Sequence[date], eval_dates: Sequence[date], horizon_days: int) -> None`

- [ ] **Step 1: Write failing tests in `tests/test_price_drop_core.py`**
  - `test_splits_insufficient_data_below_9_days()`: 8 dates -> `Regime.INSUFFICIENT_DATA`, `reason` non-empty.
  - `test_splits_bootstrap_exact_real_13_day_calendar()`: exact 13 dates `Nov 15..18, 21..22, 24..27, 29..Dec 01` -> `Regime.BOOTSTRAP`, `status_banner == "PROVISIONAL_SHORT_HISTORY"`, `train_dates == (Nov 15, Nov 16, Nov 17)`, `embargo_dates == (Nov 18, Nov 21, Nov 22)`, `test_dates == (Nov 24,)`, `inner_train_dates == (Nov 15, Nov 16)`, `inner_cal_dates == (Nov 17,)`, and `max(train_dates) <= min(test_dates) - timedelta(days=7)`.
  - `test_splits_walk_forward_ready_35_days_with_gaps()`: 35 calendar days with periodic 1-2 day gaps -> `Regime.WALK_FORWARD_READY`, `len(plan.folds) >= 3`, every fold and final holdout satisfies `max(train) <= min(eval) - timedelta(days=7)` and `max(eval) <= max_dt - timedelta(days=7)` and all CV `val_dates < min(test_dates) - timedelta(days=7)` (or `val_dates` strictly precede holdout embargo).
  - `test_assert_no_embargo_violation_raises_on_overlap()`: `train=[Nov 18]`, `eval=[Nov 24]`, `horizon_days=7` raises `ValueError`.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `/home/balonzifer/projects/tracker_retail_prices/.venv/bin/pytest -q tests/test_price_drop_core.py -k splits`
  - Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `scripts/ml/price_drop/splits.py`**
  - Implement deduplication/sorting of dates, `right_censor_cutoff = max_dt - timedelta(days=cfg.horizon_days)`, `labelable = [d for d in dates if d <= right_censor_cutoff]`.
  - In `WALK_FORWARD_READY` (`len(dates) >= cfg.min_wf_days`): reserve final `cfg.val_window_days` of `labelable` as untouched `test_dates`; let `pre_holdout = [d for d in labelable if d <= min(test_dates) - timedelta(days=H)]`. Build `>= cfg.min_wf_folds` expanding folds backwards or forwards inside `pre_holdout`, each with `val_dates` of up to `cfg.val_window_days`, strict embargo `train_d <= min(val_dates) - H`, and `len(train_dates) >= 5`. If fewer than `cfg.min_wf_folds` valid folds can be formed, gracefully fall back to `BOOTSTRAP`.
  - In `BOOTSTRAP`: pick `test_dates` (`[labelable[-1]]` if `len(labelable) <= 10`, else last `min(cfg.val_window_days, ...)` keeping `train_dates` non-empty); `train_dates = [d for d in labelable if d <= min(test_dates) - H]`; `embargo_dates = [d for d in labelable if min(test_dates) - H < d < min(test_dates)]`. If `not train_dates or not test_dates`: return `INSUFFICIENT_DATA`.
- [ ] **Step 4: Run tests to verify they pass**
  - Run: `/home/balonzifer/projects/tracker_retail_prices/.venv/bin/pytest -q tests/test_price_drop_core.py -k splits`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add scripts/ml/price_drop/splits.py tests/test_price_drop_core.py`
  - `git commit -m "feat(price-drop): add dual-regime temporal state machine and H=7d embargo planner"`

---

### Task 3: Causal DuckDB Feature & Target Pipeline

**Files:**
- Create: `scripts/ml/price_drop/dataset.py`
- Modify: `tests/test_price_drop_core.py`

**Interfaces:**
- Consumes: `PriceDropConfig`, `FORBIDDEN_SOURCES` from `scripts.ml.price_drop.config`
- Produces in `scripts/ml/price_drop/dataset.py`:
  - `NUMERIC_FEATURES: tuple[str, ...]` (exact ordered list of all numeric `Float32` causal features)
  - `CATEGORICAL_FEATURES: tuple[str, ...] = ("retailer", "departamento_norm")`
  - `load_campaigns_calendar(config_path: Path) -> list[dict[str, Any]]`
  - `compute_calendar_features(dates: Sequence[date], campaigns: list[dict[str, Any]]) -> pl.DataFrame`
  - `inspect_history_dates(con: duckdb.DuckDBPyConnection) -> list[date]`
  - `build_dataset(con: duckdb.DuckDBPyConnection, cfg: PriceDropConfig, campaigns_path: Path) -> tuple[pl.DataFrame, dict[str, Any]]`
    - Returns `(df, audit_meta)` where `df` is a Polars DataFrame containing keys (`dt`, `retailer`, `sku_id`, `departamento_norm`, `target_price`), targets (`y_drop`, `y_drop_pct_clipped`, `raw_drop_pct`, `is_stockout_7d`, `obs_future_days`, `min_p_fut`, `last_p_fut`, `first_trigger_p_fut`, `first_trigger_days_to_drop`, `retailer_future_capture_days`), and all `NUMERIC_FEATURES` cast to `pl.Float32`.
    - `audit_meta` records `n_raw_own_channel`, `n_right_censored_excluded`, `n_low_retailer_coverage_excluded`, `n_outliers_gt_max_drop_excluded`, `n_labeled_rows`, `n_stockouts`, `positive_rate`, `optional_views_present`, `forbidden_sources_checked`.

- [ ] **Step 1: Write failing tests in `tests/test_price_drop_core.py`**
  - Helper `_create_synthetic_duckdb(path, ...)` creating a minimal in-memory or `tmp_path` DuckDB with `precios` (own-channel + marketplace rows, gaps, stockouts, outliers >85%, card_price/promos, optional views).
  - `test_dataset_date_based_target_with_gaps_and_outliers()`:
    - Verifies marketplace rows (`es_marketplace=true`) are excluded.
    - Verifies a drop of 15% on `t + 8d` (even when `t + 2..t + 3` are missing gaps) gives `y_drop == 0`, while a drop of 15% on `t + 7d` gives `y_drop == 1`.
    - Verifies a drop of 90% (`> 0.85`) is excluded and counted in `audit_meta["n_outliers_gt_max_drop_excluded"]`.
    - Verifies `list_price` alone never triggers `y_drop == 1` when `selling_price` is flat.
    - Verifies stockout (`obs_future_days == 0` when retailer has `>= 3` capture days in window) keeps row with `is_stockout_7d == True` and `y_drop == 0`.
    - Verifies right-censored dates (`dt > max_dt - 7d`) and retailer windows with `< 3` capture days are excluded.
    - Verifies `price_basis="effective_all_in"` switches `target_price` to `min(selling_price, card_price_valid, precio_efectivo_promo_valid)`.
  - `test_dataset_anti_leakage_future_mutation_canary()`:
    - Builds `df_a` on DB A, then mutates `selling_price`, `card_price`, `list_price` for ALL rows with `dt > t0` in DB B and builds `df_b`.
    - Asserts ALL `NUMERIC_FEATURES` and `CATEGORICAL_FEATURES` at `dt <= t0` are **bit-for-bit identical** between `df_a` and `df_b`.
  - `test_dataset_sql_forbids_leakage_sources_and_handles_minimal_views()`:
    - Inspects module source / SQL builders to assert `"campana_bf_resumen"` and `"last_seen"` never appear in any query.
    - Verifies `build_dataset()` succeeds when ONLY `precios` table exists (optional views absent) and sets `has_mismo_producto == 0`, `has_equivalentes == 0`.
  - `test_calendar_features_deterministic_from_campanas_json()`:
    - Checks `2026-11-24` (`in_pre_campaign_7d_flag == 1`, `days_to_next_campaign_start == 3`, `campaign_phase_code == "PRE_BF"`), `2026-11-27` (`in_campaign_flag == 1`, `campaign_phase_code == "BLACK_FRIDAY"`), `2026-11-30` (`campaign_phase_code == "CYBER"`).
- [ ] **Step 2: Run tests to verify they fail**
  - Run: `/home/balonzifer/projects/tracker_retail_prices/.venv/bin/pytest -q tests/test_price_drop_core.py -k "dataset or calendar"`
  - Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `scripts/ml/price_drop/dataset.py`**
  - Configure `SET memory_limit='{cfg.duckdb_memory_limit}'` on read queries (safe if connection allows it).
  - Detect available tables/views via `SHOW TABLES` and columns via `DESCRIBE precios`.
  - Use strictly calendar `RANGE BETWEEN INTERVAL N DAY PRECEDING AND ...` SQL window functions and explicit `b.dt > a.dt AND b.dt <= a.dt + INTERVAL H DAY` joins in DuckDB.
  - Compute lagged cross-retailer contagion (`[t-3d, t]`) strictly over `s <= t` using `bridge_sku_trade_item` (excluding the SKU's own retailer).
  - Compute causal momentum (`dept_drop_rate_past_3d`, `retailer_drop_rate_past_3d`) strictly from observed price changes at `s <= t` vs prior days `< s`.
  - Join deterministic calendar features computed from `config/analisis/campanas.json`.
  - Cast all `NUMERIC_FEATURES` to `pl.Float32` and fill structural missing flags (`has_*`) cleanly.
- [ ] **Step 4: Run tests to verify they pass**
  - Run: `/home/balonzifer/projects/tracker_retail_prices/.venv/bin/pytest -q tests/test_price_drop_core.py -k "dataset or calendar"`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add scripts/ml/price_drop/dataset.py tests/test_price_drop_core.py`
  - `git commit -m "feat(price-drop): add causal DuckDB feature and DATE-based target pipeline"`

---

### Task 4: Economic Simulator ("Buy Now vs. Wait"), Core Metrics & Heuristic Baseline

**Files:**
- Create: `scripts/ml/price_drop/simulator.py`, `scripts/ml/price_drop/metrics.py`, `scripts/ml/price_drop/baseline.py`
- Modify: `tests/test_price_drop_core.py`

**Interfaces:**
- Consumes: `PriceDropConfig` from `scripts.ml.price_drop.config`
- Produces in `scripts/ml/price_drop/simulator.py` (stdlib + `polars` ONLY, zero `numpy`):
  - `SimulationResult` dataclass (`threshold`, `c_wait`, `stockout_penalty`, `n_total`, `n_wait`, `wait_rate`, `n_trigger_hits`, `n_deadline_fallbacks`, `n_price_increases_on_wait`, `n_stockouts_on_wait`, `gross_savings_pct`, `net_savings_pct`, `net_savings_on_wait_pct`, `net_savings_soles`, `oracle_savings_pct`, `capture_ratio`)
  - `simulate_policy(df: pl.DataFrame, probs: Sequence[float], threshold: float, stockout_penalty: float = 0.10, c_wait: float = 0.0) -> SimulationResult`
  - `optimize_threshold(df_cal: pl.DataFrame, probs_cal: Sequence[float], stockout_penalty: float = 0.10, c_wait: float = 0.0, min_wait_rate: float = 0.005) -> tuple[float, SimulationResult]`
  - `simulate_sensitivity_grid(df: pl.DataFrame, probs: Sequence[float], threshold: float, stockout_penalty: float = 0.10, c_wait_grid: Sequence[float] = (0.0, 0.005, 0.01)) -> list[dict[str, Any]]`
- Produces in `scripts/ml/price_drop/metrics.py` (stdlib + `polars` ONLY, zero `numpy`):
  - `average_precision(y_true: Sequence[int], y_prob: Sequence[float]) -> float`
  - `precision_at_top_k(y_true: Sequence[int], y_prob: Sequence[float], fracs: Sequence[float] = (0.01, 0.05, 0.10)) -> dict[str, float]`
  - `brier_score(y_true: Sequence[int], y_prob: Sequence[float]) -> float`
  - `expected_calibration_error(y_true: Sequence[int], y_prob: Sequence[float], n_bins: int = 10) -> float`
  - `pinball_loss(y_true: Sequence[float], y_pred: Sequence[float], quantile: float) -> float`
  - `quantile_metrics(y_true: Sequence[float], p10: Sequence[float], p50: Sequence[float], p90: Sequence[float]) -> dict[str, float]`
  - `evaluate_disaggregated(df: pl.DataFrame, probs: Sequence[float], threshold: float, cfg: PriceDropConfig) -> dict[str, list[dict[str, Any]]]` (keys: `"by_retailer"`, `"by_departamento"`, `"by_cross_match"`)
- Produces in `scripts/ml/price_drop/baseline.py` (stdlib + `polars` ONLY, zero `numpy`):
  - `HeuristicBaseline`: `.fit(df_train: pl.DataFrame) -> HeuristicBaseline`, `.predict_proba(df: pl.DataFrame) -> list[float]`, `.to_dict() -> dict`, `@classmethod from_dict(data: dict) -> HeuristicBaseline`

- [ ] **Step 1: Write failing tests in `tests/test_price_drop_core.py`**
  - `test_simulator_trigger_deadline_hike_and_stockout()`: 4 hand-calculated rows (Row 0: trigger hit 20% -> `+0.20`; Row 1: deadline drop 5% -> `+0.05`; Row 2: deadline hike +8% -> `-0.08`, `n_price_increases_on_wait == 1`; Row 3: stockout -> `-0.10`, `n_stockouts_on_wait == 1`), asserts exact `net_savings_pct`, `net_savings_soles`, counts, and `oracle_savings_pct`.
  - `test_simulator_c_wait_sensitivity_monotonic()`: verifies `c_wait_grid=(0.0, 0.005, 0.01)` produces 3 entries with strictly decreasing `net_savings_pct` when `wait_rate > 0`.
  - `test_core_metrics_pr_auc_ece_and_pinball()`: verifies exact `average_precision`, `precision_at_top_k`, `brier_score`, `expected_calibration_error`, `pinball_loss`, `quantile_metrics` (`interval_80_coverage`), and `evaluate_disaggregated` slicing by `retailer`, `departamento`, and `cross_match`.
  - `test_heuristic_baseline_deterministic_and_bounds()`: verifies probabilities strictly in `(0, 1)`, higher scores for SKUs with competitor undercut + pre-campaign + recent hike, and round-trip `to_dict`/`from_dict`.
  - Extend `test_pep420_no_scripts_ml_init_and_zero_ml_top_level_imports()` to scan `splits.py`, `dataset.py`, `simulator.py`, `metrics.py`, `baseline.py`.
- [ ] **Step 2: Run tests to verify they fail**
  - Run: `/home/balonzifer/projects/tracker_retail_prices/.venv/bin/pytest -q tests/test_price_drop_core.py`
  - Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `simulator.py`, `metrics.py`, and `baseline.py`**
  - Pure Python + Polars arithmetic (no `numpy`), deterministic tie-breaking, safe division guards (`0.0` when `n_wait == 0` or `n_pos == 0`).
- [ ] **Step 4: Run tests to verify they pass**
  - Run: `/home/balonzifer/projects/tracker_retail_prices/.venv/bin/pytest -q tests/test_price_drop_core.py`
  - Expected: PASS in base CI venv!
- [ ] **Step 5: Commit**
  - `git add scripts/ml/price_drop/simulator.py scripts/ml/price_drop/metrics.py scripts/ml/price_drop/baseline.py tests/test_price_drop_core.py`
  - `git commit -m "feat(price-drop): add Trigger-or-Deadline economic simulator, core metrics, and heuristic baseline"`

---

### Task 5: GBDT Models (CatBoost + XGBoost hist), Temporal Calibration, Quantile Head & SHAP

**Files:**
- Create: `scripts/ml/price_drop/models.py`
- Create: `tests/test_price_drop_ml.py`

**Interfaces:**
- Consumes: `NUMERIC_FEATURES`, `CATEGORICAL_FEATURES` from `scripts.ml.price_drop.dataset`, `PriceDropConfig` from `scripts.ml.price_drop.config`
- Produces in `scripts/ml/price_drop/models.py` (lazy ML imports inside functions/classes):
  - `CategoricalEncoder`: `.fit(df_train)`, `.transform(df) -> dict[str, Any]` (maps unseen holdout categories to `"__UNKNOWN__"`; strictly train-only)
  - `TrainedGBDT` dataclass (`name: str`, `model: Any`, `encoder: CategoricalEncoder`, `calibrator: Any | None`, `feature_names: tuple[str, ...]`)
  - `train_catboost(df_train, df_val, cfg) -> TrainedGBDT`
  - `train_xgboost(df_train, df_val, cfg) -> TrainedGBDT`
  - `predict_gbdt(trained: TrainedGBDT, df: pl.DataFrame) -> np.ndarray` (float32 probabilities in `[0, 1]`)
  - `fit_temporal_calibrator(oof_probs: np.ndarray, oof_y: np.ndarray) -> Any` (sigmoid logistic calibrator fit ONLY on OOF predictions in `WALK_FORWARD_READY`)
  - `train_quantile_head(best_gbdt_name: str, df_train: pl.DataFrame, df_val: pl.DataFrame | None, cfg: PriceDropConfig) -> dict[str, Any]` (trains `p10/p50/p90` on `obs_future_days > 0` rows predicting `y_drop_pct_clipped`)
  - `predict_quantiles(q_bundle: dict[str, Any], df: pl.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]` (enforces monotonic `p10 <= p50 <= p90` via `np.sort`)
  - `compute_shap_importance(trained: TrainedGBDT, df_eval: pl.DataFrame, max_samples: int = 2000, seed: int = 42) -> list[dict[str, Any]]` (top-15 `{feature, mean_abs_shap}`)
  - `save_gbdt_artifacts(...)` / `load_gbdt_artifacts(...)`

- [ ] **Step 1: Write failing `@pytest.mark.ml` tests in `tests/test_price_drop_ml.py`**
  - NO top-level ML imports in `tests/test_price_drop_ml.py` (only `pytest`, stdlib, `duckdb`, `polars`; import `numpy` and `scripts.ml.price_drop.models` inside tests).
  - `test_catboost_and_xgboost_train_predict_unseen_categories()`: builds small synthetic dataset, adds an unseen `departamento_norm` in eval set, verifies both models output finite probabilities in `[0, 1]` and beat random AP.
  - `test_quantile_head_monotonic_and_pinball()`: trains quantile head for both `"catboost"` and `"xgboost"` modes, verifies `p10 <= p50 <= p90` everywhere and finite Pinball Loss.
  - `test_shap_tree_explainer_top_features()`: verifies `compute_shap_importance` returns non-empty list of `{feature, mean_abs_shap}` with non-negative values and respects `max_samples`.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `~/.local/share/venvs/retail-ml/bin/pytest -m ml -q tests/test_price_drop_ml.py`
  - Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `scripts/ml/price_drop/models.py`**
  - Keep all numeric matrices `np.float32`; set `CatBoostClassifier` (`auto_class_weights="Balanced"`, `thread_count=4`) and `XGBClassifier` (`tree_method="hist"`, `enable_categorical=True`, `n_jobs=4`); use `MultiQuantile:alpha=0.1,0.5,0.9` for CatBoost and vector `quantile_alpha` (`reg:quantileerror`) for XGBoost; sort quantiles along axis 1 to guarantee zero quantile crossing.
- [ ] **Step 4: Run tests to verify they pass**
  - Run: `~/.local/share/venvs/retail-ml/bin/pytest -m ml -q tests/test_price_drop_ml.py`
  - Expected: PASS.
  - Also verify base CI still skips `@pytest.mark.ml` cleanly: `/home/balonzifer/projects/tracker_retail_prices/.venv/bin/pytest -q tests/test_price_drop_ml.py` (0 failed, deselected).
- [ ] **Step 5: Commit**
  - `git add scripts/ml/price_drop/models.py tests/test_price_drop_ml.py`
  - `git commit -m "feat(price-drop): add CatBoost, XGBoost hist, quantile head, and SHAP explainer"`

---

### Task 6: Lightweight Causal Conv1D (TensorFlow/Keras) with `is_observed` Gap Mask

**Files:**
- Create: `scripts/ml/price_drop/conv1d.py`
- Modify: `tests/test_price_drop_ml.py`

**Interfaces:**
- Consumes: `NUMERIC_FEATURES` from `scripts.ml.price_drop.dataset`, `PriceDropConfig` from `scripts.ml.price_drop.config`
- Produces in `scripts/ml/price_drop/conv1d.py` (lazy `tensorflow` / `numpy` imports):
  - `SEQ_CHANNELS: tuple[str, ...] = ("is_observed", "rel_price_norm", "has_promo", "has_card", "mp_gap_clipped", "in_campaign")`
  - `build_causal_sequence_tensor(raw_history_df: pl.DataFrame, target_keys_df: pl.DataFrame, seq_len: int = 14) -> np.ndarray` (returns `float32` array `(N, seq_len, 6)`, strictly using dates in `[dt - (seq_len - 1), dt]` with `is_observed = 0.0` on missing calendar days)
  - `TrainedConv1D` dataclass (`model: Any`, `scaler_mean: np.ndarray`, `scaler_std: np.ndarray`, `retailer_vocab: tuple[str, ...]`, `seq_len: int`, `feature_names: tuple[str, ...]`)
  - `train_conv1d(raw_history_df, df_train, df_val, cfg) -> TrainedConv1D` (applies stratified `--max-nn-rows` cap on `df_train`, fits `scaler_mean`/`scaler_std` ONLY on `df_train`)
  - `predict_conv1d(trained: TrainedConv1D, raw_history_df: pl.DataFrame, df: pl.DataFrame) -> np.ndarray`
  - `save_conv1d(trained: TrainedConv1D, out_dir: Path) -> None` / `load_conv1d(out_dir: Path) -> TrainedConv1D`

- [ ] **Step 1: Write failing `@pytest.mark.ml` tests in `tests/test_price_drop_ml.py`**
  - `test_conv1d_sequence_mask_and_future_anti_leakage()`:
    - Verifies missing calendar days inside `[t-13..t]` produce `is_observed == 0.0` and `rel_price_norm == 0.0` while observed days produce `is_observed == 1.0`.
    - Mutates `raw_history_df` strictly for `dt > t0` and asserts `build_causal_sequence_tensor` at `dt <= t0` is bit-identical.
  - `test_conv1d_train_predict_and_max_nn_rows_cap()`:
    - Trains with `nn_epochs=2`, `max_nn_rows=100`, verifies finite probabilities in `[0, 1]`, save/load round-trip produces matching predictions within `1e-5`.
- [ ] **Step 2: Run tests to verify they fail**
  - Run: `~/.local/share/venvs/retail-ml/bin/pytest -m ml -q tests/test_price_drop_ml.py -k conv1d`
  - Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `scripts/ml/price_drop/conv1d.py`**
  - Build sequence tensor efficiently using vectorized/indexed Polars/NumPy lookup keyed by `(retailer, sku_id)` -> `(ordinal_day, price, ...)` so `N=50k` rows builds in <2s and <300MB RAM.
  - Implement 2-layer causal `Conv1D` + tabular branch in `tf.keras`, `class_weight` balancing, `EarlyStopping(patience=2, restore_best_weights=True)`, deterministic seeds.
- [ ] **Step 4: Run tests to verify they pass**
  - Run: `~/.local/share/venvs/retail-ml/bin/pytest -m ml -q tests/test_price_drop_ml.py -k conv1d`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add scripts/ml/price_drop/conv1d.py tests/test_price_drop_ml.py`
  - `git commit -m "feat(price-drop): add causal Conv1D with is_observed calendar gap mask"`

---

### Task 7: SSOT Report/Plot Renderer & CLI Orchestrator (`train.py`)

**Files:**
- Create: `scripts/ml/price_drop/report.py`, `scripts/ml/price_drop/train.py`
- Modify: `tests/test_price_drop_core.py`, `tests/test_price_drop_ml.py`

**Interfaces:**
- Consumes: all prior modules (`config`, `splits`, `dataset`, `simulator`, `metrics`, `baseline`, `models`, `conv1d`)
- Produces in `scripts/ml/price_drop/report.py`:
  - `render_eval_report_md(metrics: dict[str, Any]) -> str` (pure Python, zero `numpy`/ML imports! Renders STRICTLY from `metrics` dict — includes `PROVISIONAL_SHORT_HISTORY` alert banner when `regime == "BOOTSTRAP"`, 4-family comparison table, economic simulator summary, `c_wait` sensitivity mini-table `{0%, 0.5%, 1.0%}`, disaggregated tables by `retailer`, `departamento`, and cross-retailer match, quantile head table, SHAP top-15 table, and relative links to the 4 PNGs).
  - `render_model_card_md(metrics: dict[str, Any]) -> str` (pure Python, zero `numpy`/ML imports! Documents intended use, causal guarantees, forbidden sources, regime/readiness status, promotion criteria to `WALK_FORWARD_READY`).
  - `generate_diagnostic_plots(plot_payload: dict[str, Any], assets_dir: Path) -> list[Path]` (lazy `matplotlib` with `Agg` backend; generates `pr_curves.png`, `calibration_curves.png`, `simulator_savings.png`, `shap_top_features.png`).
- Produces in `scripts/ml/price_drop/train.py`:
  - `build_arg_parser() -> argparse.ArgumentParser`
  - `run_pipeline(args: argparse.Namespace) -> int` (returns `0` on `BOOTSTRAP`/`WALK_FORWARD_READY`, `2` on `INSUFFICIENT_DATA`)
  - `main(argv: list[str] | None = None) -> int` (`if __name__ == "__main__": sys.exit(main())`)

- [ ] **Step 1: Write failing tests**
  - In `tests/test_price_drop_core.py` (CI-safe, no ML libs):
    - `test_render_report_and_model_card_from_metrics_ssot()`: passes a synthetic `metrics` dict (both `BOOTSTRAP` and `WALK_FORWARD_READY`), verifies `PROVISIONAL_SHORT_HISTORY` banner appears in `BOOTSTRAP` and NOT in `WALK_FORWARD_READY`, verifies exact numbers from `metrics.json` appear in markdown, verifies `c_wait` sensitivity mini-table (`0.0%`, `0.5%`, `1.0%`) and disaggregated sections are rendered.
    - `test_train_cli_fail_closed_exit_2_on_insufficient_data(tmp_path)`: runs `train.main(["--duckdb-path", ...])` on a 6-day DuckDB (pure DuckDB check before any ML imports!), asserts return code `== 2`.
  - In `tests/test_price_drop_ml.py` (`@pytest.mark.ml`):
    - `test_end_to_end_bootstrap_regime_and_eval_only(tmp_path)`: creates synthetic 13-day DuckDB with gaps mimicking real calendar (`Nov 15..Dec 01`), runs `train.main(...)`, asserts exit code `0`, `metrics.json` has `regime == "BOOTSTRAP"`, `production_ready is False`, all 4 model families + `quantile_head` + `c_wait_sensitivity` + `disaggregated` + `shap_top_features` present, `eval_report.md`, `model_card.md`, and 4 PNGs created, and `--eval-only` succeeds with exit code `0`.
    - `test_end_to_end_walk_forward_ready_regime(tmp_path)`: creates synthetic 36-day DuckDB with learnable drop pattern, runs `train.main(...)`, asserts exit code `0`, `metrics.json` has `regime == "WALK_FORWARD_READY"`, `len(cv_folds) >= 3`, temporal calibration applied, and `production_ready` boolean evaluated against baseline criterion.
- [ ] **Step 2: Run tests to verify they fail**
  - Run: `/home/balonzifer/projects/tracker_retail_prices/.venv/bin/pytest -q tests/test_price_drop_core.py -k "ssot or exit_2"`
  - Run: `~/.local/share/venvs/retail-ml/bin/pytest -m ml -q tests/test_price_drop_ml.py -k "end_to_end"`
  - Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `scripts/ml/price_drop/report.py` and `scripts/ml/price_drop/train.py`**
  - In `train.py`: check `plan_temporal_splits` BEFORE importing any heavy ML module so `INSUFFICIENT_DATA` fails closed (exit code `2`) instantly even in minimal environments!
  - Implement strict model selection on inner calibration (`BOOTSTRAP`) or OOF CV (`WALK_FORWARD_READY`), NEVER on holdout.
  - Select `best_gbdt` between `catboost` and `xgboost` strictly on calibration/OOF PR-AUC, fit quantile head (`p10/p50/p90`) + SHAP on `best_gbdt`.
  - Write `models/price_drop/bundle.json` + serialized models, `docs/ml/price_drop/metrics.json` (SSOT), `eval_report.md`, `model_card.md`, and 4 PNGs.
  - `--eval-only`: reloads saved `bundle.json` + models, re-evaluates on current DuckDB holdout (or re-renders SSOT docs/PNGs), writes outputs without retraining.
- [ ] **Step 4: Run tests to verify they pass**
  - Run: `/home/balonzifer/projects/tracker_retail_prices/.venv/bin/pytest -q tests/test_price_drop_core.py`
  - Run: `~/.local/share/venvs/retail-ml/bin/pytest -m ml -q tests/test_price_drop_ml.py`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add scripts/ml/price_drop/report.py scripts/ml/price_drop/train.py tests/test_price_drop_core.py tests/test_price_drop_ml.py`
  - `git commit -m "feat(price-drop): add SSOT report renderer, diagnostic plots, and dual-regime CLI"`

---

### Task 8: Real-Data Benchmark Execution, Quality Gates & Verification

**Files:**
- Generate: `docs/ml/price_drop/metrics.json`, `docs/ml/price_drop/eval_report.md`, `docs/ml/price_drop/model_card.md`, `docs/ml/price_drop/assets/pr_curves.png`, `docs/ml/price_drop/assets/calibration_curves.png`, `docs/ml/price_drop/assets/simulator_savings.png`, `docs/ml/price_drop/assets/shap_top_features.png`

- [ ] **Step 1: Run full training pipeline on real `historial.duckdb` (`BOOTSTRAP` regime)**
  - Run: `RETAIL_DUCKDB_PATH=/home/balonzifer/projects/tracker_retail_prices/data/historial.duckdb make price-drop-train`
  - Expected: exits `0`, prints `regime=BOOTSTRAP`, `production_ready=False`, `status_banner=PROVISIONAL_SHORT_HISTORY`, trains on `Nov 15-17`, purges `Nov 18-22`, evaluates on `Nov 24`, writes all SSOT artifacts under `docs/ml/price_drop/` and models under `models/price_drop/`.
- [ ] **Step 2: Verify `--eval-only` reproducibility**
  - Run: `RETAIL_DUCKDB_PATH=/home/balonzifer/projects/tracker_retail_prices/data/historial.duckdb make price-drop-eval`
  - Expected: exits `0` and preserves consistent `metrics.json` metrics on holdout.
- [ ] **Step 3: Run full 2-layer test suite + linters + type checks + PR 3 merge-safety check**
  - Base CI suite (without ML deps): `/home/balonzifer/projects/tracker_retail_prices/.venv/bin/pytest -q`
  - ML suite: `make verify-price-drop-ml`
  - Lint & types: `~/.local/share/venvs/retail-ml/bin/ruff check scripts/ml/price_drop tests/test_price_drop_core.py tests/test_price_drop_ml.py`
  - Type check: `~/.local/share/venvs/retail-ml/bin/mypy scripts/ml/price_drop`
  - PR 3 compatibility checks: verify `scripts/ml/__init__.py` does NOT exist, `requirements.lock.txt`, `.github/workflows/ci.yml`, `state/tottus_ean_cache.json` are untouched, and `pyproject.toml` & `ml/requirements.txt` are byte-identical to `067df16`.
- [ ] **Step 4: Commit generated SSOT benchmark docs & plots**
  - Verify `models/` is ignored by `.gitignore` (`git status` must NOT show `models/`).
  - `git add docs/ml/price_drop/`
  - `git commit -m "docs(price-drop): add BOOTSTRAP real-data benchmark, model card, and diagnostic plots"`
