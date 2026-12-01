# Entity Resolution v2 (ML Pipeline) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a reproducible, leakage-free, CPU-only Entity Resolution v2 ML pipeline (`XGBoost`, `CatBoost`, and `TensorFlow/Keras` Siamese Text Encoder with OOF stacking) benchmarked against `Fellegi-Sunter v1` (`AUC = 0.9833` in Z3–Z6) and pluggably integrated into `scripts/matching/probabilistico.py` while keeping `requirements.lock.txt` and base CI completely untouched.

**Architecture:** Separate pure-Python feature extraction and anti-leakage verification (`scripts/ml/features.py`, zero ML dependencies) from heavy ML training/inference (`scripts/ml/siamese_encoder.py`, `scripts/ml/train_matcher.py`, `scripts/ml/scorer.py`) running in an isolated `VENV_ML` managed via `Makefile`. Keep `N3` auto-approval OFF in `scripts/matching/probabilistico.py` and load ML scorers via lazy import only when `--scorer != fs`.

**Tech Stack:** Python 3.12 (`uv` venvs), `xgboost`, `catboost`, `tensorflow-cpu` (fallback `tensorflow`), `scikit-learn`, `shap`, `matplotlib`, `numpy`, `pandas`, `pytest`, `ruff`, `mypy`.

**Spec:** [docs/superpowers/specs/2026-12-01-entity-resolution-ml-v2-design.md](../specs/2026-12-01-entity-resolution-ml-v2-design.md)

## Global Constraints

- Worktree: `/home/balonzifer/.herdr/worktrees/tracker_retail_prices/worktree-quiet-meadow-fded`.
- Never modify `requirements.lock.txt`, `.github/workflows/ci.yml`, or `state/tottus_ean_cache.json`.
- Fixed seed `42` across `random`, `numpy`, `tensorflow`, `xgboost`, `catboost`, and `StratifiedKFold`.
- `N3` auto-approval MUST remain OFF (`n3_auto_enabled = False`) in `probabilistico.py`; ML scorers only rank/prioritize human review queue `H`.
- Zero data leakage: 0 overlapping pairs across `entrenamiento`/`calibracion`/`test`, exclude `rep_of` and `UNCERTAIN`, forbid `gtin`/`comparte_codigo`/`codigos_distintos` from feature matrix `X`, fit `TextVectorization`/Siamese/calibrators strictly inside their respective fold/split, run Error Analysis Top-15 strictly on `calibracion`, evaluate `test` once with zero tuning.
- `make verify` runs with core `.venv` (no ML libraries) and must always pass; `make verify-ml` runs `@pytest.mark.ml` in `VENV_ML`.
- `ruff check` and `mypy` run on new/modified files (`scripts/ml/`, `scripts/matching/probabilistico.py`, `tests/test_ml_*.py`).

## Review Focus

- **Silent leakage via swapped pair order `(a, b)` vs `(b, a)`**: `assert_no_split_leakage` must canonicalize pair keys symmetrically (`tuple(sorted(((ret_a, sku_a), (ret_b, sku_b))))`) so reversed pairs across splits are caught and raise `ValueError`.
- **Inference-time missing/multi-retailer Trade Item fields**: `extract_pair_features_for_inference` must handle Trade Items with empty `brand`, missing `contenido_total`, or multiple `other_retailers` without raising or producing `NaN` in categorical columns.
- **Zero-variance or single-class calibration edge cases**: Calibrators (Isotonic / Platt) and `wilson_95` N3 threshold search must degrade cleanly when no threshold reaches 97% precision or when `n_eff` is small, clearly reporting `NO CUMPLE` / `EVIDENCIA INSUFICIENTE`.
- **Lazy import isolation in `probabilistico.py`**: Importing `scripts.matching.probabilistico` and running `--scorer fs` must never import `xgboost`, `catboost`, `tensorflow`, or `sklearn`, and passing `--scorer catboost` without ML packages installed must raise a clear actionable `RuntimeError` pointing to `make ml-setup`.
- **Metric parity across artifacts**: Every numeric metric in `benchmark-ml-v2.md` and `model-card-matching-v2.md` must be rendered directly from `benchmark-ml-v2.json` (no hand-copied numbers) so all three artifacts match to the last decimal.

---

### Task 1: Isolated ML Environment, Packaging & Worktree Bootstrap

**Files:**
- Create: `ml/requirements.txt`
- Create: `pyproject.toml`
- Modify: `.gitignore`
- Modify: `Makefile`

