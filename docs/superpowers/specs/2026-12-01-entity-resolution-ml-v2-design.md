# Entity Resolution v2 — Pipeline ML Reproducible en CPU ($0/mes)

**Fecha:** 2026-12-01  
**Worktree objetivo:** `/home/balonzifer/.herdr/worktrees/tracker_retail_prices/worktree-quiet-meadow-fded`  
**Baseline de referencia:** `Fellegi-Sunter v1` (`config/matching/fs_weights_v1.json`, `AUC = 0.9833` en Z3–Z6 de `test` según `docs/referencia/metricas-v1-test-2026-11-25.json`).

---

## 1. Intención y Por Qué

Construir un pipeline de Machine Learning reproducible, sin *data leakage* y 100 % local en CPU (`$0/mes`) para **Entity Resolution v2**, comparando formalmente `XGBoost`, `CatBoost` y un **Siamese Text Encoder en `TensorFlow / Keras`** (con *stacking* Out-of-Fold) contra el baseline actual `Fellegi-Sunter v1`, sin inflar `requirements.lock.txt` ni el CI base.

---

## 2. Objetivos, No-Objetivos y Anti-Objetivos

### Objetivos
- **Entorno ML aislado:** `ml/requirements.txt`, `pyproject.toml` mínimo (extra opcional `ml` + configuración pytest que excluye `@pytest.mark.ml` por defecto) y `VENV_ML ?= $(HOME)/.local/share/venvs/retail-ml` en `Makefile` con targets `ml-setup`, `ml-train`, `ml-eval`, `verify-ml`.
- **Ingeniería de features compartida y sin leakage (`scripts/ml/features.py`):** contrato único reutilizable en fixtures `(side_a, side_b)` y en producción `(sku, trade_item)`, con `assert_no_split_leakage` estricto.
- **Siamese Text Encoder en TensorFlow/Keras con OOF (`scripts/ml/siamese_encoder.py`):** arquitectura CPU-friendly compacta, `fit_predict_oof_cosine` (5-fold `StratifiedKFold` solo en `entrenamiento`), encoder final entrenado en 100 % de `entrenamiento` (fixtures puros por defecto; `--use-f3-distant` + `--data-dir` como ablación opcional filtrando cualquier SKU presente en `calibracion` o `test`).
- **Benchmark riguroso, Calibración, Ablation, Error Analysis y SHAP (`scripts/ml/train_matcher.py`):**
  - Entrenamiento exclusivo en `entrenamiento` (con `pair_weight` normalizado/winsorizado como en `fs_model.py`).
  - *Early stopping*, calibración de probabilidades (Isotónica y Platt Scaling), búsqueda de umbral `N3` (sin conflicto crítico A3, meta precisión ≥ 97 % con intervalo Wilson 95 %) y Error Analysis Top-15 **exclusivamente en `calibracion`**.
  - Evaluación **una sola vez en `test`** (sin tuning sobre `test`), reportando vistas **Z3–Z6** (comparación 1:1 contra `FS AUC = 0.9833`), **Global (Z1–Z6)** y **Sin conflicto crítico A3**.
  - Ablation formal: mejor GBDT **sin** vs. **con** `cosine_sim_siamese` (OOF/TensorFlow).
  - Artefactos: `docs/referencia/benchmark-ml-v2.json`, `docs/referencia/benchmark-ml-v2.md`, 3 PNGs en `docs/referencia/assets/` (`ml_v2_pr_curves.png`, `ml_v2_calibration.png`, `ml_v2_shap_top_features.png`) y `docs/referencia/model-card-matching-v2.md`.
- **Integración pluggable (`scripts/matching/probabilistico.py`):** `--scorer fs|catboost|xgboost` (default `fs`) y `--model-path` con *lazy import*. `N3` permanece **APAGADO** en producción; los scorers ML solo ordenan/priorizan la cola humana `H`.
- **Tests en dos capas:** `tests/test_ml_features_leakage.py` (corre siempre en `make verify` sin librerías ML) y `tests/test_ml_pipeline.py` (marcado `@pytest.mark.ml`, corre en `make verify-ml`).

### No-Objetivos
- No activar auto-aprobación `N3` en producción.
- No modificar `requirements.lock.txt`, `.github/workflows/ci.yml` ni `state/tottus_ean_cache.json`.
- No versionar binarios de modelos (`models/`) ni datos intermedios (`data/ml/`).
- No refactorizar deuda previa de `ruff`/`mypy` en scripts antiguos fuera del alcance ML.

### Anti-Objetivos (condiciones de fallo)
- Cualquier *data leakage* (solapamiento de pares entre splits, uso de `gtin` o `rep_of`, ajuste de `TextVectorization`/encoder/calibrador fuera del fold o usando `test`, o Error Analysis sobre `test`).
- Romper `make verify` o el CI base por importar `xgboost`/`catboost`/`tensorflow` en tiempo de carga de `probabilistico.py` o `features.py`.
- Inconsistencia numérica entre `benchmark-ml-v2.json`, `benchmark-ml-v2.md` y `model-card-matching-v2.md`.

---

## 3. Enfoques Considerados

| Enfoque | Pros | Contras / Trade-offs | Decisión |
| :--- | :--- | :--- | :--- |
| **A. Fixtures puros por defecto + `--use-f3-distant` opcional** | 100 % reproducible en cualquier clone/CI sin depender de parquets locales; permite ablación limpia con F3 cuando `--data-dir` está disponible. | 388 pares en `entrenamiento` exigen una Siamesa muy compacta y regularizada para no sobreajustar. | **Seleccionado** |
| **B. F3 distant supervision obligatorio por defecto** | Más pares positivos para entrenar la Siamesa. | Rompe portabilidad en worktrees/máquinas sin `data/tablas/productos/*.parquet` y complica la trazabilidad del benchmark base. | Descartado como default |
| **C. Embeddings preentrenados pesados (Sentence-Transformers / PyTorch)** | Fuerte representación semántica out-of-the-box. | Contraviene el objetivo de comparar TensorFlow/Keras liviano en CPU sin bajar pesos externos de cientos de MB. | Descartado |

