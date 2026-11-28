# Arquitectura del Sistema — `retail-intel-pe`

**Rol BMAD:** Architect  
**Versión:** `0.2.0`  
**Fecha:** 2026-11-27  
**Alcance:** Arquitectura integral vigente (`E1` a `E1.8`, capa Gold en DuckDB, analítica reproducible, operación `systemd --user` y CI en GitHub Actions) para monitoreo diario de precios de supermercados en Lima, Perú (Plaza Vea, Metro, Wong y Tottus).

---

## 1. Principios Arquitectónicos

1. **Inmutabilidad Bronze (append-only):** Las observaciones crudas extraídas desde las plataformas e-commerce se escriben en particiones `data/bronze/dt=YYYY-MM-DD/retailer=<name>/part-<run_id>.parquet` sin mutar corridas previas, aplicando deduplicación de `raw_payload` por SHA-256 (`seen_hashes.json`).
2. **Separación `1:N` (`Product` vs. `SkuItem`):** Cada adaptador implementa `RetailerAdapter`, modela un `Product` padre con `Vec<SkuItem>` hijos y expande a nivel SKU (`BronzeSkuRow`) al materializar Parquet.
3. **Trazabilidad y Contrato Fuerte:** Toda fila conserva `(retailer, market_id, store_id, sku_id, product_id, scraped_at, extraction_run_id, extractor_version, source_endpoint, http_status, payload_hash)`. El `extractor_version` embebe el commit Git exacto desde `build.rs` y se audita con el **Contrato Bronze v2**.
4. **Política de Tráfico Cortés y Freno Automático:** Límite estricto `<= 2 req/s` por cadena (`governor`), backoff exponencial ante fallas transitorias (`500ms * 2^attempt`) con ventana extendida `4s / 8s / 16s` en `5xx` (evitando caché negativa de CDN) y freno inmediato ante HTTP `403`/`429` (`BlockedError`, exit code `3`).
5. **Separación Estricta de Capas y Almacenamiento:**
   - **Bronze (`E1`–`E1.6`):** Parquet crudo ZSTD-3 con retención local de 7 días.
   - **Tablas Bimestrales (`E1.7`):** `precios` y `productos` consolidados, con archivo local/Drive y limpieza verificada por `SHA256SUMS`.
   - **Silver e Identidad (`E1.8`):** Fichas técnicas determinísticas (`fichas.parquet`) + maestro canónico en PostgreSQL 14 (`N1`/`N1b`/`N2` + SCD Tipo 2 + Fellegi-Sunter v1 + `equivalentes`).
   - **Gold y Analítica:** Vistas analíticas materializadas/unificadas en `data/historial.duckdb`, notebook reproducible aislado y reporte semanal HTML autónomo.

---

## 2. Topología Integral (`v0.2.0`)

```mermaid
flowchart TB
    subgraph SRC["Fuentes E-Commerce (PE)"]
        VTEX["VTEX Search API<br/>Plaza Vea, Metro, Wong"]
        TOTTUS["Falabella Next.js + PDP<br/>Tottus"]
    end

    subgraph E1["Bronze & Ingestor Rust (E1-E1.6)"]
        RUST["rust-ingestor v1.5.0<br/>governor <= 2 req/s, 5xx 4s/8s/16s, 403/429 freno"]
        BRONZE["data/bronze/dt=...<br/>Parquet ZSTD-3 (40 cols) + seen_hashes"]
        GATE["Contrato Bronze v2<br/>inspect_bronze.py (G1-G6)"]
    end

    subgraph E17["Orquestación Diaria & Ciclo Bimestral (E1.7)"]
        DAILY["scripts/daily_run.py<br/>flock, bisección VTEX, 4 pases sub-rango 500, D0-D13"]
        TABLES["scripts/tables.py<br/>precios + productos bimestrales, retención 7d"]
        KPIS["scripts/kpis.py<br/>kpis_diarios.parquet (SLA y cobertura)"]
    end

    subgraph E18["Silver & Identidad Canónica (E1.8)"]
        FICHAS["scripts/matching/fichas.py<br/>data/silver/fichas.parquet"]
        PG["PostgreSQL 14<br/>N1/N1b/N2 + SCD2 + Fellegi-Sunter v1 + equivalentes"]
    end

    subgraph GOLD["Gold, Analítica & Automatización"]
        DUCK["scripts/historial.py<br/>data/historial.duckdb (excl. 3P, parser 2do a X%)"]
        ANALISIS["scripts/analisis/ + analisis/<br/>Canasta INEI, auditoría 30d/7d, shrinkflation"]
        REPORT["scripts/reporte_semanal.py<br/>HTML autónomo semanal"]
        OPS["systemd --user (06:00 diario / Dom 23:00)<br/>+ GitHub Actions CI"]
    end

    VTEX --> RUST
    TOTTUS --> RUST
    RUST --> BRONZE
    BRONZE --> GATE
    DAILY --> RUST
    BRONZE --> DAILY
    DAILY --> TABLES
    DAILY --> KPIS
    TABLES --> FICHAS
    FICHAS --> PG
    TABLES --> DUCK
    FICHAS --> DUCK
    PG --> DUCK
    DUCK --> ANALISIS
    DUCK --> REPORT
    OPS --> DAILY
    OPS --> REPORT
```