**Interfaces:**
- Produces: `make ml-setup`, `make ml-train`, `make ml-eval`, `make verify-ml`, `VENV_ML ?= $(HOME)/.local/share/venvs/retail-ml`, pytest marker `ml` excluded by default via `addopts = "-m 'not ml'"`.

- [ ] **Step 1: Ensure worktree `.venv` exists for `make verify`**
  Run `uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.lock.txt` inside `worktree-quiet-meadow-fded` if `.venv` is absent, then run `make verify` to confirm green baseline.

- [ ] **Step 2: Create `ml/requirements.txt` and `pyproject.toml`**
  - `ml/requirements.txt`: pinned compatible CPU bounds for `numpy`, `pandas`, `scikit-learn`, `xgboost`, `catboost`, `tensorflow-cpu` (with Python 3.12 compatibility verified on Linux x86_64), `shap`, `matplotlib`, plus `pytest`, `ruff`, `mypy` (and core `duckdb`, `polars`, `pyarrow` so `VENV_ML` can run `scripts/ml/*` and `pytest -m ml` standalone).
  - `pyproject.toml`: `[project]` metadata + `[project.optional-dependencies] ml` mirroring `ml/requirements.txt`, plus `[tool.pytest.ini_options]` registering `markers = ["ml: heavy ML pipeline tests (run via make verify-ml)"]` and `addopts = "-m 'not ml'"`.

- [ ] **Step 3: Update `.gitignore` and `Makefile`**
  - Add `models/` to `.gitignore` (`data/` is already ignored).
  - Add `VENV_ML ?= $(HOME)/.local/share/venvs/retail-ml` and `.PHONY` targets `ml-setup`, `ml-train`, `ml-eval`, `verify-ml` to `Makefile` following the exact `VENV_ANALISIS` pattern (`uv venv --python 3.12 $(VENV_ML)` + `uv pip install`).

- [ ] **Step 4: Verify `make verify` and `make ml-setup`**
  Run `make verify` (must pass without ML libs) and `make ml-setup` (must install `VENV_ML` cleanly and print versions of `xgboost`, `catboost`, `tensorflow`, `shap`).

- [ ] **Step 5: Commit**
  `git add ml/requirements.txt pyproject.toml .gitignore Makefile && git commit -m "chore(ml): add isolated VENV_ML, pyproject pytest markers, and Makefile targets"`

---

### Task 2: Pure-Python Feature Engineering & Strict Anti-Leakage Guards (`scripts/ml/features.py`)

**Files:**
- Create: `scripts/ml/__init__.py`
- Create: `scripts/ml/features.py`
- Test: `tests/test_ml_features_leakage.py`

**Interfaces:**
- Consumes: `scripts.matching.load_rules`, `scripts.matching.extractor.CompiledRules`, `scripts.matching.extractor.extract_record_v1`, `scripts.matching.comparador.compare_extracted_v1`, `scripts.referencia.consolidar.etiquetas_vigentes`, `scripts.referencia.evaluar.rasgos_de_pares`, `scripts.referencia.evaluar.pair_weight`.
- Produces:
  - `CATEGORICAL_FEATURES: tuple[str, ...]` (9 cols)
  - `NUMERIC_FEATURES: tuple[str, ...]` (8 cols including `cosine_sim_siamese`)
  - `FORBIDDEN_FEATURES: frozenset[str]` (`gtin`, `gtin_interno`, `comparte_codigo`, `codigos_distintos`, `rep_of`, etc.)
  - `canonical_pair_key(side_a: dict[str, Any], side_b: dict[str, Any]) -> tuple[tuple[str, str], tuple[str, str]]`
  - `assert_no_split_leakage(splits: dict[str, list[dict[str, Any]]], feature_columns: list[str] | None = None) -> None`
  - `build_pair_text(raw_name: str | None, brand: str | None, ext: dict[str, Any]) -> str`
  - `extract_pair_features(side_a, ext_a, side_b, ext_b, guards, tfidf, jw, categoria, pareja_tiendas) -> dict[str, Any]`
  - `extract_pair_features_for_inference(rec, ext_a, ti_ext_b, other_retailers, guards, tfidf, jw=None) -> dict[str, Any]`
  - `load_split_datasets(fixtures_dir: Path, rules: RulesBundle | None = None) -> dict[str, list[dict[str, Any]]]`
  - `normalized_train_weights(rows: list[dict[str, Any]]) -> list[float]` (winsorized 20x median, mean 1 per class, matching `fs_model.py`)
  - `assert_oof_fold_integrity(fold_assignments: list[int], n_samples: int, n_splits: int) -> None`

