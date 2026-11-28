# Bitácora de Operación e Incidentes

Este documento registra los eventos operativos, interrupciones de servicio, contingencias de infraestructura y decisiones asociadas a la ejecución del orquestador diario de `retail-intel-pe`.

---

## Registro de Incidentes

### INC-2026-11-21: Interrupción por Corte de Suministro Eléctrico (Apagón de 2 días)

- **Periodo del Incidente:** Del 2026-11-19 00:00 al 2026-11-21 08:45 (aprox. 48 horas).
- **Fechas Afectadas sin Captura:** `2026-11-19` y `2026-11-20`.
- **Diagnósticos Asociados:** `D0_MISSING_DAYS` (2 días sin reporte entre el último reporte del 2026-11-18 y el 2026-11-21).
- **Severidad:** Media (pérdida de observaciones de precios de 2 días; sin impacto en integridad de datos ni catálogo histórico).

#### Descripción y Causa Raíz
El equipo anfitrión local donde se ejecutan los servicios systemd del proyecto estuvo apagado durante aproximadamente dos días debido a un corte prolongado del suministro de energía eléctrica en la zona de residencia del operador.

#### Análisis de Infraestructura y Trade-offs
1. **Operación en Local vs. Nube:**
   - Actualmente el proyecto opera en un host local autocontenido, lo que permite un **costo de operación $0 / mes**.
   - Al ser un producto en etapa de **experimentación, investigación y desarrollo (Fases E1 / E1.8)**, las contingencias derivadas de infraestructura residencial (cortes de luz, intermitencia de red doméstica) representan un riesgo conocido y aceptado.
   - Migrar a infraestructura en la nube con alta disponibilidad (VPS, instancias dedicadas, respaldo UPS comercial) implicaría costos recurrentes que no se justifican en la fase actual de validación de algoritmos de matching e identidad de productos.
2. **Naturaleza Efímera de los Datos:**
   - Según la **Regla Operativa 7.2** ([operacion-diaria.md](operacion-diaria.md)), los precios y promociones minoristas son efímeros y no se pueden reconstruir retroactivamente para los días perdidos.
   - Las tablas analíticas, el catálogo bimestral (`productos`) y el histórico en DuckDB continúan operando con total consistencia lógica; simplemente existirá un salto temporal de dos días en la serie temporal de precios observados (`dt=2026-11-19` y `dt=2026-11-20`).

#### Acciones Ejecutadas
1. **Reanudación del Pipeline:** Al retornar el servicio eléctrico el 2026-11-21, se inició la ejecución manual de recolección diaria con `make daily` para capturar la foto de precios del día en curso.
2. **Registro de Bitácora:** Documentación explícita del incidente y de la justificación arquitectónica en esta bitácora y en [operacion-diaria.md](operacion-diaria.md).
3. **Flujo de Trabajo:** Priorización del cierre del etiquetado de pares de la fase E1.8.1f (`make tercera-revision` / `make adjudicar-pares`) para avanzar a la fase E1.8.2.

---

### OPS-2026-11-26: Estabilización Post-v0.1.8 (Plan 1)

- **Rama preparada:** `worktree/silver-forest-669f` (incluye `v0.1.8`, `analysis/eda-resultados-retail` y `worktree/clear-field-6512`).
- **Correcciones implementadas y verificadas en pruebas:**
  1. **KPIs diarios (`scripts/daily_run.py`, `scripts/kpis.py`):** Eliminada la condición de carrera que leía `daily-<today>.json` antes de escribirse (`coverage_rate=0.0`); `record_day_kpis()` ahora recibe `summary`, `step_results` y `violations` directamente en memoria manteniendo lectura de disco como fallback para `backfill`.
  2. **Cobertura Tottus (`config/catalog/tottus.json`):** Particionada `cat7040473` (*Alimentos y bebidas*) en sus 9 subcategorías `L1_category_paths` (todas ≤824 ítems, debajo del tope de 2,500) preservando `departamento = "Alimentos y bebidas"`.
  3. **Resiliencia VTEX HTTP 500 (`scripts/daily_run.py`):** Agregada subdivisión automática de tramos de precio (`should_retry_subslice`) antes del reintento cuando una categoría VTEX falla con HTTP 500 (`"The operation was canceled."`).
  4. **Unidades systemd:** Verificadas con `systemd-analyze --user verify ops/systemd/retail-intel-daily.service ops/systemd/retail-intel-daily.timer` sin errores.
