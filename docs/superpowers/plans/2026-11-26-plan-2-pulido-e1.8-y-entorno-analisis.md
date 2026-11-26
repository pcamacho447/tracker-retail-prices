# Plan 2: Pulido de E1.8, Marcas Propias y Formalización del Entorno de Análisis Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Depurar la vista Gold `mismo_producto` excluyendo marketplace y garantizando 1 precio representativo por tienda/producto, formalizar las marcas propias y consolidar submarcas en `config/matching/marcas.json`, habilitar el flujo de resolución de las 450 abstenciones N3 de Tottus y crear el target `make analisis` con venv persistente sin alterar `requirements.lock.txt`.

**Architecture:** Se ajusta la vista `mismo_producto` en `scripts/historial.py` mediante una CTE previa que filtra `NOT coalesce(p.es_marketplace, false)` y agrega `min(p.selling_price)` por `(dt, trade_item_id, retailer)`. Se enriquece `config/matching/marcas.json` con metadato `"marcas_propias"` y reglas de mapeo de submarcas de retail (`bellsfrescos -> bells`, `tottusxplend -> tottus`). Se amplía `scripts/matching/revisar.py` para permitir filtrado directo por tienda y estado de conflicto en la cola humana. Se formaliza `analisis/requirements.txt` y se añade `make analisis` al `Makefile` para correr notebooks de forma desatendida sobre `/home/balonzifer/.local/share/venvs/retail-analisis`.

**Tech Stack:** Python 3.12, DuckDB 2.0.0, PostgreSQL 14, Make, `uv`.

**Spec:** Hallazgos del reporte en `docs/analisis/reporte-precios-retail-pe.md` (§ 1.1 y § 1.2), diseño de identidad canónica E1.8.

## Global Constraints

- No tocar `requirements.lock.txt` bajo ninguna circunstancia. El entorno base de producción se mantiene minimalista (DuckDB + Polars + PyArrow).
- `config/matching/marcas.json` es parte de las reglas hashed de matching; cualquier adición debe pasar por `compute_rules_hash()` y pruebas unitarias de `scripts/matching/extractor.py`.
- No alterar registros históricos de `trade_item` ya validados por decisiones humanas (`decision_type = 'H'`).

## Review Focus

1. Vista `mismo_producto` que cuenta ofertas de marketplace de Plaza Vea distorsionando la brecha porcentual contra supermercados propios.
2. Múltiples SKUs del mismo retailer (variantes de presentación o duplicados locales) inflando `count(*)` en `mismo_producto` en lugar de representar tiendas distintas.
3. Submarcas de retail (`bellsseleccion`, `cuisineco`, etc.) tratadas como marcas independientes en `equivalentes`, impidiendo medir el ahorro de marca blanca.
4. Desbordamiento de memoria al ejecutar `make analisis` con Jupyter headless sobre bases históricas completas.
5. Incompatibilidad de argumentos en `revisar.py` al filtrar por retailer específico.

---

### Task 1: Exclusión de marketplace y deduplicación por retailer en la vista Gold `mismo_producto`

**Files:**
- Modify: `scripts/historial.py:270-320`
- Test: `tests/test_historial_mismo_producto_marketplace.py`

**Interfaces:**
- Consumes: Tabla `precios` con columna `es_marketplace: bool`, tabla `bridge_sku_trade_item`, tabla `dim_trade_item`.
- Produces: Vista `mismo_producto` donde `n_tiendas = count(DISTINCT retailer)` sobre canal propio exclusivamente, y `precio_min`/`precio_max` reflejan el precio mínimo por cadena sin mezclar vendedores terceros.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_historial_mismo_producto_marketplace.py
import duckdb
from scripts.historial import open_historial