- [ ] **Step 1: Write failing tests in `tests/test_ml_features_leakage.py`**
  Cover:
  - Exact feature schema (`CATEGORICAL_FEATURES` + `NUMERIC_FEATURES`), asserting `FORBIDDEN_FEATURES.isdisjoint(ALL_FEATURES)`.
  - `assert_no_split_leakage` passes on real `tests/fixtures/matching`, fails on duplicated pair across splits, fails on **swapped `(a, b)` vs `(b, a)`** across splits, fails if `rep_of` is present, fails if `gtin` or `comparte_codigo` is in `feature_columns`.
  - `load_split_datasets` returns exact counts (`entrenamiento=388`, `calibracion=239`, `test=568`), no `UNCERTAIN`, no `rep_of`, finite numeric features, non-null categoricals, and `contenido_disponible in (0, 1)`.
  - `extract_pair_features_for_inference` handles missing `brand`, missing `contenido_total`, and multi-retailer Trade Items cleanly.
  - `assert_oof_fold_integrity` validates exact 1-to-1 coverage of all train indices with disjoint train/val folds.

- [ ] **Step 2: Run `pytest tests/test_ml_features_leakage.py -v` to confirm failure**

- [ ] **Step 3: Implement `scripts/ml/__init__.py` and `scripts/ml/features.py`**
  Pure Python (zero ML imports). Include Jaro-Winkler fallback for inference so `probabilistico.py` can compute `jaro_winkler` without calling `rasgos_de_pares`.

- [ ] **Step 4: Run `make verify` (including `tests/test_ml_features_leakage.py`) and confirm all pass**

- [ ] **Step 5: Commit**
  `git add scripts/ml/__init__.py scripts/ml/features.py tests/test_ml_features_leakage.py && git commit -m "feat(ml): add pure-Python feature engineering and anti-leakage guards"`

---

### Task 3: Siamese Text Encoder in TensorFlow / Keras with OOF Stacking (`scripts/ml/siamese_encoder.py`)

**Files:**
- Create: `scripts/ml/siamese_encoder.py`
- Test: `tests/test_ml_pipeline.py` (initial Siamese + OOF tests marked `@pytest.mark.ml`)

**Interfaces:**
- Consumes: `scripts.ml.features.assert_oof_fold_integrity`, `scripts.ml.features.canonical_pair_key`.
- Produces:
  - `SiameseConfig` dataclass (`max_tokens=2500`, `seq_len=24`, `embed_dim=32`, `conv_filters=32`, `dense_dim=32`, `dropout=0.2`, `l2_reg=1e-4`, `margin=1.0`, `epochs=25`, `batch_size=32`, `lr=1e-3`, `seed=42`)
  - `fit_siamese_encoder(texts_a, texts_b, labels, val_data=None, config=SiameseConfig()) -> keras.Model`
  - `fit_predict_oof_cosine(train_rows: list[dict[str, Any]], n_splits: int = 5, seed: int = 42, config: SiameseConfig | None = None) -> tuple[list[float], dict[str, Any]]`
  - `extract_f3_distant_pairs(data_dir: Path, forbidden_skus: set[tuple[str, str]], max_pairs: int = 2000, seed: int = 42) -> list[dict[str, Any]]`
  - `save_encoder(encoder: keras.Model, out_dir: Path, metadata: dict[str, Any]) -> Path`
  - `load_encoder(model_dir: Path) -> tuple[keras.Model, dict[str, Any]]`
  - `score_pairs_cosine(encoder: keras.Model, texts_a: list[str], texts_b: list[str]) -> list[float]`

- [ ] **Step 1: Write failing `@pytest.mark.ml` tests in `tests/test_ml_pipeline.py`**
  Test:
  - `fit_predict_oof_cosine` on a synthetic 40-pair dataset returns 40 finite cosine scores in `[-1.0, 1.0]`, deterministic across two calls with `seed=42`, and passes `assert_oof_fold_integrity`.
  - `save_encoder` → `load_encoder` → `score_pairs_cosine` reproduces identical scores within `1e-5`.
  - `extract_f3_distant_pairs` strictly excludes any SKU present in `forbidden_skus` (calibracion + test).

