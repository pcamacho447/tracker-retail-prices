# Predicción de Caídas de Precio a 7 Días ("Buy Now vs. Wait") — Design Spec

**Fecha:** 2026-12-01  
**Rama:** `worktree/quiet-harbor-dde5` (base `main` `1932a42`, compatible 0-conflictos con PR 3 `067df16`)  
**Estado:** Congelado (aprobado tras descubrimiento de alcance)

---

## 1. Intención y Objetivo

Construir un pipeline ML 100% local en CPU ($0/mes) sobre el lakehouse `historial.duckdb` que prediga, para cada SKU de **canal propio** en una fecha $t$, la probabilidad de que su precio efectivo al consumidor caiga al menos $\delta = 10\%$ dentro de los siguientes $H = 7$ días calendario, acompañado de:
1. Un **simulador económico "Buy Now vs. Wait"** (política *Trigger-or-Deadline*) que traduce probabilidades calibradas en ahorro neto esperado (PEN y %), penalizando falsos positivos alcistas y quiebres de stock (*stockouts*).
2. Una **cabeza cuantílica (`p10 / p50 / p90`)** sobre el mejor GBDT que estima la magnitud esperada e incertidumbre de la caída máxima a 7 días.
3. Un **validador temporal dual automático** (`INSUFFICIENT_DATA` $\rightarrow$ `BOOTSTRAP` $\rightarrow$ `WALK_FORWARD_READY`) con embargo estricto de $H = 7$ días calendario que protege hoy contra sobre-prometer con 13 días de historia y promueve automáticamente a validación walk-forward en producción al alcanzar $\ge 30$ días y $\ge 3$ folds.

---

## 2. Alcance, No-Objetivos y Anti-Objetivos

### En alcance (v1)
- **Cobertura global:** todos los SKUs de canal propio (`NOT COALESCE(es_marketplace, false)`, `selling_price > 0`) de los 4 retailers (`metro`, `plazavea`, `tottus`, `wong`; ~644k filas actuales).
- **Precio objetivo:** `selling_price` puro como base por defecto (`--price-basis selling_price`), conservando `card_price` y `precio_efectivo_promo` (`_promo_lookup`) como *features* causales; `--price-basis effective_all_in` soportado de forma parametrizable (`LEAST(selling_price, card_price_valid, precio_efectivo_promo_valid)`).
- **4 familias comparables:**
  1. `heuristic_baseline` (regla causal transparente en Python puro / Polars),
  2. `catboost` (`CatBoostClassifier` con categóricas nativas),
  3. `xgboost` (`XGBClassifier` con `tree_method="hist"` y categóricas ajustadas solo en train),
  4. `conv1d_causal` (red convolucional causal ligera en TensorFlow/Keras sobre ventana calendario $L = 14\text{d}$ con máscara explícita `is_observed` para gaps y tope `--max-nn-rows`).
- **Cabeza cuantílica (`p10 / p50 / p90`, Pinball Loss):** aplicada exclusivamente al **mejor GBDT** (seleccionado en validación/calibración interna, nunca en holdout) con ordenamiento monótono post-predicción para evitar cruce de cuantiles.
- **Evaluación orientada a negocio y SSOT:** `metrics.json` como única fuente de verdad para renderizar `eval_report.md`, `model_card.md` y 4 gráficos PNG (`pr_curves.png`, `calibration_curves.png`, `simulator_savings.png`, `shap_top_features.png`), incluyendo desagregación obligatoria por `retailer`, `departamento` y presencia de match cross-retailer (`has_mismo_producto`, `has_equivalentes`, sin match), además de una mini-tabla de sensibilidad de `c_wait` en `{0.0%, 0.5%, 1.0%}`.

### No-objetivos (fuera de v1)
- SKUs de terceros en marketplace (`es_marketplace = true`).
- Serving online en tiempo real / API HTTP / integración en `daily_run.py` automático.
- Entrenamiento en GPU o infraestructura paga en la nube.
- Modelos cuantílicos sobre todas las familias (solo mejor GBDT en v1).

### Anti-objetivos (condiciones de fracaso inmediato)
- Cualquier fuga temporal (*data leakage*) por usar `ROWS BETWEEN` / `LEAD()` sobre fechas con gaps, usar `campana_bf_resumen`, usar `productos.last_seen`, ajustar escaladores/encoders/umbrales sobre holdout, o violar el embargo de $H = 7$ días calendario.
- Reportar `production_ready = true` en régimen `BOOTSTRAP` (< 30 días o < 3 folds).
- Romper `pytest -q` en CI base (`requirements.lock.txt`, que NO incluye `numpy` ni librerías ML) o crear conflictos de merge con PR 3 (`067df16`).

