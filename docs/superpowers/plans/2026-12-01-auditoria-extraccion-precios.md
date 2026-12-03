# Auditoría Forense de Extracción y Cálculo de Precios — Plan de Implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Construir y ejecutar una auditoría forense reproducible en 3 capas (`Bronze raw_payload → precios/productos → fichas/precio_unitario/equivalentes/mismo_producto`) para `2026-11-26` a `2026-12-01` (con línea base desde `2026-11-15`), generando un reporte Markdown con cifras 100 % auditadas y una lista verificable de URLs de productos activos exclusivamente hoy (`2026-12-01`).

**Architecture:** Un módulo puro y testeable sin dependencias extra (`analisis/auditoria_extraccion_lib.py`, solo stdlib + `duckdb` read-only) concentra el re-parseo independiente de `raw_payload` Bronze, los detectores estadísticos robustos (`z_MAD`/IQR/Wilson), el clasificador determinístico de causas raíz de `precio_por_unidad_base`, las consultas forenses DuckDB y el constructor deduplicado de la lista de links de hoy (`2026-12-01`). Un orquestador CLI (`analisis/auditoria_extraccion_precios.py`, ejecutado en `~/.local/share/venvs/retail-analisis`) corre la auditoría completa, produce gráficos PNG 300 DPI y exporta JSON/CSV/Markdown, mientras `analisis/auditar_cifras_extraccion.py` verifica 100 % de trazabilidad de cifras, imágenes y fecha exclusiva `2026-12-01` en la lista de links.

**Tech Stack:** Python 3.12, DuckDB 2.0.0 (`read_only=True`), pytest (`.venv/bin/pytest`), Matplotlib/Seaborn/SciPy/pandas (`~/.local/share/venvs/retail-analisis/bin/python`), skills `exploratory-data-analysis` y `statistical-analysis`, y agentes `va-data-ai` (`va-data-engineer`, `va-sql-pro`, `va-data-scientist`, `va-data-analyst`).

**Spec:** `docs/superpowers/specs/2026-12-01-auditoria-extraccion-precios-design.md`

## Global Constraints
- Conexión DuckDB siempre en solo lectura: `duckdb.connect(db_path, read_only=True)`; lectura de `data/bronze/dt=*/retailer=*/part-*.parquet` estrictamente read-only.
- Ventana principal: `2026-11-26` a `2026-12-01` (5 capturas en `precios`; documentar ausencia de `2026-11-28` sin materializar tablas); línea base: `2026-11-15` a `2026-12-01` (13 capturas).
- Lista de links: **estrictamente `dt = 2026-12-01`** (0 filas de otras fechas); muestra de control `n = 40` (`10` por cadena, semilla fija `20261201`).
- Cero llamadas HTTP durante la auditoría; no modificar `rust-ingestor/`, `scripts/`, `requirements.lock.txt`, `.venv/`, fixtures productivos ni `state/tottus_ean_cache.json`.
- Paleta fija por cadena (`plazavea`: `#D62728`, `metro`: `#E69F00`, `wong`: `#2CA02C`, `tottus`: `#1F77B4`), gráficos PNG 300 DPI, `make verify` en verde.

## Review Focus
- **Falabella/Tottus precios con comas o `normalPrice` ausente:** cadenas como `"1,299.50"`, `eventPrice < internetPrice`, y el relleno esperado `precios.list_price == precios.selling_price` cuando `bronze.list_price IS NULL` (`scripts/tables.py:322`) no deben marcarse como errores de extracción (pinneado en Task 1).
- **MAD degenerado (`MAD == 0`):** departamentos o grupos de `equivalentes` donde >50 % de los SKUs comparten el mismo precio no deben dividir por cero; `modified_z_scores_log` debe devolver `None` en esos grupos y degradar limpiamente a regla IQR/razón (pinneado en Task 2).
- **Frontera del clasificador de `precio_por_unidad_base`:** debe distinguir sin confusión `typo_unidad_retailer` (`Harina 1 g`, `Quitamanchas 3.785 ml`, `Pisco 1.75ml`), `bug_parser_multipack` (`Caja 200 Sobres de 1 gr c/u`), `bug_parser_dosis_mg` (`Zinc 30Mg 100Tab`) y `formato_pequeno_legitimo` (`Azafrán 0.375 g`, `Sérum 30ml`, `Aceite Esencial 5ml`) (pinneado en Task 2).
- **Deduplicación multi-alerta y filtro estricto de hoy (`2026-12-01`):** un SKU que dispara dos alertas (`UNITARIO_EXTREMO` + `SALTO_TEMPORAL`) debe aparecer una sola vez bajo su prioridad más alta (`P0 > P1 > CONTROL`) con etiquetas concatenadas, y cualquier SKU activo el `2026-11-30` pero ausente el `2026-12-01` debe quedar excluido (pinneado en Task 4).
- **`es_marketplace IS NULL` y `product_url` vacío/nulo:** filas con `es_marketplace IS NULL` deben reportarse explícitamente como `desconocido` (nunca fusionarse silenciosamente con marketplace), y filas sin `product_url` deben etiquetarse como `SIN_URL` en vez de emitir enlaces Markdown rotos (pinneado en Task 3 y Task 4).