def test_mismo_producto_excludes_marketplace_and_deduplicates(tmp_path):
    # Crear duckdb temporal con mock de precios con 1 sku propio y 1 marketplace
    con = duckdb.connect(":memory:")
    con.execute("""
    CREATE TABLE precios (
        dt DATE, retailer VARCHAR, sku_id VARCHAR, selling_price DOUBLE, es_marketplace BOOLEAN
    );
    CREATE TABLE bridge_sku_trade_item (
        retailer VARCHAR, sku_id VARCHAR, trade_item_id VARCHAR, match_method VARCHAR
    );
    CREATE TABLE dim_trade_item (
        trade_item_id VARCHAR, brand VARCHAR, commercial_description VARCHAR, estado VARCHAR
    );
    INSERT INTO dim_trade_item VALUES ('ti_1', 'GLORIA', 'Leche Gloria Entera 400g', 'VERIFICADO');
    INSERT INTO bridge_sku_trade_item VALUES 
        ('plazavea', 'sku_pv_propio', 'ti_1', 'N1'),
        ('plazavea', 'sku_pv_mkp', 'ti_1', 'N1'),
        ('metro', 'sku_met_1', 'ti_1', 'N1');
    INSERT INTO precios VALUES 
        ('2026-11-26', 'plazavea', 'sku_pv_propio', 4.20, false),
        ('2026-11-26', 'plazavea', 'sku_pv_mkp', 8.50, true),
        ('2026-11-26', 'metro', 'sku_met_1', 4.30, false);
    """)
    # Ejecutar la definición de vista
    from scripts.historial import define_mismo_producto_view
    define_mismo_producto_view(con)
    res = con.execute("SELECT n_tiendas, precio_max FROM mismo_producto WHERE trade_item_id = 'ti_1'").fetchone()
    assert res[0] == 2
    assert res[1] == 4.30  # No debe ser 8.50 del marketplace
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_historial_mismo_producto_marketplace.py -v`
Expected: FAIL

- [ ] **Step 3: Refactor `mismo_producto` view in `scripts/historial.py`**

Ajustar la consulta en `scripts/historial.py` para estructurar la CTE:
```sql
WITH per_retailer AS (
    SELECT
        p.dt,
        b.trade_item_id,
        any_value(ti.brand) AS marca_norm,
        any_value(ti.commercial_description) AS commercial_description,
        any_value(ti.estado) AS estado_trade_item,
        p.retailer,
        min(p.selling_price) AS retailer_price,
        count(*) AS skus_tienda,
        list(DISTINCT b.match_method) AS metodos_tienda
    FROM precios p
    JOIN bridge_sku_trade_item b USING (retailer, sku_id)
    JOIN dim_trade_item ti ON ti.trade_item_id = b.trade_item_id
    WHERE p.selling_price IS NOT NULL
      AND p.selling_price > 0
      AND NOT COALESCE(p.es_marketplace, false)
    GROUP BY p.dt, b.trade_item_id, p.retailer
)
SELECT
    dt,
    trade_item_id,
    any_value(marca_norm) AS marca_norm,
    any_value(commercial_description) AS descripcion_canonica,
    any_value(estado_trade_item) AS estado_trade_item,
    count(DISTINCT retailer) AS n_tiendas,
    CAST(sum(skus_tienda) AS BIGINT) AS n_skus,
    list(DISTINCT retailer ORDER BY retailer) AS tiendas,
    list_sort(list_distinct(flatten(list(metodos_tienda)))) AS niveles_match,
    min(retailer_price) AS precio_min,
    max(retailer_price) AS precio_max,
    ROUND((max(retailer_price) - min(retailer_price)) / NULLIF(min(retailer_price), 0) * 100.0, 2) AS brecha_pct,
    false AS tiene_conflicto_ficha
FROM per_retailer
GROUP BY dt, trade_item_id
HAVING count(DISTINCT retailer) >= 2
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_historial_mismo_producto_marketplace.py tests/test_historial.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/historial.py tests/test_historial_mismo_producto_marketplace.py
git commit -m "fix(historial): filter marketplace and deduplicate by retailer in mismo_producto view"
```

---

### Task 2: Declaración formal de `marcas_propias` y consolidación de submarcas en `config/matching/marcas.json`

**Files:**
- Modify: `config/matching/marcas.json`
- Modify: `scripts/matching/extractor.py`
- Test: `tests/test_matching_marcas_propias.py`

**Interfaces:**
- Consumes: Configuración JSON de marcas y alias.
- Produces: Mapeo de submarcas de retail hacia su marca paraguas (`bellsfrescos -> bells`, `bellsseleccion -> bells`, `tottusxplend -> tottus`), y lista accesible de marcas propias del mercado peruano (`marcas_propias`).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_matching_marcas_propias.py
import json
from pathlib import Path
from scripts.matching.extractor import extract_record_v1

def test_submarcas_retail_consolidation():
    config = json.loads(Path("config/matching/marcas.json").read_text())
    assert "marcas_propias" in config
    assert "bells" in config["marcas_propias"]
    assert "tottus" in config["marcas_propias"]
    assert config["submarcas"].get("bellsfrescos") == "bells"
    assert config["submarcas"].get("tottusxplend") == "tottus"

def test_extractor_resolves_retail_submarca():
    # Producto con marca Bell's Frescos debe normalizarse a bells
    res = extract_record_v1("Huevos Pardos Bell's Frescos 15 unidades", "plazavea", "HUEVOS")
    assert res.brand == "bells"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_matching_marcas_propias.py -v`
Expected: FAIL

- [ ] **Step 3: Update `config/matching/marcas.json` and `scripts/matching/extractor.py`**

Añadir `"marcas_propias": ["bells", "metro", "cuisineco", "maxima", "tottus", "preciouno", "wong", "homecare", "dest", "boreal"]` y las entradas en `"submarcas"` para `bellsfrescos`, `bellsseleccion`, `tottusxplend`. Auditar la presencia de productos de Wong vendidos en Metro dentro de Cencosud garantizando que la marca sea `wong` pero el retailer sea `metro`.

