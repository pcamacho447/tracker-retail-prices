# Retail Pricing Intelligence Perú (`tracker-retail-prices`)

[![CI](https://github.com/pcamacho447/tracker-retail-prices/actions/workflows/ci.yml/badge.svg)](https://github.com/pcamacho447/tracker-retail-prices/actions/workflows/ci.yml)
[![Rust 1.82+](https://img.shields.io/badge/rust-1.82%2B-orange?logo=rust)](rust-ingestor/Cargo.toml)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue?logo=python)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Monitor diario de precios, promociones y surtido de supermercados en Perú (**Plaza Vea**, **Metro**, **Wong** y **Tottus**), diseñado con arquitectura *local-first* a costo operativo `$0/mes`, reproducibilidad 100 % determinística sin LLM y separación estricta entre **canal propio** y *marketplace*.

**[Documentación Técnica](docs/README.md)** · **[Estudio Black Friday 2026](docs/analisis/reporte-precios-retail-pe.md)**

---

## Executive Summary (English)

**`tracker-retail-prices`** is a production-grade, **$0/month local-first retail pricing intelligence lakehouse** monitoring four major Peruvian supermarket chains (**Plaza Vea**, **Metro**, **Wong**, and **Tottus**) every day without LLMs or paid cloud infrastructure:

- **High-Integrity Rust Ingestion (`E1`–`E1.6`):** Polite rate-limited crawler (`<= 2 req/s`, `4s/8s/16s` CDN `5xx` backoff, automatic `403/429` circuit breaker) writing ZSTD Bronze Parquet validated against 6 strict data-quality gates (`G1`–`G6`) and GS1 Mod-10 GTIN checksums.
- **Resilient Daily Orchestration (`E1.7`):** Price-range bisection and multi-pass `500` sub-slice convergence cutting daily storage by `>99%` (`162 MB/day` Bronze → `0.65 MB/day` Silver `precios`) with 7-day raw retention and `SHA256SUMS` bimonthly archives.
- **Deterministic + Probabilistic Entity Resolution (`E1.8`):** Rule-based `N1/N1b/N2` cascade + Fellegi-Sunter `v1` (`97.35%` top-5 recall `B4` without barcodes) backed by **PostgreSQL 14 SCD Type 2** history (`106,493` canonical SKUs) and `216` unbranded `equivalentes` comparison groups.
- **Gold Analytics & Empirical Findings (`DuckDB`):** Over **494,559 first-party observations** (isolating `77.9%` Plaza Vea marketplace noise), uncovering technical price parity between Plaza Vea and Tottus (`+0.11%`), `36.65%` INEI basket private-label savings, `1,002` multicombo promos (`2x1`, `2do al X%`), and `507` 7-day list-price inflation alerts.
- **Zero-Cost Automation & CI:** Scheduled via `systemd --user` timers, and verified on GitHub Actions (`pytest`, `cargo test --locked`, `ruff`, `mypy`, and live `postgres:14` SCD2 integration tests).

---

## Quickstart (30s Demo)

Reproduce the full Gold DuckDB pipeline (`precios`, `productos`, `fichas`, `mismo_producto`, `equivalentes`, `auditoria_ofertas_30d`) and generate the standalone HTML weekly report offline in under 30 seconds — **no web scraping or PostgreSQL required**:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.lock.txt
make demo
# Output: data/demo/reporte_semanal_demo.html
```

---

## Estudio Empírico — Black Friday 2026 (`15–27 nov`)

- **Informe completo:** [`docs/analisis/reporte-precios-retail-pe.md`](docs/analisis/reporte-precios-retail-pe.md)
- **Notebook reproducible:** [`analisis/reporte_precios_retail_pe.ipynb`](analisis/reporte_precios_retail_pe.ipynb) (fuente en [`analisis/reporte_precios_retail_pe.py`](analisis/reporte_precios_retail_pe.py))
- **Notebooks exploratorios:** [`01_cobertura_y_estabilidad_ingesta.ipynb`](notebooks/01_cobertura_y_estabilidad_ingesta.ipynb), [`02_dinamica_precios_y_competitividad.ipynb`](notebooks/02_dinamica_precios_y_competitividad.ipynb), [`03_analisis_etiquetado_y_matching.ipynb`](notebooks/03_analisis_etiquetado_y_matching.ipynb)

Principales hallazgos empíricos sobre **10 capturas** (`494,559` filas de canal propio; `77.9 %` de las filas de Plaza Vea corresponden a *marketplace* y se aíslan del análisis):
- **Posicionamiento de precios:** Empate técnico entre **Plaza Vea** y **Tottus** (`+0.11 %` en canasta común de 4 tiendas `n = 280`, `+0.20 %` en modelo CPD `n = 10,648`), mientras **Metro** (`+3.95 %` CPD) y **Wong** (`+4.50 %` CPD) operan prácticamente con un precio único Cencosud (`72.3 %` de igualdad exacta).
- **Choque Black Friday (`27 nov`):** Plaza Vea elevó sus descuentos abiertos de `34.08 %` a `51.44 %` (`-3.24 %` Jevons frente a Pre-BF) y Tottus aceleró su deflación en `-1.99 %` Jevons.
- **Canasta Básica INEI y Marca Propia:** En [`config/analisis/canasta_inei.json`](config/analisis/canasta_inei.json), la marca propia ahorra `36.65 %` en Plaza Vea, `22.94 %` en Metro, `20.00 %` en Wong y `2.38 %` en Tottus; en `equivalentes` (`209` grupos observados) la opción más barata por unidad base ahorra una mediana del `35.3 %`.
- **Promociones multicombo y auditoría:** `1,002` SKUs propios con multicombo determinístico (`2x1`, `3x2`, `2do al X%`, `NxS/Y`) y `507` alertas de salto `list_price > 15 %` en ventana de 7 días.

![Cobertura del tracker por cadena y canal](docs/analisis/assets/fig01_cobertura.png)

![Canasta INEI, promociones multicombo y corte Black Friday](docs/analisis/assets/fig06_black_friday_inei_multicombo.png)

---

## Arquitectura End-to-End (`E1` – `E1.8` y Capa Gold)

```mermaid
flowchart TB
    subgraph SRC["Fuentes Públicas (<= 2 req/s)"]
        VTEX["VTEX API: Plaza Vea, Metro, Wong"]
        TOTTUS["Falabella Next.js SSR: Tottus"]
    end

    subgraph BRZ["Capa Bronze (E1 - E1.6, Rust)"]
        ING["rust-ingestor (VtexAdapter, FalabellaListingAdapter)"]
        HTTP["RateLimitedHttpClient (backoff 5xx 4s/8s/16s, freno 403/429)"]
        DEDUP["CheckpointStore + PayloadDeduplicator SHA-256 + GS1 Mod-10"]
        GATE["inspect_bronze.py (Contrato Bronze v2: G1-G6)"]
        ING --> HTTP --> DEDUP --> GATE
    end

    subgraph ORC["Orquestación y Tablas Livianas (E1.7, Python + DuckDB + PyArrow)"]
        DAILY["daily_run.py (scope.json, bisección precios, retries 500, D0-D13)"]
        TAB["tables.py (precios 0.65 MB/día, productos ~4 MB/bimestre, poda 7d)"]
        KPIS["kpis.py (kpis_diarios.parquet + SLA 7d)"]
        DRIVE["Empaquetado bimestral data/para_drive/ + SHA256SUMS"]
        DAILY --> TAB --> KPIS
        TAB --> DRIVE
    end

    subgraph SLV["Capa Silver e Identidad sin LLM (E1.8, Polars + PostgreSQL 14)"]
        REF["scripts/referencia/ (E1.8.1 benchmark etiquetado)"]
        FICHAS["fichas.py + promociones.py (E1.8.2 extracción determinística)"]
        IDENT["identidad.py (E1.8.3 N1/N1b/N2 + SCD2 en PostgreSQL 14)"]
        PROB["probabilistico.py + revisar.py (E1.8.4 Fellegi-Sunter v1 + cola humana)"]
        EQUIV["equivalentes.py (E1.8.5 216 grupos en 45 tipos sin marca)"]
        FICHAS --> IDENT --> PROB --> EQUIV
        REF -. calibra .-> FICHAS
    end

    subgraph GLD["Capa Gold, Analítica y Reportes (DuckDB + Systemd)"]
        DUCK["historial.duckdb (precios, productos, fichas, mismo_producto, equivalentes)"]
        ANA["scripts/analisis/ (Canasta INEI, Black Friday, auditoría 30d, shrinkflation)"]
        REP["reporte_semanal.py (HTML autónomo dominical)"]
        SYS["systemd --user (daily 06:00 PET / weekly Dom 23:00 PET)"]
        DUCK --> ANA --> REP
        SYS -. dispara .-> DAILY
        SYS -. dispara .-> REP
    end

    VTEX --> ING
    TOTTUS --> ING
    GATE --> DAILY
    TAB --> FICHAS
    TAB --> DUCK
    FICHAS --> DUCK
    EQUIV --> DUCK
```

### Flujo de Ejecución Diaria y Resiliencia VTEX

```mermaid
sequenceDiagram
    autonumber
    participant TMR as retail-intel-daily.timer (06:00 PET)
    participant ORC as daily_run.py
    participant ING as rust-ingestor (<= 2 req/s)
    participant CDN as VTEX / Falabella
    participant TAB as tables.py + inspect_bronze.py
    participant IDN as run_identity_step (PG14 + DuckDB)

    TMR->>ORC: Inicia con EnvironmentFile (~/.config/retail-intel-pe/env)
    ORC->>ORC: Lock .daily_run.lock + chequeo disco (>= 5 GiB) + binario release
    loop Para cada retailer VTEX (plazavea, metro, wong)
        ORC->>ING: --discover-categories (bisección precios SLICE_TARGET=2400)
        ING->>CDN: GET /category/tree/3 + sondas P:[lo TO hi]
        alt discover falla
            ORC->>ORC: Fallback al plan del día anterior (D7_PLAN_FALLBACK)
        end
        ORC->>ING: --categories-file --resume (Intento 1)
        ING->>CDN: GET /products/search (backoff 4s/8s/16s ante 5xx, freno 403/429)
        loop Hasta MAX_VTEX_COLLECT_ATTEMPTS = 4 si hay HTTP 500 divisibles
            ORC->>ORC: _split_failed_vtex_slices (corte geométrico > S/ 10,000)
            ORC->>ING: Reintento --resume (600s primer retry, 120s pases adicionales)
        end
    end
    ORC->>ING: Tottus (config/catalog/tottus.json asc + desc, --resume)
    ORC->>TAB: audit_bronze + evaluate_gate + build_day_tables + prune_raw (7d)
    ORC->>IDN: build_fichas + run_identity_sync + sync_comparison_groups + open_history (fail-safe)
    ORC->>ORC: evaluate_daily (D0-D13) + record_day_kpis + daily-YYYY-MM-DD.{json,md}
```

### Modelo de Datos Relacional (Silver, PostgreSQL 14 SCD2 y Gold DuckDB)

```mermaid
erDiagram
    PRODUCTOS ||--o{ PRECIOS : "retailer + sku_id (diario)"
    PRODUCTOS ||--|| FICHAS : "retailer + sku_id (Silver v1)"
    DIM_TRADE_ITEM ||--o{ BRIDGE_SKU_TRADE_ITEM : "SCD2 vigente"
    PRODUCTOS ||--o{ BRIDGE_SKU_TRADE_ITEM : "retailer + sku_id"
    PRODUCTOS ||--o{ MATCH_REVIEW_QUEUE : "cola humana N3 / conflictos"
    DIM_COMPARISON_GROUP ||--o{ BRIDGE_TRADE_ITEM_COMPARISON_GROUP : "45 tipos / 216 grupos"
    DIM_TRADE_ITEM ||--o{ BRIDGE_TRADE_ITEM_COMPARISON_GROUP : "trade_item_id"
    PRECIOS }o--|| MISMO_PRODUCTO : "vista Gold por trade_item_id"
    PRECIOS }o--|| EQUIVALENTES : "vista Gold S/ por kg, L o u"
```

---

## Detalle por Fases y Almacenamiento

| Fase | Componentes Clave | Responsabilidad y Métricas |
| :--- | :--- | :--- |
| **E1 / E1.5 / E1.6** | [`rust-ingestor/`](rust-ingestor/), [`scripts/inspect_bronze.py`](scripts/inspect_bronze.py) | Ingesta Bronze en Rust (29 columnas Parquet ZSTD), deduplicación SHA-256 diaria, validación GS1 Mod-10, `<= 2 req/s`, freno ante bloqueos `403/429` (`exit 3`) y backoff `5xx` de `4s/8s/16s` (`28s` acumulados) para evitar caché negativo CDN. |
| **E1.7** | [`scripts/daily_run.py`](scripts/daily_run.py), [`scripts/tables.py`](scripts/tables.py), [`scripts/kpis.py`](scripts/kpis.py) | Alcance supermercado ([`scope.json`](config/catalog/scope.json), [`tottus.json`](config/catalog/tottus.json)), bisección de precios, convergencia multi-pasada ante HTTP 500, reglas `D0`–`D13`, tablas livianas (`precios` `0.65 MB/día` vs. `162 MB/día` Bronze, `> 99 %` de ahorro histórico), poda a 7 días y empaquetado bimestral. |
| **E1.8** | [`scripts/referencia/`](scripts/referencia/), [`scripts/matching/`](scripts/matching/), [`sql/postgres_schema.sql`](sql/postgres_schema.sql) | Benchmark etiquetado (`E1.8.1`), fichas Silver y parser multicombo (`E1.8.2`), identidad canónica `N1`/`N1b`/`N2` + SCD2 en PostgreSQL 14 (`E1.8.3`), matching probabilístico Fellegi-Sunter v1 + cola de revisión (`E1.8.4`) y `216` grupos `equivalentes` (`E1.8.5`). |
| **Gold y Analítica** | [`scripts/historial.py`](scripts/historial.py), [`scripts/analisis/`](scripts/analisis/), [`scripts/reporte_semanal.py`](scripts/reporte_semanal.py) | Vistas en `data/historial.duckdb` (`precios`, `productos`, `fichas`, `precio_unitario`, `mismo_producto`, `equivalentes`, `campana_bf_resumen`, `auditoria_ofertas_30d`), [`canasta_ponderada.py`](scripts/analisis/canasta_ponderada.py), [`shrinkflation.py`](scripts/analisis/shrinkflation.py) y reporte HTML semanal. |

---

## Requisitos y Puesta en Marcha

- **Rust stable** (`cargo`, `rustc`) para compilar `rust-ingestor`.
- **Python 3.12** con entorno virtual en `.venv/` (`requirements.lock.txt`).
- **PostgreSQL 14** (opcional para `E1.8.3+`): definir `PGPORT=5433` y `PGDATABASE=retail_intel` en `~/.config/retail-intel-pe/env` (si `PGDATABASE` no está definido, `daily_run.py` actualiza fichas Silver e historial local sin fallar).

```bash
# 1. Compilar binario release del ingestor (obligatorio tras cambios en rust-ingestor/)
make release

# 2. Verificar suite completa (cargo fmt, clippy -D warnings, cargo test y pytest)
make verify
```

---

## Comandos Clave

| Área | Comando | Descripción |
| :--- | :--- | :--- |
| **Build & QA** | `make release` | Compila `rust-ingestor/target/release/ingestor`. |
| | `make verify` | Ejecuta `verify-rust` y `verify-py` (`.venv/bin/pytest -q`). |
| | `make gate` | Valida el contrato Bronze v2 sobre `data/bronze`. |
| **Operación Diaria** | `make daily-dry-run` | Muestra los 7 pasos diarios sin ejecutar llamadas HTTP. |
| | `make daily` | Ejecuta la corrida diaria completa (`scripts/daily_run.py`). |
| | `make kpis` | Resumen SRE y calidad de los últimos 7 días (`kpis_diarios.parquet`). |
| | `make subido PERIODO=YYYY-MM_YYYY-MM` | Verifica `SHA256SUMS` tras subir a Drive y limpia tablas locales del bimestre. |
| **Identidad E1.8** | `make fichas` | Genera/actualiza fichas técnicas Silver (`fichas.parquet`). |
| | `make identidad` | Sincroniza identidades canónicas `N1`/`N1b`/`N2` en PostgreSQL 14. |
| | `make identidad-candidatos` | Encola candidatos probabilísticos (Fellegi-Sunter v1). |
| | `make revisar-cola` | CLI interactiva de revisión humana de la cola de matching. |
| | `make equivalentes` | Construye grupos de comparación sin marca ([`comparacion.json`](config/matching/comparacion.json)). |
| | `make historial` | Reconstruye `data/historial.duckdb` con todas las vistas Gold. |
| **Analítica** | `make analisis` | Ejecuta y audita el notebook completo de precios (`analisis/`). |
| | `make reporte-semanal` | Genera `data/reports/reporte_semanal_<fecha>.html` autónomo. |
| **Systemd (`--user`)** | `make install-timer` | Instala unidades diarias (`06:00` PET) y semanales (Dom `23:00` PET) con `EnvironmentFile`. |

---

## Estructura y Documentación

- [`config/catalog/scope.json`](config/catalog/scope.json) y [`config/catalog/tottus.json`](config/catalog/tottus.json): alcance supermercado por cadena.
- [`config/matching/`](config/matching/) y [`config/analisis/canasta_inei.json`](config/analisis/canasta_inei.json): diccionarios determinísticos, reglas de comparación y pesos oficiales INEI.
- [`ops/systemd/`](ops/systemd/): unidades [`retail-intel-daily.service`](ops/systemd/retail-intel-daily.service) y [`retail-intel-weekly.service`](ops/systemd/retail-intel-weekly.service) (con sus `.timer`).
- **Guías operativas y técnicas ([`docs/README.md`](docs/README.md)):**
  - [`docs/architecture.md`](docs/architecture.md) — Arquitectura integral vigente (`v0.2.0`: `E1`–`E1.8`, Gold DuckDB, analítica, `systemd` y CI).
  - [`docs/architecture-e1.md`](docs/architecture-e1.md) — Registro histórico de la arquitectura base E1 (`v0.1.5`).
  - [`docs/operacion-diaria.md`](docs/operacion-diaria.md) — Operación del orquestador, reglas `D0`–`D13`, retención y `systemd`.
  - [`docs/tablas.md`](docs/tablas.md) — Esquemas Parquet (`precios`, `productos`), ciclo bimestral y consultas DuckDB.
  - [`docs/crawl-policy.md`](docs/crawl-policy.md) — Política de tráfico (`<= 2 req/s`), backoff y freno ante bloqueos.
  - [`docs/catalog-discovery.md`](docs/catalog-discovery.md) — Descubrimiento VTEX, bisección de precios y `robots.txt`.
  - [`docs/bitacora-operativa.md`](docs/bitacora-operativa.md) — Registro histórico de incidentes y estabilizaciones.
- **Licencia e Integración Continua:** [`LICENSE`](LICENSE) (MIT) · [`.github/workflows/ci.yml`](.github/workflows/ci.yml).