---

## 3. Enfoques Considerados y Decisión

| Enfoque | Ventajas | Trade-offs | Decisión |
|---|---|---|---|
| **A. Modelo global sobre todo canal propio + flags cross-retailer + desagregación** | Aprovecha ~644k filas (4 retailers), aprende patrones de calendario/dinámica propia en todos los SKUs y explota presión competitiva donde hay match, auditando cada segmento por separado. | Requiere manejo explícito de missingness en features cross-retailer (`has_mismo_producto`, `has_equivalentes`) y normalización de `departamento`. | **Elegido** |
| B. Restringir solo a SKUs con match en `mismo_producto` / `equivalentes` | Señal competitiva siempre poblada. | Descarta gran parte del catálogo propio y sesga la evaluación hacia marcas masivas; inutilizable para el resto del surtido. | Descartado |
| C. Modelos independientes por retailer | Especialización directa por cadena. | Con 13 días de historia (y ~6.2k SKUs/día en Tottus), fragmenta los positivos (~300–500/día por retailer) y duplica mantenimiento/cómputo. | Descartado en v1 |

---

## 4. Especificación Técnica

### 4.1 Resolución de datos y auditoría de causalidad
- **Resolución de DuckDB:** `--duckdb-path` > variable de entorno `RETAIL_DUCKDB_PATH` > `<repo>/data/historial.duckdb`.
- **Fuentes permitidas:** `precios` (filtrado a canal propio `NOT COALESCE(es_marketplace, false)` y `selling_price > 0`), `auditoria_ofertas_30d` (estrictamente `< dt`, `RANGE` calendario), `mismo_producto` (`= dt`), `equivalentes` (`= dt`), `precio_unitario` (`= dt`), `fichas` (atributos estáticos), `_promo_lookup`, `bridge_sku_trade_item` y calendario determinista `config/analisis/campanas.json`.
- **Fuentes PROHIBIDAS (fail-closed / auditadas por test):** `campana_bf_resumen` (leakage intra-`PRE_BF`) y `productos.last_seen` (leakage de supervivencia/stockout).
- **Degradación controlada:** si una base DuckDB sintética (tests) no tiene vistas opcionales (`auditoria_ofertas_30d`, `mismo_producto`, `equivalentes`, `fichas`, `_promo_lookup`), el extractor completa esos bloques con `0 / NULL` sin fallar.
- **Límite de memoria:** pushdown SQL en DuckDB con `SET memory_limit='4GB'`, exportación a Polars `Float32` y matrices NumPy `float32` (escala a 60+ días / ~5.3M filas en < 4GB RAM CPU).

### 4.2 Definición exacta del target (DATE-based, nunca ROWS/LEAD)
Para cada fila $(r, s, t)$ de canal propio con precio base $P_t > 0$ (`selling_price` por defecto; `effective_all_in` si se configura):
- **Exclusión de censura derecha:** se etiquetan únicamente filas con $t \le \max(\text{dt}) - H$ días calendario ($H = 7$).
- **Mínimo de cobertura del retailer en ventana:** `retailer_future_capture_days` = número de fechas distintas en $(t, t + H]$ donde el retailer $r$ tuvo captura propia. Se exige `retailer_future_capture_days >= 3` (`--min-retailer-window-days 3`).
- **Ventana futura del SKU:** sobre todas las observaciones del mismo $(r, s)$ con $t < d \le t + H$:
  - `obs_future_days`: conteo de días observados del SKU en $(t, t + H]$.
  - `is_stockout_7d`: `obs_future_days == 0` (modelado explícitamente; no se descarta).
  - `min_p_fut`: $\min P_d$ en $(t, t + H]$.
  - `last_p_fut`: $P_d$ en $\max d \in (t, t + H]$ (precio al vencimiento / *deadline*).
  - `first_trigger_p_fut`, `first_trigger_days_to_drop`: precio y días transcurridos de la **primera** fecha $d \in (t, t + H]$ con $(P_t - P_d)/P_t \ge \delta$ ($\delta = 0.10$).
  - `raw_drop_pct = (P_t - min_p_fut) / P_t` (NULL si `obs_future_days == 0`).
- **Filtro anti-outliers:** filas con `obs_future_days > 0` y `raw_drop_pct > 0.85` (`--max-valid-drop 0.85`) se excluyen del entrenamiento/evaluación y su conteo se registra en `metrics.json`.
- **Target binario `y_drop`:** `1` si `obs_future_days > 0 AND raw_drop_pct >= 0.10 AND raw_drop_pct <= 0.85`; `0` en caso contrario (incluyendo stockouts).
- **Target cuantílico `y_drop_pct_clipped`:** sobre filas con `obs_future_days > 0`, `clip(raw_drop_pct, -0.50, 0.85)`.
- **Regla anti-list_price:** `list_price` nunca participa en el cálculo del target (solo puede usarse como *feature* causal junto a `auditoria_ofertas_30d`).