---

### Task 1: Re-parser independiente de `raw_payload` Bronze y verificador `Bronze → precios`

**Files:**
- Create: `analisis/auditoria_extraccion_lib.py`
- Test: `tests/test_auditoria_extraccion_precios.py`

**Interfaces:**
- Consumes: esquema Bronze Parquet (`retailer`, `sku_id`, `seller_id`, `list_price`, `selling_price`, `card_price`, `measurement_unit`, `unit_multiplier`, `raw_payload`, `availability_status`, `scraped_at`) y tabla `precios` (`dt`, `retailer`, `sku_id`, `list_price`, `selling_price`, `card_price`, `seller_id`, `es_marketplace`).
- Produces:
  - `ParsedPayloadPrices(list_price: float | None, selling_price: float | None, unit_multiplier: float | None, measurement_unit: str | None, seller_found: bool, parse_error: str | None)` (dataclass)
  - `parse_bronze_payload_prices(retailer: str, sku_id: str, seller_id: str | None, raw_payload: str | None) -> ParsedPayloadPrices`
  - `audit_bronze_vs_precios(con: duckdb.DuckDBPyConnection, bronze_dt_dir: Path, target_dt: str = "2026-12-01", tol: float = 0.01) -> dict[str, Any]`

- [ ] **Step 1: Write the failing tests for Bronze payload re-parsing and `Bronze → precios` diff**