- **Pendiente de confirmación con el propietario (en repo raíz):** Merge a `main`, `make kpis-backfill` sobre `data/reports/kpis_diarios.parquet`, `make install-timer` y `systemctl --user enable --now retail-intel-daily.timer` (sin tocar `state/tottus_ean_cache.json`).

---

### OPS-2026-11-27: Diagnóstico y Cierre de Brecha Plaza Vea (VTEX HTTP 500 y SLA > 90 %)

- **Contexto:** En la corrida del `2026-11-27`, **Metro** (`14,025/14,025 = 100.0 %`), **Wong** (`19,302/19,302 = 100.0 %`) y **Tottus** (`9,319/9,387 = 99.28 %`) cerraron sin violaciones. **Plaza Vea** fue el único bloqueador (`51,311/53,916 = 95.17 %`), activando `D1_RETAILER_FAILED:plazavea`, `D2_INCOMPLETE:plazavea` y `D3_LOW_COVERAGE:plazavea`, y manteniendo el `SLA Corrida Limpia (7 días)` en `16.7 %` (`1/6`).
- **Categorías fallidas en `data/logs/dt=2026-11-27/plazavea-collect.log`:**
  - *Intento 1 (`617f5537`):* 10 tramos fallaron con HTTP 500 (`"The operation was canceled."`): 6 en `C:/297/`, 1 en `C:/399/`, 1 en `C:/620/`, 1 en `C:/431/` y 1 en `C:/478/`.
  - *Intento 2 (`a09d5986`, tras 1 split):* Se recuperaron por completo `Limpieza` (`99.61 %`), `Abarrotes` (`100.0 %`) y `Desayunos` (`100.0 %`), más 7 subtramos de `C:/297/` y `C:/620/`. Persistieron **7 subtramos** bajo `D3_LOW_COVERAGE`:
    - `C:/297/` (*Cuidado Personal y Salud*, 95.0 % marketplace): `31,704 / 33,609` (**`94.33 %`**, brecha de `1,905` productos en `P:[8.91 TO 17.80]`, `P:[52.51 TO 56.26]`, `P:[165.94 TO 177.84]`, `P:[177.85 TO 191.61]`, `P:[191.62 TO 205.38]` y `P:[276.71 TO 316.25]`).
    - `C:/620/` (*Mascotas*, 93.4 % marketplace): `5,964 / 6,494` (**`91.84 %`**, brecha de `530` productos en `P:[43.96 TO 56.26]`).
- **Causa raíz verificada en logs (7 días):**
  1. **Negative-caching CDN en VTEX (`http.rs`):** 61 de 61 eventos HTTP 500 (`183` reintentos) devolvieron error en `10–17.5 ms` desde caché de borde porque la ventana total de backoff (`0.5s + 1s + 2s = 3.5s`) era menor que el TTL de error del CDN.
  2. **Reintento único (`daily_run.py`):** `run_steps` detenía el recolector tras `attempts == 2`, sin ejecutar una segunda o tercera subdivisión sobre los 7 subtramos remanentes.
  3. **Corte aritmético en rangos abiertos (`should_retry_subslice`):** `[0.01 TO 999999.99]` cortaba en `S/ 500,000.00`, dejando toda la carga en el subtramo 1.
- **Correcciones implementadas:**
  1. Backoff mínimo de `4,000 ms` base (`4s, 8s, 16s` = `28s` acumulados) para respuestas HTTP `5xx` en `rust-ingestor/crates/ingestor/src/http.rs`.
  2. Convergencia multi-pasada en `scripts/daily_run.py` (`MAX_VTEX_COLLECT_ATTEMPTS = 4`, `VTEX_SUBSLICE_RETRY_DELAY_SECS = 120`), corte geométrico para rangos `> S/ 10,000`, lectura incremental de logs por byte offset (`since_byte`), soporte de consultas planas (`C:/d/`) y limpieza de etiquetas `(subtramo N)`.
  3. Actualización de `docs/crawl-policy.md`, `docs/operacion-diaria.md` y pruebas en `tests/test_daily_vtex_resilience.py` y `http.rs`.
