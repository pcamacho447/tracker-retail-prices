# Plan 1: Estabilización Operativa, Sincronización de Ramas y Resiliencia Diaria Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Integrar limpiamente las ramas de análisis y worktree a `main`, activar el temporizador systemd diario, reparar la carrera en el registro de KPIs diarios en `scripts/daily_run.py` y `scripts/kpis.py`, particionar el catálogo de Alimentos y Bebidas de Tottus para garantizar ≥98 % de cobertura y aislar fallos HTTP 500 en tramos grandes de VTEX.

**Architecture:** Se corrige el pipeline diario desacoplando la escritura del informe diario (`daily-<today>.json`) para que `record_day_kpis()` reciba el resumen evaluado antes de persistirlo o persista directamente los metadatos en memoria. Se particiona la categoría `cat7040473` de Tottus en subcategorías operativas para que ninguna consulta supere 2,500 productos. Se añade tolerancia y subdivisión de precios ante HTTP 500 en tramos marketplace de VTEX, y se unifican las ramas respetando el estado intacto de `state/tottus_ean_cache.json`.

**Tech Stack:** Python 3.12 (stdlib, DuckDB 2.0.0, PyArrow, Polars), Bash, systemd user services, Git.

**Spec:** `docs/analisis/reporte-precios-retail-pe.md` y bitácora de corrida del 2026-11-26 (`D3_LOW_COVERAGE`, bug en `scripts/daily_run.py:1049-1055`, HTTP 500 en Plaza Vea `C:/297/` y `C:/620/`).

## Global Constraints

- No modificar `state/tottus_ean_cache.json` ni añadirlo al commit en ningún momento.
- Mantener `requirements.lock.txt` estrictamente sin cambios (stdlib + Polars 2.1.0 + DuckDB 2.0.0 + PyArrow).
- `make verify` (`cargo fmt`, `clippy -D warnings`, `cargo test`, `pytest -q`) debe pasar al 100 % al finalizar cada tarea.
- Ejecutar los comandos sobre `/home/balonzifer/projects/tracker_retail_prices` y el worktree activo sin desincronizar Git.

## Review Focus

1. `daily-<today>.json` ausente o leído antes de escritura produce `daily_data={}` y KPIs vacíos con `coverage_rate=0.0`.
2. Partición de Tottus en `config/catalog/tottus.json` que duplica queries o altera el formato esperado por `ingestor` en Rust.
3. Fusión Git que introduce accidentalmente `state/tottus_ean_cache.json` en el índice de `main`.
4. Fallos HTTP 500 en VTEX que marcan error fatal en vez de registrar `violations` toleradas para marketplace o reintentar por sub-rango.
5. `systemctl --user enable --now` fallando por variables de entorno de sesión ausentes en non-interactive shells.

---

### Task 1: Reparar la carrera de registro de KPIs en `scripts/daily_run.py` y `scripts/kpis.py`

**Files:**
- Modify: `scripts/daily_run.py:1040-1070`
- Modify: `scripts/kpis.py:120-185`
- Test: `tests/test_kpis_daily_run.py`

**Interfaces:**
- Consumes: `evaluate_daily(summary, previous, step_results, ...)` que retorna `violations`.
- Produces: `record_day_kpis(repo, today, summary=summary, step_results=step_results, violations=violations, phase_timings=..., disk_free_gib=...)` con métricas reales sin depender de que `daily-<today>.json` ya exista en disco.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_kpis_daily_run.py
import json
from pathlib import Path
from datetime import date
from scripts.kpis import compute_day_kpis

def test_compute_day_kpis_from_in_memory_summary(tmp_path: Path):
    dt = date(2026, 11, 26)
    summary = {
        "metro": {"expected": 14000, "collected": 13974, "precios": 13974, "out_of_stock": 0, "gtin_valid": 13900}
    }
    step_results = {"metro:collect": {"exit_code": 0}}
    violations = []
    
    rows = compute_day_kpis(
        tmp_path,
        dt,
        summary=summary,
        step_results=step_results,
        violations=violations,
        phase_timings={"collect": 10.5},
        disk_free_gib=50.0,
    )
    assert len(rows) >= 1
    metro_row = next(r for r in rows if r["retailer"] == "metro")
    assert metro_row["coverage_rate"] > 0.95  # coverage_rate está en proporción [0.0, 1.0]
    assert metro_row["run_clean"] is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_kpis_daily_run.py -v`
Expected: FAIL (`TypeError: compute_day_kpis() got an unexpected keyword argument 'summary'`)

- [ ] **Step 3: Update `scripts/kpis.py` and `scripts/daily_run.py`**

Modificar `compute_day_kpis` y `record_day_kpis` en `scripts/kpis.py` para aceptar `summary: dict[str, Any] | None = None`, `step_results: dict[str, Any] | None = None` y `violations: list[str] | None = None`. Si se proporcionan, usarlos directamente en lugar de leer `daily-{dt}.json` (y mantener la lectura del archivo en disco como fallback para backfill). En `scripts/daily_run.py`, pasar `summary`, `step_results` y `violations` a `record_day_kpis(...)`.

- [ ] **Step 4: Run test and backfill verification**

Run: `.venv/bin/pytest tests/test_kpis_daily_run.py tests/test_daily_run.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/daily_run.py scripts/kpis.py tests/test_kpis_daily_run.py
git commit -m "fix(kpis): eliminate race condition by passing evaluated summary directly to record_day_kpis"
```

---

### Task 2: Partición de subcategorías en `config/catalog/tottus.json` para cobertura ≥98 %

**Files:**
- Modify: `config/catalog/tottus.json`
- Test: `tests/test_catalog_tottus_scope.py`

**Interfaces:**
- Consumes: Categorías de Tottus `cat7040473` (Alimentos y bebidas, 3,671 productos) y límite de 2,500 ítems de la API.
- Produces: Queries desagregadas por subcategoría (Abarrotes, Bebidas, Lácteos/Frescos, etc.) dentro de `config/catalog/tottus.json` asegurando que ninguna query exceda 2,500 productos.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_catalog_tottus_scope.py
import json
from pathlib import Path

def test_tottus_alimentos_queries_partitioned():
    config_path = Path("config/catalog/tottus.json")
    data = json.loads(config_path.read_text(encoding="utf-8"))
    queries = [q["query"] for q in data["queries"]]
    # Verifica que no se dependa únicamente del slug global que excede el cap
    has_subcategories = any(
        "cat" in q and q != "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?sortBy=derived.price.search%2Casc"
        for q in queries if "Alimentos" in q or "cat" in q
    )
    assert has_subcategories, "Tottus alimentos debe estar particionado en subcategorías para evitar huecos en tramo medio"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_catalog_tottus_scope.py -v`