---

## 3. Capa Bronze e Ingestor Rust (`E1` – `E1.6`, `ingestor v1.5.0`)

Implementado en Rust (`edition = 2021`, `rust-version = 1.82`, `tokio`, `reqwest` con `rustls-tls`, `governor`, `arrow`/`parquet` 53 con `ZSTD(level=3)`):

- **Adaptadores:**
  - **VTEX (Plaza Vea, Metro, Wong):** paginación `_from`/`_to`, extracción de precios lista/venta/tarjeta (`Oh!`, `Cencosud`, `Wong Prime`) y fallback EAN validado con checksum **GS1 Mod-10** (`validate_gtin_mod10`, 8/12/13/14 dígitos).
  - **Tottus (Falabella):** lectura de `__NEXT_DATA__` en listados y enriquecimiento selectivo de PDPs (`--enrich-tottus-pdp --tottus-ean-cache state/tottus_ean_cache.json`) sin sobrescribir un EAN válido previo cuando el PDP devuelve `"gtin13": "null"`.
- **Resiliencia HTTP:**
  - `governor::RateLimiter` a máximo **2 req/s** por adaptador.
  - Reintentos con backoff exponencial (`500ms * 2^attempt`) para errores de red transitorios, y **backoff extendido `4s / 8s / 16s` en respuestas `5xx`** para evitar la caché negativa breve de CDN en VTEX.
  - Freno inmediato en HTTP `403` o `429`, abortando la corrida con código de salida `3` para alertar bloqueo sin insistir sobre el sitio.
- **Esquema `BronzeSkuRow` (40 columnas):** amplía los 29 campos originales de [`docs/architecture-e1.md`](architecture-e1.md) (`retailer`, `market_id`, `store_id`, `sku_id`, `product_id`, `ean`, `seller_id`, `raw_name`, `brand`, `category_path`, `raw_description`, `product_url`, `image_url`, `list_price`, `selling_price`, `card_price`, `card_program`, `available_qty`, `currency`, `sales_channel`, `postal_code`, `scraped_at`, `extraction_run_id`, `extractor_version`, `source_endpoint`, `http_status`, `payload_hash`, `is_duplicate_payload`, `raw_payload`) con las columnas del Contrato Bronze v2.
- **Contrato Bronze v2 ([`scripts/inspect_bronze.py`](../scripts/inspect_bronze.py), `make gate`):** valida 6 compuertas obligatorias sobre `data/bronze`:
  - `G1_SCHEMA`: exactamente las 40 columnas y tipos Arrow esperados.
  - `G2_MONETARY_INVARIANTS`: precios finitos no negativos y coherencia monetaria (`PEN`).
  - `G3_GTIN_MOD10`: todo `ean` no nulo cumple longitud válida (8/12/13/14) y dígito verificador GS1 Mod-10.
  - `G4_EXTRACTOR_VERSION`: `extractor_version` con SHA Git limpio (rechaza `-dirty` o `+nogit` en corridas productivas).
  - `G5_PROVENANCE`: trazabilidad completa (`extraction_run_id`, `source_endpoint`, `payload_hash`, `http_status`).
  - `G6_UNIQUE_GRAIN`: unicidad por `(retailer, sku_id, extraction_run_id)`.