- [ ] **Step 4: Run test and verify rules hash consistency**

Run: `.venv/bin/pytest tests/test_matching_marcas_propias.py tests/test_matching_extractor.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add config/matching/marcas.json scripts/matching/extractor.py tests/test_matching_marcas_propias.py
git commit -m "feat(matching): declare private labels and consolidate retail subbrands in marcas.json"
```

---

### Task 3: Flujo de resolución para abstenciones N3 y auditoría de `codigo_con_conflicto`

**Files:**
- Modify: `scripts/matching/revisar.py:40-120`
- Create: `scripts/matching/auditar_conflictos.py`
- Test: `tests/test_matching_revisar_filtros.py`

**Interfaces:**
- Consumes: Tabla PostgreSQL `match_review_queue` con candidatos en estado `pending` (450 de Tottus con `reason = 'abstencion_n3'` y 3,193 `codigo_con_conflicto`).
- Produces: Filtro `--retailer` / `--reason` en `fetch_pending_queue` (`scripts/matching/revisar.py`) expuestos en `make revisar-cola RETAILER=tottus REASON=abstencion_n3` y script de auditoría rápida `make auditar-conflictos`.

- [ ] **Step 1: Write test for filtered review CLI**

```python
# tests/test_matching_revisar_filtros.py
from scripts.matching.revisar import fetch_pending_queue

def test_fetch_pending_queue_accepts_retailer_and_reason_filters():
    import inspect
    sig = inspect.signature(fetch_pending_queue)
    assert "retailer" in sig.parameters
    assert "reason" in sig.parameters
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_matching_revisar_filtros.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `--retailer` argument in `scripts/matching/revisar.py` and `scripts/matching/auditar_conflictos.py`**

Permitir pasar `--retailer tottus` a `revisar.py` para drenar sistemáticamente las 450 abstenciones N3 de Tottus. Crear `scripts/matching/auditar_conflictos.py` para listar con 1 comando cualquier divergencia entre GTINs de diferentes marcas.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_matching_revisar_filtros.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/matching/revisar.py scripts/matching/auditar_conflictos.py tests/test_matching_revisar_filtros.py
git commit -m "feat(matching): add retailer filtering to human review CLI and conflict audit script"
```

---

### Task 4: Formalización del entorno analítico persistente y target `make analisis`

**Files:**
- Create: `analisis/requirements.txt`
- Modify: `Makefile:100-115`
- Test: `tests/test_analisis_target.py`

**Interfaces:**
- Consumes: Entorno virtual `/home/balonzifer/.local/share/venvs/retail-analisis` y script `analisis/reporte_precios_retail_pe.py`.
- Produces: Comando `make analisis` que ejecuta el estudio completo, valida cifras contra el markdown y regenera los activos de `docs/analisis/assets/` sin alterar `requirements.lock.txt`.

- [ ] **Step 1: Write verification test for `analisis/requirements.txt`**

```python
# tests/test_analisis_target.py
from pathlib import Path

def test_analisis_requirements_does_not_modify_lock():
    lock = Path("requirements.lock.txt").read_text()
    assert "seaborn" not in lock, "requirements.lock.txt debe permanecer limpio de dependencias pesadas de análisis"
    reqs = Path("analisis/requirements.txt").read_text()
    assert "seaborn" in reqs
    assert "plotly" in reqs
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_analisis_target.py -v`
Expected: FAIL (`FileNotFoundError: analisis/requirements.txt`)

- [ ] **Step 3: Create `analisis/requirements.txt` and add target in `Makefile`**

Crear `analisis/requirements.txt` fijando `seaborn`, `matplotlib`, `plotly`, `scipy`, `statsmodels`, `kaleido`, `jupyterlab`, `nbformat`, `nbclient`.
Añadir a `Makefile`:
```makefile
VENV_ANALISIS ?= $(HOME)/.local/share/venvs/retail-analisis

analisis:
	@if [ ! -d "$(VENV_ANALISIS)" ]; then \
		uv venv --python 3.12 $(VENV_ANALISIS); \
		uv pip install --python $(VENV_ANALISIS)/bin/python -r analisis/requirements.txt; \
	fi
	$(VENV_ANALISIS)/bin/python analisis/construir_notebook.py
	$(VENV_ANALISIS)/bin/python analisis/auditar_cifras.py
```

- [ ] **Step 4: Run test and execute `make analisis` dry check**

Run: `.venv/bin/pytest tests/test_analisis_target.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add analisis/requirements.txt Makefile tests/test_analisis_target.py
git commit -m "feat(analisis): formalize dedicated analytics dependencies and add make analisis target"
```
