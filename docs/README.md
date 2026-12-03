# Índice de Documentación — `tracker-retail-prices`

Este índice separa la **documentación pública** (arquitectura, operación, estudio empírico y benchmarks) de los **artefactos internos de ingeniería** conservados por trazabilidad histórica.

---

## 1. Documentación Pública (Public Technical Docs)

### Arquitectura y Contratos
- [`architecture.md`](architecture.md) — Arquitectura integral vigente (`v0.2.0`: `E1`–`E1.8`, capa Gold en DuckDB, analítica, `systemd` y CI).
- [`bronze-contract-v2.md`](bronze-contract-v2.md) — Especificación de las 40 columnas Parquet y las 6 compuertas (`G1`–`G6`).
- [`architecture-e1.md`](architecture-e1.md) — Especificación histórica de la Fase E1 + E1.5 (`v0.1.5`).

### Operación, Gobernanza y Almacenamiento
- [`operacion-diaria.md`](operacion-diaria.md) — Orquestador diario (`daily_run.py`), reglas `D0`–`D13`, retención 7d y `systemd --user`.
- [`crawl-policy.md`](crawl-policy.md) — Política de tráfico (`<= 2 req/s`), `User-Agent`, backoff `5xx` (`4s/8s/16s`) y freno ante `403/429`.
- [`catalog-discovery.md`](catalog-discovery.md) — Descubrimiento VTEX, bisección por precio y auditoría de `robots.txt`.
- [`coverage-probe.md`](coverage-probe.md) — Sonda de cobertura de categorías por cadena.
- [`tablas.md`](tablas.md) — Esquemas `precios` y `productos`, ciclo bimestral y consultas DuckDB.
- [`bitacora-operativa.md`](bitacora-operativa.md) — Registro histórico de incidentes y estabilizaciones.

### Estudio Empírico y Visualizaciones
- [`analisis/reporte-precios-retail-pe.md`](analisis/reporte-precios-retail-pe.md) — Estudio empírico completo (Black Friday 2026, canasta INEI, multicombo y auditoría 30d).
- Gráficos interactivos Plotly:
  - [`plotly01_treemap_catalogo.html`](analisis/assets/plotly01_treemap_catalogo.html)
  - [`plotly02_scatter_b4.html`](analisis/assets/plotly02_scatter_b4.html)
  - [`plotly03_equivalentes_brecha.html`](analisis/assets/plotly03_equivalentes_brecha.html)
  - [`plotly04_volatilidad_vs_descuento.html`](analisis/assets/plotly04_volatilidad_vs_descuento.html)
  - [`plotly05_black_friday_campana.html`](analisis/assets/plotly05_black_friday_campana.html)

### Benchmarks y Reportes QA
- [`qa-report-e1.md`](qa-report-e1.md), [`qa-report-e1.6.md`](qa-report-e1.6.md), [`qa-report-e1.8.md`](qa-report-e1.8.md), [`qa-report-e1.8.1.md`](qa-report-e1.8.1.md) — Informes de cierre y verificación por hito.
- [`referencia/e1.8.2-comparativa-v0-vs-v1.md`](referencia/e1.8.2-comparativa-v0-vs-v1.md) — Comparativa determinística `v0` vs. `v1`.
- [`referencia/e1.8.3-verificacion-postgres.md`](referencia/e1.8.3-verificacion-postgres.md) — Verificación SCD2, idempotencia y recuperación en PostgreSQL 14.
- [`referencia/e1.8.4-b4-b5-fs.md`](referencia/e1.8.4-b4-b5-fs.md) — Medición `B4` (`97.35 %`) / `B5` (`73.50 %`) de Fellegi-Sunter `v1`.
- [`guia-etiquetado.md`](guia-etiquetado.md) (y versiones `v1`–`v5`) — Guías del benchmark humano de pares.

---

## 2. Artefactos Internos de Ingeniería (Internal Engineering Plans & Specs)

Los siguientes directorios contienen planes de trabajo iterativos, especificaciones de diseño y bitácoras de sesiones pasadas, preservados únicamente para auditoría técnica del desarrollo:
- [`superpowers/plans/`](superpowers/plans/) — Planes de ejecución por sub-fase (`E1`–`E1.8`).
- [`superpowers/specs/`](superpowers/specs/) — Especificaciones de diseño y evidencia de benchmarks.
- [`stories/`](stories/) — Historias técnicas iniciales de la Fase E1.
