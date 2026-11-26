# Análisis de precios retail PE — Plan de implementación

> **For agentic workers:** ejecución nativa (el agente principal implementa; subagentes VoltAgent encuadran y revisan). Pasos con casillas `- [ ]`.

**Goal:** Notebook ejecutado + reporte Markdown con cifras 100 % trazables sobre competitividad, promos, equivalentes, marca propia y dinámica.

**Architecture:** Fuente del notebook en formato *percent* (`analisis/reporte_precios_retail_pe.py`) convertida a `.ipynb` con nbformat y
ejecutada con nbclient en `/tmp/venv-analisis-retail`. El notebook escribe figuras en `docs/analisis/assets/` y todas las cifras clave en
`docs/analisis/assets/cifras.json`. Un auditor (`analisis/auditar_cifras.py`) verifica que cada número del Markdown aparezca en las salidas.

**Tech Stack:** DuckDB 2.0.0 (read-only), pandas, SciPy, statsmodels, Matplotlib/Seaborn, Plotly + Kaleido (Chrome del sistema), nbclient.

**Spec:** `docs/superpowers/specs/2026-11-26-analisis-precios-retail-pe-design.md`

## Global Constraints
- `duckdb.connect(DB, read_only=True)`; PostgreSQL solo con `default_transaction_read_only=on` y degradación elegante si no hay conexión.
- Canal propio siempre: `NOT COALESCE(es_marketplace, false)`.
- No tocar `requirements.lock.txt`, `.venv`, `tests/fixtures/matching/*`, `scripts/referencia/*`. Sin push/merge.
- Semilla global `20261126`; figuras 300 DPI; paleta por cadena fija.

## Review Focus
- SKU duplicados por trade item en una misma tienda/día → tomar mínimo y reportar cuántos.
- Huecos de fecha (19–20, 23 nov) → no llamar "diario" a un cambio entre capturas separadas por >1 día.
- Unidades en `equivalentes` (`kg`, `L`, `u`) → nunca promediar entre unidades distintas.
- `card_price` escaso → todo resultado de tarjeta reporta n y cobertura.
- Brechas extremas → separar anomalías/falsos matches antes de concluir.

---

### Task 1: Entorno y esqueleto
- [ ] venv `/tmp/venv-analisis-retail` con la lista de librerías pedida (+ psycopg2-binary para auditoría PG read-only).
- [ ] `analisis/reporte_precios_retail_pe.py` (percent) + `analisis/construir_notebook.py` (convierte y ejecuta).

### Task 2: Secciones del notebook (en orden)
- [ ] §0 Configuración, versiones, paleta, helpers (`guardar_fig`, `registrar_cifra`).
- [ ] §1 Auditoría del dataset y cobertura E1.7/E1.8 (+ cola de revisión PG).
- [ ] §2 Mismo producto: canasta 4 tiendas, matriz pareada 4×4, Metro–Wong, pruebas, outliers.
- [ ] §3 Promociones y tarjetas.
- [ ] §4 Equivalentes y marca propia vs. líder.
- [ ] §5 Dinámica temporal.
- [ ] §6 Síntesis + retroalimentación E1.8; export `cifras.json`.

### Task 3: Ejecutar y verificar
- [ ] `construir_notebook.py` ejecuta sin errores; figuras PNG/HTML presentes.

### Task 4: Revisión paralela (dispatching-parallel-agents)
- [ ] `va-sql-pro` (SQL), `va-data-scientist` (estadística), `va-data-analyst` (lectura de negocio) → corregir hallazgos.

### Task 5: Reporte Markdown + auditoría
- [ ] `docs/analisis/reporte-precios-retail-pe.md` con imágenes de `docs/analisis/assets/`.
- [ ] `analisis/auditar_cifras.py` → 0 cifras sin respaldo.
- [ ] `va-surgeon-reviewer` revisión final independiente; re-ejecución completa; `pytest` + `cargo` verdes; commit local.