En `tests/test_auditoria_extraccion_precios.py`, escribir pruebas unitarias que fijen:
- `test_parse_vtex_payload_extracts_seller_prices_and_multiplier`: payload VTEX con 2 sellers (`"1"` y `"mkt"`), verifica `list_price`, `selling_price`, `unit_multiplier=0.1`, `measurement_unit="kg"`, `seller_found=True`.
- `test_parse_falabella_payload_handles_commas_event_price_and_missing_normal`: payload Tottus con `"internetPrice": ["1,299.50"]`, `"eventPrice": ["1,199.00"]`, sin `"normalPrice"` → `selling_price == 1199.0`, `list_price is None`, `parse_error is None`.
- `test_audit_bronze_vs_precios_ignores_expected_list_price_fill_and_flags_real_mismatch`: crea un DuckDB en memoria con `precios` y un Parquet Bronze temporal en `tmp_path` con 3 filas: (a) Tottus con `bronze.list_price=None` y `precios.list_price == selling_price` (0 discrepancias), (b) Wong con `raw_payload.Price=49.90` pero `precios.selling_price=4990.0` (detecta discrepancia real), (c) fila `selling_price > list_price + 0.01` (detecta inversión).

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_auditoria_extraccion_precios.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'analisis.auditoria_extraccion_lib'`

- [ ] **Step 3: Implement `ParsedPayloadPrices`, `parse_bronze_payload_prices`, and `audit_bronze_vs_precios` in `analisis/auditoria_extraccion_lib.py`**

Implementar:
- `parse_bronze_payload_prices`: para VTEX (`plazavea`, `metro`, `wong`) busca `items[].itemId == sku_id`, seller por `sellerId == seller_id` (fallback `sellerDefault=True` o primero), extrae `commertialOffer.ListPrice`, `commertialOffer.Price`, `measurementUnit`, `unitMultiplier`. Para `tottus` recorre `prices[]`, limpia comas (`"1,299.50" -> 1299.50`), extrae `normalPrice`, `min(eventPrice, internetPrice)` (fallback `normalPrice`).
- `audit_bronze_vs_precios`: deduplica Bronze por `(retailer, sku_id)` tomando el `scraped_at` más reciente con `availability_status != 'out_of_stock'` (espejando `scripts/tables.py:259-288`), re-parsea en streaming (`fetchmany(2000)`) para acotar RAM, cuenta filas auditadas, discrepancias `payload vs bronze`, discrepancias `bronze vs precios` (ignorando el relleno `bronze.list_price is None and precios.list_price == precios.selling_price`), inversiones (`selling > list + tol`, `card > selling + tol`, `selling <= 0`), y devuelve resumen por cadena + lista de discrepancias con `(retailer, sku_id, campo, valor_payload, valor_bronze, valor_precios)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_auditoria_extraccion_precios.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add analisis/auditoria_extraccion_lib.py tests/test_auditoria_extraccion_precios.py
git commit -m "feat(analisis): add Bronze raw_payload re-parser and Bronze-vs-precios fidelity audit"
```

---

### Task 2: Detector estadístico robusto (`z_MAD`/IQR + Wilson CI) y clasificador determinístico de causas raíz

**Files:**
- Modify: `analisis/auditoria_extraccion_lib.py`
- Modify: `tests/test_auditoria_extraccion_precios.py`

**Interfaces:**
- Consumes: registros de `precio_unitario` / `precios` con `raw_name`, `departamento`, `category_path`, `selling_price`, `precio_por_unidad_base`, `medida_base`, `factor_base`, `unidades`, `es_marketplace`.
- Produces:
  - `modified_z_scores_log(values: list[float]) -> list[float | None]`
  - `iqr_upper_fence(values: list[float], k: float = 3.0) -> float | None`
  - `wilson_ci(successes: int, total: int, z: float = 1.959963984540054) -> tuple[float, float]`
  - `classify_unit_price_anomaly(raw_name: str, selling_price: float, precio_por_unidad_base: float, medida_base: str | None, factor_base: float | None, unidades: int | None) -> tuple[str, str]` — devuelve `(causa_code, explicacion)` donde `causa_code` ∈ `{"typo_unidad_retailer", "bug_parser_multipack", "bug_parser_dosis_mg", "formato_pequeno_legitimo", "precio_unitario_revision"}`
  - `classify_absolute_high_price(raw_name: str, departamento: str | None, category_path: str | None, selling_price: float, es_marketplace: bool | None) -> tuple[str, str]` — devuelve `(causa_code, explicacion)` donde `causa_code` ∈ `{"marketplace_extremo", "marketplace_absurdo", "lujo_o_electro_legitimo", "mal_categorizado", "canal_propio_revision"}`

- [ ] **Step 1: Write the failing tests for robust statistics and root-cause classifiers**

Agregar en `tests/test_auditoria_extraccion_precios.py`:
- `test_modified_z_scores_log_handles_degenerate_mad_zero`: lista `[10.0, 10.0, 10.0, 10.0, 999.0]` (donde `MAD == 0`) → devuelve `[None, None, None, None, None]` sin `ZeroDivisionError`; y lista con dispersión `[10.0, 12.0, 15.0, 18.0, 20.0, 5000.0]` → último elemento `> 3.5`.
- `test_wilson_ci_bounds`: `wilson_ci(38, 40)` devuelve tupla `(lo, hi)` con `0.83 < lo < 0.85` y `0.98 < hi < 0.995`; `wilson_ci(0, 0)` devuelve `(0.0, 0.0)`.
- `test_classify_unit_price_anomaly_all_four_root_causes`: verifica los 5 casos reales observados:
  - `"Harina de Arroz Costeño 1 g"`, `9.9`, `9900.0`, `"kg"`, `0.001`, `1` → `"typo_unidad_retailer"`
  - `"Quitamanchas Líquido Sapolio Ropa Color 3.785 ml"`, `34.9`, `9220.6`, `"L"`, `0.003785`, `1` → `"typo_unidad_retailer"`
  - `"Pisco CUATRO GALLOS Italia Botella 1.75ml"`, `79.9`, `45657.1`, `"L"`, `0.00175`, `1` → `"typo_unidad_retailer"`
  - `"Endulzante Con Sucralosa Cuisine&Co Caja 200 Sobres de 1 gr c/u"`, `33.2`, `33200.0`, `"kg"`, `0.001`, `1` → `"bug_parser_multipack"`
  - `"Zinc 30Mg Mason Natural 100Tab"`, `63.9`, `2130000.0`, `"kg"`, `3e-05`, `1` → `"bug_parser_dosis_mg"`
  - `"Azafrán Hebra Carmencita Contenido 0.375 g"`, `25.9`, `69066.7`, `"kg"`, `0.000375`, `1` → `"formato_pequeno_legitimo"`
  - `"Sérum Facial ISDIN 30ml"`, `299.9`, `9996.7`, `"L"`, `0.03`, `1` → `"formato_pequeno_legitimo"`
- `test_classify_absolute_high_price_separates_miscategorized_luxury_and_marketplace`:
  - `"Shampoo Head & Shoulders 180ml"`, `"Cuidado Personal y Salud"`, `9899.0`, `es_marketplace=True` → `"marketplace_absurdo"`
  - `"Cama Europea Pocket Max King..."`, `"Higiene, Salud y Belleza"`, `"/Higiene, Salud y Belleza/Cuidado Facial y Corporal/Cremas Corporales/"`, `1399.0`, `es_marketplace=False` → `"mal_categorizado"`
  - `"Vino Tinto Tempranillo Vega Sicilia Único 750ml"`, `"Cervezas, Vinos y Licores"`, `4399.0`, `es_marketplace=False` → `"lujo_o_electro_legitimo"`

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_auditoria_extraccion_precios.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Implement statistical helpers and deterministic classifiers in `analisis/auditoria_extraccion_lib.py`**

Implementar usando solo `math`, `statistics`, `re` (stdlib puro):
- `modified_z_scores_log`: transforma `math.log10(v)` para `v > 0`, calcula mediana y `MAD = median(|x - med|)`; si `MAD == 0`, retorna `[None] * len(values)`; de lo contrario `0.6745 * (x - med) / MAD`.
- `iqr_upper_fence`: cuartiles `Q1`/`Q3` por interpolación lineal (`n >= 4`), retorna `Q3 + k * (Q3 - Q1)`.
- `wilson_ci`: fórmula exacta de Wilson para proporciones.
- `classify_unit_price_anomaly`: reglas explícitas ordenadas por precedencia: (1) `bug_parser_dosis_mg` (regex `\b\d+(?:[.,]\d+)?\s*mg\b` + indicadores suplemento/tableta/cápsula/tab/vitamina/zinc/magnesio/omega/nicotina y `factor_base <= 0.005`), (2) `bug_parser_multipack` (regex `\b(\d{2,3})\s*(?:sobres?|bolsitas?|sachets?|unidades?|un|tab|caps)` + `factor_base <= 0.01` y `(unidades or 1) == 1`), (3) `typo_unidad_retailer` (patrones conocidos de escala ×1000: `1\s*g\b` en harina/arroz/azúcar/avena/sal, `3[.,]785\s*ml`, `1[.,]75\s*ml`, `1\s*ml` en bebidas/licores/limpieza), (4) `formato_pequeno_legitimo` (azafrán/especia `<= 5 g`, sérum/contorno/ampolla/gotas/aceite esencial/pipeta/fotoprotector/uñas `<= 50 ml o g`), (5) fallback `"precio_unitario_revision"`.
- `classify_absolute_high_price`: distingue marketplace (`marketplace_absurdo` si producto de consumo masivo cotidiano como shampoo/jabón/arroz/leche/galleta/detergente `>= S/ 500`, si no `marketplace_extremo`), canal propio `mal_categorizado` (colchón/cama/horno/electro dentro de Higiene/Belleza/Abarrotes), `lujo_o_electro_legitimo` (vinos/whisky/cognac/champagne/electrohogar/packs electrohogar), y fallback `canal_propio_revision`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_auditoria_extraccion_precios.py -v`
Expected: PASS (all Task 1 + Task 2 tests pass)