### 4.3 Features causales (estrictamente $\le t$)
1. **Dinámica propia del SKU ($\le t$, ventanas `RANGE` calendario):**
   - `selling_price_log`, `has_card_price`, `card_discount_pct`, `has_promo`, `promo_discount_pct`, `promo_unidades`, `list_discount_pct`.
   - De `auditoria_ofertas_30d`: `n_obs_30d`, `list_price_inflado_pct`, `selling_vs_mediana_30d_pct`, `es_descuento_ficticio`.
   - Ventanas calendario `[t-7d..t]` y `[t-14d..t]`: `sku_obs_7d`, `sku_obs_14d`, `sku_gap_days_since_prev`, `price_ratio_vs_min_7d`, `price_ratio_vs_max_7d`, `price_ratio_vs_mean_7d`, `price_ratio_vs_min_14d`, `price_ratio_vs_max_14d`, `price_pct_change_1d_cal`, `price_pct_change_7d_cal`, `price_std_7d_rel`, `days_at_current_price`, `recent_hike_flag` (alza $\ge 5\%$ en últimos 7d).
2. **Presión cross-retailer contemporánea ($= t$):**
   - De `mismo_producto`: `has_mismo_producto`, `mp_n_tiendas`, `mp_brecha_vs_min_pct`, `mp_is_cheapest`, `mp_brecha_mercado_pct`.
   - De `equivalentes`: `has_equivalentes`, `eq_n_tiendas_grupo`, `eq_brecha_vs_barato_pct`, `eq_rank_barato_en_grupo`, `eq_precio_unidad_log`.
   - De `fichas`: `is_combo`, `is_al_peso`, `unidades_pack`.
3. **Contagio rezagado cross-retailer ($[t-3\text{d}, t]$):**
   - `competitor_dropped_3d_flag`, `competitor_min_price_drop_3d_pct` (máxima caída de otro retailer en el mismo `trade_item_id` dentro de `[t-3d, t]`), `mp_gap_delta_3d`.
4. **Momentum causal de departamento / retailer ($\le t$):**
   - `dept_drop_rate_past_3d`, `retailer_drop_rate_past_3d` (proporción de SKUs con caída $\ge 10\%$ observada en días $\le t$ respecto a sus días previos).
5. **Calendario determinista (`config/analisis/campanas.json`):**
   - `dow`, `dom`, `is_weekend`, `is_payday_window`, `days_to_next_campaign_start` (tope 60), `days_since_campaign_start` (`-1` si inactivo), `in_campaign_flag`, `in_pre_campaign_7d_flag`, `campaign_phase_code`.
6. **Categóricas:** `retailer`, `departamento_norm` (trim + lower, `"__MISSING__"` si nulo).

### 4.4 Máquina de estados temporal (cero KFold aleatorio, embargo $H = 7\text{d}$)
Sea $D$ el conjunto ordenado de fechas únicas con captura y $L = \{d \in D : d \le \max(D) - H\}$ las fechas etiquetables:
- **`INSUFFICIENT_DATA` (`|D| < 9` o split train/test vacío tras embargo):** fail-closed, el CLI termina con **exit code 2**.
- **`BOOTSTRAP` (`9 <= |D| < 30` o `< 3` folds walk-forward posibles):**
  - Con los 13 días actuales (`2026-11-15` a `2026-12-01`): `test_dates = [2026-11-24]`, embargo purgado `{Nov 18, Nov 21, Nov 22}`, `train_dates = [Nov 15, Nov 16, Nov 17]` (`max(train_dates) <= test_start - 7d`).
  - Calibración/selección interna estrictamente dentro de `train_dates` (`inner_train = train_dates[:-1]`, `inner_cal = [train_dates[-1]]`); el holdout jamás se usa para ajustar hiperparámetros, encoders ni umbral $\tau$.
  - Emite `regime = "BOOTSTRAP"`, `production_ready = false`, `status_banner = "PROVISIONAL_SHORT_HISTORY"`.