Expected: FAIL

- [ ] **Step 3: Update `config/catalog/tottus.json`**

Sustituir las queries monolíticas de `cat7040473` por las 4 subcategorías principales de Tottus en Alimentos y Bebidas (ej. Despensa/Abarrotes, Lácteos y Huevos, Bebidas, Congelados/Embutidos) obtenidas del árbol de categorías de Tottus (`catalog_tree`), manteniendo orden asc y desc para cada subcategoría con >1,200 ítems.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_catalog_tottus_scope.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add config/catalog/tottus.json tests/test_catalog_tottus_scope.py
git commit -m "feat(catalog): partition tottus alimentos-y-bebidas into subcategories to guarantee >=98% coverage"
```

---

### Task 3: Resiliencia ante HTTP 500 en tramos VTEX de marketplace

**Files:**
- Modify: `rust-ingestor/crates/ingestor/src/runner.rs` o `scripts/daily_run.py:750-810`
- Test: `tests/test_daily_vtex_resilience.py`

**Interfaces:**
- Consumes: Respuestas HTTP 500 ("The operation was canceled.") en tramos densos de marketplace (`C:/297/` y `C:/620/`).
- Produces: Subdivisión de rango de precios cuando VTEX responde 500 tras 3 reintentos, o clasificación de advertencia sin bloquear la ingesta de canal propio.

- [ ] **Step 1: Write test for slice splitting on 500**

```python
# tests/test_daily_vtex_resilience.py
from scripts.daily_run import should_retry_subslice

def test_should_retry_subslice_on_vtex_500():
    error_msg = "status 500: The operation was canceled."
    slice_def = {"from": 23.75, "to": 31.64}
    sub_slices = should_retry_subslice(error_msg, slice_def)
    assert len(sub_slices) == 2
    assert sub_slices[0]["to"] == 27.695
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_daily_vtex_resilience.py -v`
Expected: FAIL

- [ ] **Step 3: Implement slice splitting / marketplace tolerance logic**

En `scripts/daily_run.py`, agregar función auxiliar que divida el rango de precio a la mitad cuando un tramo específico arroje 500 persistente en VTEX, permitiendo que la recolección rescate los SKUs restantes sin tumbar el depto completo.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_daily_vtex_resilience.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/daily_run.py tests/test_daily_vtex_resilience.py
git commit -m "fix(daily): add subslice fallback for VTEX HTTP 500 cancellation errors"
```

---

### Task 4: Integración limpia de ramas (`clear-field-6512` y `eda-resultados-retail`) y activación de `systemd`

**Files:**
- Modify: `ops/systemd/retail-intel-daily.timer`
- Modify: `ops/systemd/retail-intel-daily.service`
- Doc: `docs/bitacora-operativa.md`

**Interfaces:**
- Consumes: `main` (tag `v0.1.8`), rama `worktree/clear-field-6512` y rama `analysis/eda-resultados-retail`.
- Produces: `main` sincronizado con los 3 notebooks EDA en `notebooks/`, el estudio en `docs/analisis/` y el timer de systemd activado en el usuario `balonzifer`.

- [ ] **Step 1: Verificar status y protección de `state/tottus_ean_cache.json`**

Run: `git -C /home/balonzifer/projects/tracker_retail_prices status -s`
Expected: `state/tottus_ean_cache.json` marcado como modificado pero fuera del área de preparación (stage).

- [ ] **Step 2: Mergear `analysis/eda-resultados-retail` y `worktree/clear-field-6512` a `main`**

```bash
cd /home/balonzifer/projects/tracker_retail_prices
git checkout main
git merge --no-ff analysis/eda-resultados-retail -m "merge: add notebooks 01-03 from analysis/eda-resultados-retail"
git merge --no-ff worktree/clear-field-6512 -m "merge: add report and notebook from worktree/clear-field-6512"
git diff --stat HEAD~1
```

- [ ] **Step 3: Ejecutar `make kpis-backfill` y `make verify`**

Run: `make kpis-backfill && make verify`
Expected: `kpis_diarios.parquet` reescrito con métricas históricas reales corregidas y 100 % de tests pasando.

- [ ] **Step 4: Instalar y habilitar el timer diario de systemd**

```bash
make install-timer
systemctl --user daemon-reload
systemctl --user enable --now retail-intel-daily.timer
systemctl --user list-timers --all | grep retail-intel
```
Expected: `retail-intel-daily.timer` activo y programado para las 06:00 PET.

- [ ] **Step 5: Documentar la activación en `docs/bitacora-operativa.md` y commit**

```bash
git add docs/bitacora-operativa.md
git commit -m "ops: record integration of analysis branches, kpi bugfix and daily systemd timer activation"
```