---

## 4. Orquestación Diaria, Resiliencia VTEX y Ciclo de Almacenamiento (`E1.7`)

- **Orquestador ([`scripts/daily_run.py`](../scripts/daily_run.py)):** ejecuta 7 pasos bajo bloqueo exclusivo `flock`:
  1. Verificación previa de entorno y espacio en disco.
  2. Ingesta multi-retailer sobre el alcance supermercado definido en [`config/catalog/scope.json`](../config/catalog/scope.json) (104 categorías raíz VTEX) y [`config/catalog/tottus.json`](../config/catalog/tottus.json) (72 categorías hoja).
  3. **Bisección por precio y convergencia multipase VTEX:** divide rangos `fq=P:[lo TO hi]` cuando una categoría excede el tope de 2 500 resultados de VTEX, y aplica hasta `MAX_VTEX_COLLECT_ATTEMPTS = 4` pases de reintento subdividiendo geométricamente rangos grandes (`hi > 10_000`) si persisten errores HTTP `500`.
  4. Validación del **Contrato Bronze v2** (`inspect_bronze.py --gate`).
  5. Materialización en tablas bimestrales (`precios` y `productos` mediante [`scripts/tables.py`](../scripts/tables.py)).
  6. Sincronización Silver/Identidad (`fichas` e `identidad`) y reconstrucción de vistas Gold (`historial.py`).
  7. Cálculo de métricas SRE (`kpis.py`) y rotación local: retención de **7 días** para Bronze crudo/logs/metrics.
- **Reglas Operativas (`D0`–`D13`):** documentadas en [`docs/operacion-diaria.md`](operacion-diaria.md), cubren SLA mínimo de cobertura, manejo de bloqueos (`exit 3`), validación de esquemas y alertas.
- **Archivo Bimestral y Telemetría:** [`scripts/tables.py`](../scripts/tables.py) empaqueta bimestres con `SHA256SUMS` y respaldo PostgreSQL para Google Drive (`make subido PERIODO=YYYY-MM_YYYY-MM`), mientras [`scripts/kpis.py`](../scripts/kpis.py) mantiene la serie histórica en `data/metrics/kpis_diarios.parquet`.

---

## 5. Normalización Silver e Identidad Canónica (`E1.8`)

- **Fichas Técnicas Silver ([`scripts/matching/extractor.py`](../scripts/matching/extractor.py), [`scripts/matching/fichas.py`](../scripts/matching/fichas.py)):** normaliza marca, submarca, nombre base sin envase, cantidad, unidad base (`g`, `ml`, `unid`), multiplicidad (`pack`), línea/variedad y atributos nutricionales hacia `data/silver/fichas.parquet`.
- **Base de Datos PostgreSQL 14 ([`sql/migrations/001_base_schema.sql`](../sql/migrations/001_base_schema.sql), [`sql/migrations/002_e183_identidad.sql`](../sql/migrations/002_e183_identidad.sql)):** registra `extraction_runs`, dimensiones maestras (`dim_product_family`, `dim_trade_item`, `dim_comparison_group`), `trade_item_gtin`, `matching_version`, `matching_run`, `match_decision`, `match_review_queue` y el puente histórico **SCD Tipo 2** `bridge_sku_trade_item`.
- **Cascada Determinística ([`scripts/matching/identidad.py`](../scripts/matching/identidad.py)):**
  - `N1`: cruce exacto por GTIN GS1 Mod-10.
  - `N1b`: cruce por GTIN cuando coincide factor de multipack/contenido.
  - `N2`: clave estructurada `(marca, producto_base, contenido_norm, unidad)` protegida por guardas de marcas y submarcas en conflicto.