- [ ] **Step 2: Run `$(VENV_ML)/bin/pytest tests/test_ml_pipeline.py -m ml -v` to confirm failure**

- [ ] **Step 3: Implement `scripts/ml/siamese_encoder.py`**
  - Set `tf.keras.utils.set_random_seed(seed)` and deterministic ops where supported on CPU.
  - Adapt `TextVectorization` strictly inside each fold (OOF) and on 100% of `entrenamiento` (+ filtered F3 if enabled) for final encoder.
  - Contrastive loss on L2-normalized embeddings; `EarlyStopping(monitor="val_loss", patience=4, restore_best_weights=True)`.

- [ ] **Step 4: Run `make verify-ml` and confirm Siamese tests pass**

- [ ] **Step 5: Commit**
  `git add scripts/ml/siamese_encoder.py tests/test_ml_pipeline.py && git commit -m "feat(ml): add CPU-friendly TensorFlow/Keras Siamese encoder with OOF stacking"`

---

### Task 4: Training, Calibration, Ablation, Error Analysis, SHAP & Artifact Export (`scripts/ml/train_matcher.py` + `scripts/ml/scorer.py`)

**Files:**
- Create: `scripts/ml/scorer.py` (clean inference wrapper for saved `catboost`/`xgboost` + optional Siamese + calibrator bundle)
- Create: `scripts/ml/train_matcher.py`
- Modify: `tests/test_ml_pipeline.py` (add end-to-end synthetic pipeline tests)

**Interfaces:**
- Consumes: `scripts.ml.features.*`, `scripts.ml.siamese_encoder.*`, `scripts.matching.fs_model.load_fs_model`, `scripts.referencia.estadistica.wilson`, `scripts.referencia.estadistica.precision_verdict`.
- Produces:
  - `MLMatcherBundle` (`scripts/ml/scorer.py`): `load_ml_scorer(model_dir: Path) -> MLMatcherBundle`, `score_features(rows: list[dict[str, Any]], texts_a: list[str], texts_b: list[str]) -> list[float]`, `model_version`, `content_hash`, `umbral_abstencion_bajo`.
  - CLI `python -m scripts.ml.train_matcher [--fixtures ...] [--models-dir models] [--docs-dir docs/referencia] [--seed 42] [--use-f3-distant] [--data-dir ...]`
  - Artifacts: `models/{xgboost,catboost}_v2/`, `docs/referencia/benchmark-ml-v2.json`, `docs/referencia/benchmark-ml-v2.md`, `docs/referencia/assets/{ml_v2_pr_curves,ml_v2_calibration,ml_v2_shap_top_features}.png`, `docs/referencia/model-card-matching-v2.md`.

- [ ] **Step 1: Extend `tests/test_ml_pipeline.py` with end-to-end tests**
  Test on synthetic dataset:
  - Training both `XGBoost` (`enable_categorical=True`) and `CatBoost` (native `cat_features`), ablation without vs. with `cosine_sim_siamese`.
  - Isotonic and Platt calibration fitted strictly on `calibracion`, ECE and Brier Score computed, `test` evaluated once.
  - Error Analysis Top-15 asserts `all(row["division"] == "calibracion" for row in error_analysis)`.
  - SHAP `TreeExplainer` ranking non-empty and matches feature schema.
  - `MLMatcherBundle` save/load + latency measurement (`ms/par`).
  - JSON/MD/Model Card parity test: numbers rendered in MD and Model Card match `benchmark-ml-v2.json`.

- [ ] **Step 2: Run `make verify-ml` to confirm new tests fail**

- [ ] **Step 3: Implement `scripts/ml/scorer.py` and `scripts/ml/train_matcher.py`**
  - Compute metrics across **3 explicit slices** on `test` (once): `z3_z6` (1:1 comparison vs FS v1 `AUC = 0.9833`), `global` (`Z1–Z6`), and `no_a3_conflict` (for N3 threshold analysis with `wilson(k, n)` at 95% CI, target precision >= 97%).
  - Render `benchmark-ml-v2.md` and `model-card-matching-v2.md` directly from the `benchmark-ml-v2.json` dict (single source of truth).
  - Generate the 3 static PNGs using `matplotlib` (`Agg` backend).

- [ ] **Step 4: Run `make verify-ml` and confirm all ML tests pass**