- [ ] **Step 5: Commit**

```bash
git add analisis/auditoria_extraccion_lib.py tests/test_auditoria_extraccion_precios.py
git commit -m "feat(analisis): add robust MAD/IQR/Wilson stats and deterministic price anomaly classifiers"
```

---

### Task 3: Consultas forenses DuckDB (solo lectura) para los 5 ejes de auditoría

**Files:**
- Modify: `analisis/auditoria_extraccion_lib.py`
- Modify: `tests/test_auditoria_extraccion_precios.py`

**Interfaces:**
- Consumes: conexión DuckDB solo lectura con vistas `precios`, `productos`, `fichas`, `precio_unitario`, `equivalentes`, `mismo_producto`, `bridge_sku_trade_item`, `auditoria_ofertas_30d`, más clasificadores de Task 2.
- Produces:
  - `run_duckdb_forensics(con: duckdb.DuckDBPyConnection, window_start: str = "2026-11-26", target_dt: str = "2026-12-01") -> dict[str, Any]` — devuelve diccionario estructurado con las 6 claves:
    - `"cobertura"`: fechas disponibles, conteos por `(dt, retailer, canal)` distinguiendo `propio` / `marketplace` / `desconocido` (`es_marketplace IS NULL`), huecos detectados (`2026-11-28` si falta).
    - `"absolutos"`: resumen por canal/cadena de umbrales (`>= 500`, `>= 1000`, `>= 3000`), lista clasificada de extremos canal propio (`>= 500` o `|z_MAD| > 3.5` intra-departamento en `target_dt`) y top marketplace extremo (`>= 3000` en `target_dt`).
    - `"precio_unitario"`: resumen por `(causa_code, retailer)` de `precio_por_unidad_base >= 500` en `target_dt` (canal propio), outliers dentro de `equivalentes` (`|z_MAD| > 3.5` por `group_code`, sin mezclar `medida_base`), y sensibilidad (mediana/P99 antes vs. después de excluir errores clasificados).
    - `"al_peso"`: inventario de SKUs canal propio en `target_dt` con `unit_multiplier IS NOT NULL AND unit_multiplier != 1.0`, agrupado por `(retailer, measurement_unit, unit_multiplier)` con cuantiles de `selling_price` y cruce contra `fichas.al_peso`/`factor_base`.
    - `"dinamica_y_brechas"`: saltos intra-SKU `max/min >= 2.0` en `[window_start, target_dt]` (y relación vs. mediana histórica `>= 2026-11-15`), brechas `max/min > 2.0` en `mismo_producto` el `target_dt` (desagregadas por cada cadena con su `sku_id` y `product_url`), y conteo diario de `auditoria_ofertas_30d` (`n_obs_30d >= 10` vs. alertas ficticias).
    - `"cifras"`: diccionario plano `{clave: valor}` con todas las métricas escalares para trazabilidad del reporte Markdown.