- **Capa Probabilística y Revisión Humana:** [`scripts/matching/fs_model.py`](../scripts/matching/fs_model.py) y [`scripts/matching/probabilistico.py`](../scripts/matching/probabilistico.py) implementan Fellegi-Sunter v1 para encolar candidatos ambiguos en `match_review_queue`, resueltos por operador en [`scripts/matching/revisar.py`](../scripts/matching/revisar.py).
- **Grupos Equivalentes y Recuperación:** [`scripts/matching/equivalentes.py`](../scripts/matching/equivalentes.py) agrupa sustitutos comparables sin marca según [`config/matching/comparacion.json`](../config/matching/comparacion.json); [`scripts/matching/verify_recovery.py`](../scripts/matching/verify_recovery.py) audita respaldos `pg_dump -Fc`.

---

## 6. Capa Gold (`data/historial.duckdb`) y Analítica Reproducible

- **Vistas Gold ([`scripts/historial.py`](../scripts/historial.py)):** expone `precios`, `productos`, `fichas`, `identidad`, `mismo_producto` y `equivalentes` sobre `data/historial.duckdb`:
  - Excluye sellers marketplace de terceros (`NOT COALESCE(es_marketplace, FALSE)`) para comparaciones retail consistentes.
  - Incluye un parser SQL de promociones multicompra (ej. `3x2`, `2x`, y descuentos en segunda unidad tipo `'2do a X%'`) para calcular `precio_efectivo_unitario`.
- **Módulos Analíticos ([`scripts/analisis/`](../scripts/analisis/)):**
  - Canasta básica ponderada con pesos oficiales INEI ([`config/analisis/canasta_inei.json`](../config/analisis/canasta_inei.json)).
  - Auditoría de descuentos ficticios sobre ventanas de 30 y 7 días (`auditoria_descuentos.py`).
  - Segmentación por hitos de campaña y Black Friday (`segmentacion_campana.py`).
  - Detector de *shrinkflation* por reducción de contenido neto vs. precio (`shrinkflation.py`).
- **Estudio Reproducible y Reporte Semanal:** el notebook (`make analisis`, [`analisis/construir_notebook.py`](../analisis/construir_notebook.py) + [`analisis/auditar_cifras.py`](../analisis/auditar_cifras.py)) corre en su entorno aislado `VENV_ANALISIS`, mientras [`scripts/reporte_semanal.py`](../scripts/reporte_semanal.py) genera un HTML autónomo sin dependencias CDN en `data/reports/reporte_semanal_<fecha>.html`.

---

## 7. Automatización Local (`systemd --user`) e Integración Continua

- **Temporizadores `systemd --user` ([`ops/systemd/`](../ops/systemd/)):**
  - `retail-intel-daily.timer` / `.service`: corrida diaria a las `06:00 America/Lima`.
  - `retail-intel-weekly.timer` / `.service`: reporte semanal domingos a las `23:00 America/Lima`.
  - Ambos cargan variables y credenciales opcionales desde `EnvironmentFile=-%h/.config/retail-intel-pe/env` y se instalan con `make install-timer`.
- **GitHub Actions CI ([`.github/workflows/ci.yml`](../.github/workflows/ci.yml)):**
  - Disparado en `push` a `main`, `pull_request` hacia `main` y `workflow_dispatch`.
  - Job `pytest` (Python `3.12`, dependencias fijadas en `requirements.lock.txt`, `pytest -q`).
  - Job `rust` (`rust-ingestor/`, `cargo fmt --check`, `cargo clippy --all-targets --locked -- -D warnings`, `cargo test --locked`).

---

## 8. Historial de Versiones

| Versión | Fecha | Documento | Cambios Principales |
| :--- | :--- | :--- | :--- |
| `0.1.5` | 2026-11-13 | [`docs/architecture-e1.md`](architecture-e1.md) | Arquitectura inicial Fase E1 + E1.5 (Rust ingestor, Bronze 29 cols, caché Tottus, esquema PostgreSQL base). |
| `0.2.0` | 2026-11-27 | `docs/architecture.md` | Arquitectura integral `E1`–`E1.8`: Contrato Bronze v2, orquestador `daily_run.py` + bisección/sub-rangos VTEX, ciclo bimestral, Silver + PostgreSQL (`N1`/`N1b`/`N2`, SCD2, Fellegi-Sunter v1), Gold `historial.duckdb`, analítica INEI/shrinkflation/reporte semanal, `systemd --user` y CI en GitHub Actions. |