---

## 4. Arquitectura y Flujo Anti-Leakage

```mermaid
flowchart TD
    A["Fixtures JSONL<br/>(entrenamiento=388 · calibracion=239 · test=568)"] --> B["assert_no_split_leakage<br/>(0 pares solapados · sin rep_of · sin gtin)"]
    B --> C["Features Tabulares Base<br/>(comparador v1 + rasgos_de_pares + ratio_contenido)"]

    B --> D["5-Fold StratifiedKFold<br/>solo sobre entrenamiento"]
    D --> E["Siamese TF/Keras OOF<br/>(cosine_sim_siamese fuera de muestra)"]
    B --> F["Siamese TF/Keras Final<br/>(100% entrenamiento + opcional --use-f3-distant)"]
    F --> G["cosine_sim_siamese en calibracion y test"]

    C --> H["XGBoost & CatBoost<br/>solo en entrenamiento + pair_weight winsorizado"]
    E --> H

    H --> I["Early Stopping + Calibracion (Isotonica & Platt)<br/>+ Umbral N3 + Error Analysis Top-15<br/>SOLO en calibracion"]
    G --> I

    I --> J["Evaluacion UNICA en test (sin tuning)<br/>Z3-Z6 (vs FS AUC 0.9833) + Global + Wilson 95%"]
    J --> K["benchmark-ml-v2.{json,md} · 3 PNGs · Model Card"]
```

### Arquitectura de la Red Siamesa (`scripts/ml/siamese_encoder.py`)
- Entrada por par: texto canónico normalizado de ambos lados (`"{brand_norm} {name_norm}"` o `canon` en inferencia contra Trade Item), evitando *training-serving skew*.
- Torre compartida (`shared_encoder`) compacta para 388 pares:
  - `TextVectorization(max_tokens=2500, output_mode="int", output_sequence_length=24, standardize="lower_and_strip_punctuation")` adaptada **exclusivamente** al fold de entrenamiento (en OOF) o al 100 % de `entrenamiento` (en encoder final).
  - `Embedding(input_dim=2500, output_dim=32, mask_zero=False)`
  - `SpatialDropout1D(0.2)` → `Conv1D(32, kernel_size=3, padding="same", activation="relu", kernel_regularizer=l2(1e-4))`
  - `GlobalAveragePooling1D()` → `Dropout(0.2)` → `Dense(32, activation=None, kernel_regularizer=l2(1e-4))` → `UnitNormalization(axis=-1)`
- Salida del par: similitud coseno `sum(u * v, axis=-1)` y distancia euclidiana L2 `||u - v||_2`, entrenada con **Contrastive Loss** (`margin=1.0`), `Adam(lr=1e-3)`, semilla fija (`seed=42`), `EarlyStopping` sobre el fold de validación (o split interno en encoder final).

### Contrato de Features (`scripts/ml/features.py`)
- **Categóricas (9):** `g_marca`, `g_contenido`, `g_pack`, `g_nucleo`, `g_envase`, `g_cabeza`, `g_residuo`, `categoria`, `pareja_tiendas`.
- **Numéricas (8):** `tfidf`, `jaccard`, `jaro_winkler`, `ratio_longitud_nombre`, `overlap_tokens`, `ratio_contenido_num`, `contenido_disponible` (flag 0/1), `cosine_sim_siamese` (inyectada tras OOF/inferencia).
- **Columnas estrictamente prohibidas en X:** `gtin`, `gtin_interno`, `comparte_codigo`, `codigos_distintos`, `rep_of`, `item_id`, `etiqueta`, `zona`, `pi`.

### Integración en `scripts/matching/probabilistico.py`
- Nuevos argumentos CLI: `--scorer fs|catboost|xgboost` (default `fs`) y `--model-path` (opcional; default `models/{scorer}_v2` cuando `--scorer != fs`).
- *Lazy import*: si `--scorer == "fs"`, no se importa ningún módulo de `scripts/ml/` ni librería ML.
- Cuando `--scorer in ("catboost", "xgboost")`:
  - Se mantiene el bloqueo A3 inviolable (jamás proponer conflicto crítico `'c'`).
  - Se mantiene `N3` **APAGADO** (solo encola candidatos para revisión humana `H`).
  - `priority` usa directamente la probabilidad calibrada en `[0, 1]` (+ `multi_store_bonus` acotado a `0.9999`), y `min_score` (default umbral calibrado del bundle) filtra en escala `[0, 1]`.

---

## 5. Restricciones Globales y Verificación
- Semilla fija (`seed=42`) en `numpy`, `random`, `tensorflow`, `xgboost`, `catboost` y `StratifiedKFold`.
- `make verify` debe pasar siempre sin `VENV_ML`.
- `ruff check` y `mypy` sobre archivos nuevos/modificados (`scripts/ml/`, `scripts/matching/probabilistico.py`, `tests/test_ml_*.py`) sin errores.
- `make verify-ml` corre `pytest -m ml -q` dentro de `VENV_ML`.
- Revisión crítica independiente sobre `git diff` verificando: cero leakage, cero uso de `test` en Error Analysis/tuning, reproducibilidad y coherencia numérica exacta entre JSON, MD y Model Card.