- [ ] **Step 5: Commit**
  `git add scripts/ml/scorer.py scripts/ml/train_matcher.py tests/test_ml_pipeline.py && git commit -m "feat(ml): add GBDT training, calibration, ablation, SHAP, and artifact generator"`

---

### Task 5: Pluggable Integration in `scripts/matching/probabilistico.py`

**Files:**
- Modify: `scripts/matching/probabilistico.py`
- Modify: `tests/test_ml_features_leakage.py` (add lazy-import & CLI/mocked scorer tests that run without ML libs)

**Interfaces:**
- Consumes: `scripts.ml.scorer.load_ml_scorer` (lazy imported only when `scorer != "fs"`), `scripts.ml.features.extract_pair_features_for_inference`.
- Produces:
  - `generate_probabilistic_candidates(..., scorer: str = "fs", ml_scorer: Any | None = None)`
  - `enqueue_probabilistic_candidates(..., scorer: str = "fs", model_path: Path | None = None)`
  - CLI flags `--scorer fs|catboost|xgboost` (default `fs`) and `--model-path`.

- [ ] **Step 1: Write failing tests in `tests/test_ml_features_leakage.py`**
  Test:
  - Default `--scorer fs` does not import `xgboost`/`catboost`/`tensorflow`/`sklearn` (verified via `sys.modules`).
  - `generate_probabilistic_candidates(..., scorer="catboost", ml_scorer=DummyMLScorer)` ranks candidates by calibrated probability in `[0, 1]`, enforces A3 critical-conflict veto, keeps `reason="abstencion_n3"` (N3 stays OFF), and records `scorer` + `model_version` in `evidence`.
  - Requesting `--scorer catboost` when ML deps are unavailable raises a clear `RuntimeError` mentioning `make ml-setup`.

- [ ] **Step 2: Run `pytest tests/test_ml_features_leakage.py -v` to confirm failure**

- [ ] **Step 3: Implement pluggable scorer support in `scripts/matching/probabilistico.py`**
  - Preserve 100% backward compatibility for existing callers and tests (`scorer="fs"` default).

- [ ] **Step 4: Run `make verify` to confirm all core + leakage + pluggable tests pass**

- [ ] **Step 5: Commit**
  `git add scripts/matching/probabilistico.py tests/test_ml_features_leakage.py && git commit -m "feat(matching): add pluggable --scorer fs|catboost|xgboost with lazy import"`

---

### Task 6: Real Training Run, Artifact Generation & Independent Phase 3 Audit

**Files:**
- Create/Update: `docs/referencia/benchmark-ml-v2.json`
- Create/Update: `docs/referencia/benchmark-ml-v2.md`
- Create/Update: `docs/referencia/assets/ml_v2_pr_curves.png`
- Create/Update: `docs/referencia/assets/ml_v2_calibration.png`
- Create/Update: `docs/referencia/assets/ml_v2_shap_top_features.png`
- Create/Update: `docs/referencia/model-card-matching-v2.md`

- [ ] **Step 1: Run `make ml-train` and `make ml-eval` on real fixtures**
  Confirm real metrics, latency (`ms/par` on CPU), ablation lift, Wilson 95% N3 analysis, SHAP top features, and Error Analysis Top-15 on `calibracion`.

- [ ] **Step 2: Run full verification suite**
  - `make verify` (Rust + core pytest without ML libs)
  - `$(VENV_ML)/bin/ruff check scripts/ml/ scripts/matching/probabilistico.py tests/test_ml_features_leakage.py tests/test_ml_pipeline.py`
  - `$(VENV_ML)/bin/mypy scripts/ml/ scripts/matching/probabilistico.py`
  - `make verify-ml`

- [ ] **Step 3: Independent critical audit over `git diff`**
  Dispatch a fresh reviewer subagent (`code-reviewer` / `va-surgeon-reviewer`) to audit:
  1. Zero data leakage (splits, symmetric pair keys, `rep_of`, `gtin`, OOF folds, calibrator fit).
  2. Zero use of `test` in Error Analysis or hyperparameter/threshold tuning.
  3. Reproducibility with fixed seed `42`.
  4. Base CI (`requirements.lock.txt`, `.github/workflows/ci.yml`) and `state/tottus_ean_cache.json` untouched.
  5. Exact numeric coherence across `benchmark-ml-v2.json`, `benchmark-ml-v2.md`, and `model-card-matching-v2.md`.

- [ ] **Step 4: Present summary and audit results to user before proposing final commit**