- [ ] **Step 1: Write the failing tests for DuckDB forensic queries**

En `tests/test_auditoria_extraccion_precios.py`, crear un fixture `synthetic_duckdb` en memoria con las vistas mínimas (`precios`, `productos`, `fichas`, `precio_unitario`, `equivalentes`, `mismo_producto`, `bridge_sku_trade_item`, `auditoria_ofertas_30d`) y escribir:
- `test_run_duckdb_forensics_separates_null_marketplace_as_desconocido`: inserta una fila con `es_marketplace = NULL` y verifica que `res["cobertura"]` la contabiliza bajo `"desconocido"` y NO dentro de `"marketplace"` ni `"propio"`.
- `test_run_duckdb_forensics_detects_unit_price_al_peso_jumps_and_gaps`: inserta casos sintéticos de: (a) `Harina 1 g` (`precio_por_unidad_base = 9900`), (b) SKU `al_peso` con `unit_multiplier = 0.1`, (c) SKU con salto `3.0×` entre `2026-11-29` y `2026-12-01`, (d) producto en `mismo_producto` con brecha `2.5×` entre `plazavea` y `wong` el `2026-12-01` → verifica que cada sección de `run_duckdb_forensics` los detecta y pobla `"cifras"`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_auditoria_extraccion_precios.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Implement `run_duckdb_forensics` in `analisis/auditoria_extraccion_lib.py`**