- **`WALK_FORWARD_READY` (`|D| >= 30` y $\ge 3$ folds expanding walk-forward con embargo $H = 7\text{d}$ + holdout final intacto):**
  - Cada fold $k$ tiene `val_dates` (bloque de `val_window_days = 3`), embargo purgado `(val_start - 7d, val_start)` y `train_dates <= val_start - 7d` ($\ge 5$ días).
  - Calibración temporal (Platt/isotónica) y optimización de $\tau$ ajustadas exclusivamente sobre predicciones OOF de los folds walk-forward; reentrenamiento final sobre fechas pre-holdout con embargo $H = 7\text{d}$ y evaluación única sobre holdout intacto.
  - `production_ready = true` **si y solo si** `regime == "WALK_FORWARD_READY"` AND en holdout el mejor modelo supera al `heuristic_baseline` en ahorro neto (`net_savings_pct > baseline.net_savings_pct`, `net_savings_pct > 0`) y en `pr_auc > baseline.pr_auc`.

### 4.5 Simulador económico "Buy Now vs. Wait" (Trigger-or-Deadline)
Parámetros por defecto: $\delta = 0.10$, $\lambda_{\text{so}} = 0.10$ (`--stockout-penalty`), $c_{\text{wait}} = 0.0$ (`--c-wait`).
- Si $\hat{p}_i < \tau$ (**BUY NOW**): ahorro relativo $s_i = 0$.
- Si $\hat{p}_i \ge \tau$ (**WAIT**):
  - Si `is_stockout_7d`: $s_i = -(\lambda_{\text{so}} + c_{\text{wait}})$.
  - Si hubo trigger (`first_trigger_p_fut IS NOT NULL`): $s_i = (P_t - P_{\text{trig}}) / P_t - c_{\text{wait}}$.
  - Si no hubo trigger (`obs_future_days > 0`): $s_i = (P_t - P_{\text{last}}) / P_t - c_{\text{wait}}$ (si $P_{\text{last}} > P_t$, $s_i < 0$, penalizando FP alcistas).
- Reporta `wait_rate`, `net_savings_pct`, `net_savings_on_wait_pct`, `gross_savings_pct`, `net_savings_soles`, `oracle_savings_pct`, `capture_ratio`, `n_trigger_hits`, `n_deadline_fallbacks`, `n_price_increases_on_wait`, `n_stockouts_on_wait`.
- **Sensibilidad obligatoria:** evalúa el umbral óptimo $\tau^*$ fijado en calibración sobre `c_wait ∈ {0.0%, 0.5%, 1.0%}` y lo persiste en `metrics.json` + mini-tabla en `eval_report.md`.

### 4.6 Arquitectura Conv1D causal (TensorFlow/Keras)
- Tensor de entrada de secuencias calendario `(N, 14, 6)` cubriendo `[t-13d .. t]` con canales `[is_observed, rel_price_norm, has_promo, has_card, mp_gap_clipped, in_campaign]` + rama tabular escalada solo con `StandardScaler` ajustado en train.
- 2 capas `Conv1D(..., padding="causal")` (dilataciones 1 y 2) + `GlobalAveragePooling1D` + concatenación con rama tabular + `Dense(32, relu)` + `Dropout(0.2)` + `Dense(1, sigmoid)`.
- Control de cómputo en CPU: `--max-nn-rows 50000` (submuestreo estratificado solo en train), `--nn-epochs 8`, `EarlyStopping`, semillas deterministas.

### 4.7 Compatibilidad con PR 3 (`067df16`) y CI base
- Paquete PEP 420 en `scripts/ml/price_drop/` (**NO crear `scripts/ml/__init__.py`**).
- `pyproject.toml`, `ml/requirements.txt` y el hunk `models/` en `.gitignore` **byte-idénticos** a `067df16`.
- Bloque propio al final de `Makefile` con `.PHONY: price-drop-train price-drop-eval verify-price-drop-ml` (**sin tocar línea 1**).
- Prohibido modificar `requirements.lock.txt`, `.github/workflows/ci.yml` y `state/tottus_ean_cache.json`.
- **Aislamiento estricto de dependencias:** los módulos core (`config.py`, `dataset.py`, `splits.py`, `simulator.py`, `metrics.py`, `baseline.py`, renderizado markdown de `report.py`) y `tests/test_price_drop_core.py` usan únicamente stdlib + `duckdb` + `polars` (CERO imports top-level de `numpy` ni librerías ML) para correr en CI base (`requirements.lock.txt`). `tests/test_price_drop_ml.py` usa `@pytest.mark.ml` y solo importa librerías ML dentro de funciones/fixtures.

### 4.8 Artefactos de salida (SSOT)
- Modelos entrenados (ignorados por git bajo `models/`): `models/price_drop/` (`bundle.json`, modelos serializados).
- Documentación y evidencia versionada (SSOT): `docs/ml/price_drop/`:
  - `metrics.json` (única fuente de verdad),
  - `eval_report.md`,
  - `model_card.md`,
  - `assets/pr_curves.png`, `assets/calibration_curves.png`, `assets/simulator_savings.png`, `assets/shap_top_features.png`.