Implementar consultas DuckDB parametrizadas, sin `SELECT *` ambiguos y sin mezclar unidades (`GROUP BY group_code, medida_base`), integrando los clasificadores de Task 2 y calculando sensibilidad de cuantiles (P50/P95/P99 de `precio_por_unidad_base` crudo vs. depurado de `typo_unidad_retailer` + `bug_parser_*`).

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_auditoria_extraccion_precios.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add analisis/auditoria_extraccion_lib.py tests/test_auditoria_extraccion_precios.py
git commit -m "feat(analisis): add read-only DuckDB forensic queries for 5 price audit axes"
```

---

### Task 4: Constructor de la lista de revisión manual + muestra estratificada de control (exclusivo `2026-12-01`)

**Files:**
- Modify: `analisis/auditoria_extraccion_lib.py`
- Modify: `tests/test_auditoria_extraccion_precios.py`

**Interfaces:**
- Consumes: salidas de `audit_bronze_vs_precios` (Task 1) y `run_duckdb_forensics` (Task 3), más conexión DuckDB read-only para el universo activo en `target_dt = "2026-12-01"`.
- Produces:
  - `ReviewRow` (dataclass con las 19 columnas del spec: `prioridad`, `categoria_alerta`, `retailer`, `canal`, `sku_id`, `raw_name`, `departamento`, `list_price`, `selling_price`, `card_price`, `precio_unitario`, `medida_base`, `factor_base`, `unit_multiplier`, `causa_probable`, `product_url`, `precio_web_observado=""`, `coincide_web=""`, `comentario=""`)
  - `sample_control_skus(con: duckdb.DuckDBPyConnection, target_dt: str = "2026-12-01", exclude_keys: set[tuple[str, str]] | None = None, per_retailer: int = 10, seed: int = 20261201) -> list[ReviewRow]`
  - `build_today_review_list(con: duckdb.DuckDBPyConnection, bronze_audit: dict[str, Any], forensics: dict[str, Any], target_dt: str = "2026-12-01", seed: int = 20261201) -> list[ReviewRow]`
  - `write_review_list_csv(rows: list[ReviewRow], path: Path) -> None`
  - `write_review_list_md(rows: list[ReviewRow], path: Path, target_dt: str = "2026-12-01") -> None`

- [ ] **Step 1: Write the failing tests for today-only filtering, deduplication, control stratification, and missing URLs**

Agregar en `tests/test_auditoria_extraccion_precios.py`:
- `test_build_today_review_list_excludes_non_today_skus_and_deduplicates_priority`: un SKU que solo existió en `2026-11-30` queda fuera; un SKU activo hoy que dispara `UNITARIO_EXTREMO` (P0) y `SALTO_TEMPORAL` (P1) aparece exactamente una vez con `prioridad == "P0"` y `categoria_alerta` conteniendo ambas etiquetas separadas por `|`.
- `test_sample_control_skus_is_deterministic_and_stratified`: con semilla `20261201`, dos llamadas devuelven exactamente los mismos `sku_id` por cadena, respetando `exclude_keys` y cubriendo múltiples cuartiles de precio.
- `test_write_review_list_md_handles_missing_url_without_broken_link`: fila con `product_url=""` o `None` se renderiza como `SIN_URL` (nunca `[ver]()`) y escapa pipes `|` en `raw_name`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest tests/test_auditoria_extraccion_precios.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Implement `ReviewRow`, `sample_control_skus`, `build_today_review_list`, `write_review_list_csv`, and `write_review_list_md` in `analisis/auditoria_extraccion_lib.py`**

Reglas exactas de selección para `build_today_review_list` (siempre haciendo `INNER JOIN` contra `precios WHERE dt = target_dt` para garantizar 100 % presencia hoy):
- **P0:** todas las discrepancias Bronze vs. `precios` (hasta 25), todos los extremos absolutos canal propio `>= S/ 1,000` + todos los `mal_categorizado` detectados, top `15` de `marketplace_absurdo`/`marketplace_extremo` (`>= S/ 3,000`), y hasta `30` de `UNITARIO_EXTREMO` (priorizando `typo_unidad_retailer`, `bug_parser_multipack`, `bug_parser_dosis_mg` y muestra de `formato_pequeno_legitimo`).
- **P1:** hasta `20` SKUs `AL_PESO_MULTIPLIER` (balanceados entre `plazavea`, `metro`, `wong` y distintos `unit_multiplier`), hasta `20` SKUs con `SALTO_TEMPORAL >= 2.0×` activos hoy, y todos los pares/tiendas de `BRECHA_MISMO_PRODUCTO > 2.0×` activos hoy (hasta `25` filas).
- **CONTROL:** `sample_control_skus(..., per_retailer=10, seed=20261201)` excluyendo SKUs ya incluidos en P0/P1, estratificados en 4 cuartiles de `selling_price` por cadena (canal propio).

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/pytest tests/test_auditoria_extraccion_precios.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add analisis/auditoria_extraccion_lib.py tests/test_auditoria_extraccion_precios.py
git commit -m "feat(analisis): add today-only URL review list builder and stratified control sampler"
```

---

### Task 5: Orquestador CLI, gráficos 300 DPI, auditor de cifras y primera ejecución real

**Files:**
- Create: `analisis/auditoria_extraccion_precios.py`
- Create: `analisis/auditar_cifras_extraccion.py`
- Modify: `tests/test_auditoria_extraccion_precios.py`
- Generated outputs:
  - `docs/analisis/assets/auditoria_extraccion_2026-12-01.json`
  - `docs/analisis/assets/fig_aud01_distribucion_canal.png`
  - `docs/analisis/assets/fig_aud02_causas_precio_unitario.png`
  - `docs/analisis/assets/fig_aud03_al_peso_y_saltos.png`
  - `docs/analisis/lista-revision-links-2026-12-01.md`
  - `docs/analisis/assets/lista-revision-links-2026-12-01.csv`

**Interfaces:**
- Consumes: `audit_bronze_vs_precios`, `run_duckdb_forensics`, `build_today_review_list`, `write_review_list_csv`, `write_review_list_md` desde `analisis/auditoria_extraccion_lib.py`.
- Produces:
  - `analisis/auditoria_extraccion_precios.py` CLI (`--db`, `--bronze-dir`, `--target-dt 2026-12-01`, `--window-start 2026-11-26`, `--out-dir docs/analisis`)
  - `analisis/auditar_cifras_extraccion.py` CLI que valida: (1) cada etiqueta `<!-- cifra:CLAVE=VALOR -->` en el reporte coincide con `auditoria_extraccion_2026-12-01.json`, (2) todas las figuras PNG y enlaces CSV/MD referenciados existen, (3) el 100 % de los `(retailer, sku_id)` del CSV de links existe en `precios` con `dt = DATE '2026-12-01'` (0 filas de otras fechas) y sin duplicados.

- [ ] **Step 1: Write the failing test for `auditar_cifras_extraccion.py`**

Agregar en `tests/test_auditoria_extraccion_precios.py`:
- `test_auditar_cifras_extraccion_detects_mismatch_and_non_today_csv_row`: verifica que el validador retorna código `0` cuando reporte/JSON/CSV son consistentes con `dt = 2026-12-01`, y retorna código `1` si (a) una cifra discrepa o (b) una fila del CSV no está presente el `2026-12-01`.

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_auditoria_extraccion_precios.py::test_auditar_cifras_extraccion_detects_mismatch_and_non_today_csv_row -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `analisis/auditoria_extraccion_precios.py` and `analisis/auditar_cifras_extraccion.py`**

Generar 3 gráficos 300 DPI con la paleta fija por cadena:
- `fig_aud01_distribucion_canal.png`: distribución log10 de `selling_price` (`2026-12-01`) separando canal propio vs. marketplace y marcando umbrales `S/ 500`, `S/ 1,000`, `S/ 3,000`.
- `fig_aud02_causas_precio_unitario.png`: desglose de `precio_por_unidad_base >= S/ 500` por causa raíz (`typo_unidad_retailer`, `bug_parser_multipack`, `bug_parser_dosis_mg`, `formato_pequeno_legitimo`) y cadena + comparación P95/P99 antes y después de depurar errores.
- `fig_aud03_al_peso_y_saltos.png`: panel doble con (izquierda) distribución de precios `al_peso` por `unit_multiplier` y cadena, y (derecha) saltos `>= 2.0×` en `26 nov – 01 dic` y evolución diaria de `auditoria_ofertas_30d`.

- [ ] **Step 4: Run pytest and execute full audit pipeline on real data**

Run:
```bash
.venv/bin/pytest tests/test_auditoria_extraccion_precios.py -v
~/.local/share/venvs/retail-analisis/bin/python analisis/auditoria_extraccion_precios.py
```
Expected: pytest PASS; CLI imprime resumen limpio con conteo de filas Bronze auditadas, discrepancias, causas raíz y cantidad exacta de links exportados en `docs/analisis/lista-revision-links-2026-12-01.md` y `.csv`.

- [ ] **Step 5: Commit**

```bash
git add analisis/auditoria_extraccion_precios.py analisis/auditar_cifras_extraccion.py tests/test_auditoria_extraccion_precios.py docs/analisis/assets/auditoria_extraccion_2026-12-01.json docs/analisis/assets/fig_aud01_distribucion_canal.png docs/analisis/assets/fig_aud02_causas_precio_unitario.png docs/analisis/assets/fig_aud03_al_peso_y_saltos.png docs/analisis/lista-revision-links-2026-12-01.md docs/analisis/assets/lista-revision-links-2026-12-01.csv
git commit -m "feat(analisis): run forensic price extraction audit and export 2026-12-01 URL review list"
```

---

### Task 6: Revisión técnica paralela con agentes `va-data-ai` (`dispatching-parallel-agents`)

**Files:**
- Review & refine (según hallazgos): `analisis/auditoria_extraccion_lib.py`, `analisis/auditoria_extraccion_precios.py`, `tests/test_auditoria_extraccion_precios.py`

**Interfaces:**
- Consumes: código de auditoría, JSON `auditoria_extraccion_2026-12-01.json`, CSV/MD de links de `2026-12-01` y hallazgos observados en datos reales.
- Produces: dictamen técnico de 4 especialistas + correcciones aplicadas y re-ejecución verificada.

- [ ] **Step 1: Despachar en paralelo los 4 agentes `va-data-ai` (todos en modo solo lectura sobre los archivos generados)**
  - `va-data-engineer`: audita el re-parseo `raw_payload` VTEX/Falabella, deduplicación por `scraped_at`, tratamiento de `unit_multiplier`, `card_price` en centavos y mapeo `es_marketplace` frente a `rust-ingestor` y `scripts/tables.py`.
  - `va-sql-pro`: audita todas las consultas DuckDB en `auditoria_extraccion_lib.py` (duplicados en *joins*, particiones de fecha, manejo de nulos y mezcla de unidades en `equivalentes`).
  - `va-data-scientist`: valida `z_MAD` en escala logarítmica, regla IQR, estratificación de la muestra de control (`n = 40`, IC de Wilson) y rigor de las skills `exploratory-data-analysis` y `statistical-analysis`.
  - `va-data-analyst`: audita la taxonomía de causas raíz, legibilidad de los gráficos y utilidad práctica de `lista-revision-links-2026-12-01.md` / `.csv` para que el usuario verifique manualmente los links en el navegador.

- [ ] **Step 2: Incorporar hallazgos relevantes con pruebas TDD y re-ejecutar el pipeline**

Run:
```bash
.venv/bin/pytest tests/test_auditoria_extraccion_precios.py -v
~/.local/share/venvs/retail-analisis/bin/python analisis/auditoria_extraccion_precios.py
```
Expected: todos los tests verdes y JSON/figuras/CSV/MD regenerados de forma determinística.

- [ ] **Step 3: Commit de refinamientos (si hubo cambios)**

```bash
git add analisis/ tests/test_auditoria_extraccion_precios.py docs/analisis/
git commit -m "fix(analisis): address va-data-ai review findings in price extraction audit"
```

---

### Task 7: Reporte forense Markdown auditado y verificación final

**Files:**
- Create: `docs/analisis/auditoria-extraccion-precios-2026-12-01.md`

**Interfaces:**
- Consumes: `docs/analisis/assets/auditoria_extraccion_2026-12-01.json`, las 3 figuras PNG y `docs/analisis/lista-revision-links-2026-12-01.md` / `.csv`.
- Produces: reporte ejecutivo y forense completo con etiquetas `<!-- cifra:CLAVE=VALOR -->` verificadas por `analisis/auditar_cifras_extraccion.py` y enlace directo a la lista de revisión web de hoy (`2026-12-01`).

- [ ] **Step 1: Redactar `docs/analisis/auditoria-extraccion-precios-2026-12-01.md`**

Estructura obligatoria:
1. Resumen ejecutivo (veredicto directo: ¿están bien extraídos los precios y de dónde salen exactamente los `4k`–`7k`+?).
2. Metodología, ventana (`2026-11-26`–`2026-12-01`, hueco `28 nov` documentado) y trazabilidad `Bronze → precios`.
3. Análisis por eje (Absolutos propio vs. marketplace, `precio_por_unidad_base` y `equivalentes` con sensibilidad antes/después, `al_peso`/`unit_multiplier`, saltos temporales y `mismo_producto`), incrustando las 3 figuras PNG y usando `<!-- cifra:CLAVE=VALOR -->` en cada número clave.
4. Guía de verificación manual de hoy (`2026-12-01`) enlazando a `lista-revision-links-2026-12-01.md` y `assets/lista-revision-links-2026-12-01.csv`, explicando cómo usar la muestra de control (`n = 40`, IC de Wilson 95 %).
5. Recomendaciones priorizadas (separando: filtros de consulta, reglas en `fichas.py` y verificación web pendiente antes de tocar `rust-ingestor`).

- [ ] **Step 2: Ejecutar auditoría automática de cifras, enlaces y fecha exclusiva `2026-12-01`**

Run:
```bash
~/.local/share/venvs/retail-analisis/bin/python analisis/auditar_cifras_extraccion.py
```
Expected: `Auditoría extracción OK: ... cifras verificadas, figuras presentes, 100% links activos en 2026-12-01.` (exit code 0)

- [ ] **Step 3: Ejecutar verificación completa del repositorio (`verification-before-completion`)**

Run:
```bash
make verify
```
Expected: `verify-rust` y `verify-py` (`.venv/bin/pytest -q`) en verde sin regresiones.

- [ ] **Step 4: Commit local final (sin tocar `state/tottus_ean_cache.json`)**

```bash
git add docs/analisis/auditoria-extraccion-precios-2026-12-01.md
git commit -m "docs(analisis): publish audited forensic report for price extraction (2026-12-01)"
```
