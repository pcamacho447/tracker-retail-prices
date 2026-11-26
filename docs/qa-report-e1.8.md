# Reporte QA de Cierre — Fase E1.8 (Identidad Canónica, Matching sin LLM y Equivalentes)

- **Fecha:** 2026-11-25
- **Rama:** `feat/e1.8-identidad` (commit base de código `ee3c547`)
- **Especificación:** `docs/superpowers/specs/2026-11-16-e1.8-identidad-y-matching-sin-llm-design.md`
- **Entorno verificado:** Linux, PostgreSQL `14.24` (puerto `5433`, base `retail_intel`), Python `.venv` (Polars `2.1.0`, DuckDB `2.0.0`), Rust `ingestor v1.5.0`.
- **Dependencias nuevas instaladas:** **0** (`git diff main -- requirements.lock.txt` vacío; sin SDK de LLM ni RapidFuzz/scikit-learn/embeddings).

---

## 1. Resumen Ejecutivo por Subfase

| Subfase | Alcance entregado | Evidencia principal | Estado |
|---|---|---|---|
| **E1.8.1** | Conjunto de referencia etiquetado (1,260 pares + 420 nombres), evaluador con etiqueta vigente, baseline `v0`, dictamen QA independiente | `docs/qa-report-e1.8.1.md`, `make referencia-verificar` (`sello: OK`, `0` pendientes, `κ = 0.8630`) | **CERRADA** |
| **E1.8.2** | Reglas y diccionarios versionados (`v1.0.0+9fee9d8a84a8`), extractor/comparador tri-estado, `fichas.parquet` (106,493 SKUs, 881 MB RAM streaming), vistas Gold `precio_unitario` y `mismo_producto`, hito `test` `v1` | `docs/referencia/e1.8.2-comparativa-v0-vs-v1.md`, `docs/referencia/metricas-v1-test-2026-11-25.md` | **CERRADA** |
| **E1.8.3** | Migraciones numeradas `001`–`003`, cliente `psql`/`COPY`, motor determinístico `N1`/`N1b`/`N2` + SCD2 en PostgreSQL 14, verificación de recuperación en sandbox, respaldo `pg_dump` en paquetes bimestrales, paso diario fail-safe (`D13_IDENTIDAD_FAILED`) | `docs/referencia/e1.8.3-verificacion-postgres.md`, `make identidad-verify-recovery` (5/5 OK) | **CERRADA** |
| **E1.8.4** | Pesos Fellegi-Sunter `v1` congelados (`fs-v1.0.0+ea10e5ac07d8`, `n3_auto_enabled=false`), benchmark `B4`/`B5`, generador de candidatos (`make identidad-candidatos`), CLI interactiva (`make revisar-cola`) con 50 revisiones humanas reales (49 `MATCH` / 1 `NON_MATCH`) | `docs/referencia/e1.8.4-b4-b5-fs.md` (`B4 = 97.35 %`, `B5 = 50.3 % N2 / 73.5 % N2+FS`) | **CERRADA** |
| **E1.8.5** | Grupos de comparación declarativos sin marca (`cg-v1.0.0+aaf4f387a8e0`, 29 tipos en 7 macro-categorías, 161 grupos activos, 5,566 Trade Items), vista Gold `equivalentes` en `data/historial.duckdb` y actualización automática en `daily_run.py` | `config/matching/comparacion.json`, `scripts/matching/equivalentes.py`, `scripts/historial.py` | **CERRADA** |

---

## 2. Matriz de Criterios de Aceptación (§ 10 del Spec)

| Criterio | Meta | Medición verificada | Dictamen |
|---|---|---|---|
| **A1** | 0 aprobaciones automáticas en negativos difíciles F2 | `v0`: 21 → `v1` (test): **5** (0 `UNCERTAIN`), precisión N2 test **99.44 %** (`tottus-otras 89/89 = 100 %`) | **Reportado con cautela** (ver `metricas-v1-test-2026-11-25.md`; N3 automático apagado) |
| **A2** | Precisión ≥ 99 % y Wilson inf. ≥ 97 % por nivel automático | N1 y N2 cumplen precisión puntual; N3 permanece apagado (`n3_auto_enabled=false`) | **Cumple en niveles activos** (N3 desactivado) |
| **A3** | Conflicto crítico nunca sale como match automático | Probado en `tests/test_matching_comparador.py`, `tests/test_matching_identidad.py` y `tests/test_matching_probabilistico.py` | **CUMPLE** |
| **A4** | Sin red fuera de Postgres local; `requirements.lock.txt` sin SDK LLM | `git diff main -- requirements.lock.txt` vacío | **CUMPLE** |
| **A5** | Decisiones humanas (`H`) inviolables por procesos automáticos | Verificado en sandbox real (`make identidad-verify-recovery`: `inviolabilidad_humana_a5: ok=True`) y `test_matching_revisar.py` | **CUMPLE** |
| **B1–B2** | Extracción F1 y falsos conflictos F3 | Medido y auditado en `docs/referencia/e1.8.2-comparativa-v0-vs-v1.md` | **MEDIDO** |
| **B3** | Blocking ≥ 98 % recall y ≤ 300 cands/query | **100 %** (`180/180` en test F2), **99.35 %** en F3 con **134.2** cands/producto | **CUMPLE** |
| **B4** | Par verdadero en Top-5 ≥ 95 % | **97.35 %** (1,947/2,000 en F3; v0 era 90.0 %) | **CUMPLE** |
| **B5** | Recall sin código ≥ 50 % en F3 | **50.3 %** solo N2 / **73.5 %** N2+FS | **CUMPLE** |
| **C1–C3** | Rendimiento en este equipo (frío ≤ 5 min / ≤ 4 GB; sin cambios ≤ 2 s) | `fichas`: 17.88 s frío / 881 MB RAM; `identidad`: 32.22 s frío / 882 MB RAM; rerun sin cambios: 0 escrituras en 2.87 s (0.019 s en sandbox) | **CUMPLE** (C4 escala ×5 marcada como no medida en carga sintética de 500k) |
| **C5** | Sin GPU | 100 % CPU (`stdlib`, Polars, DuckDB, PostgreSQL 14) | **CUMPLE** |
| **D1–D4** | Trazabilidad 100 %, determinismo, idempotencia, 1 SKU cambiado | Verificado en producción (`d1_missing_traceability = 0`) y sandbox (`idempotencia_d3_c2`, `rollback_atómico`, `cambio_un_sku_d4`, `pg_dump_restore`) | **CUMPLE** |

---

## 3. Revisión Independiente de Rama y Correcciones Aplicadas

Un agente revisor independiente de solo lectura (`va-surgeon-reviewer`, sin acceso a escritura) auditó `scripts/matching/*.py`, `scripts/historial.py`, `scripts/daily_run.py` y `sql/migrations/*.sql`, emitiendo inicialmente veredicto **NO-SHIP** con **13 hallazgos reales** (3 Críticos, 5 Altos, 3 Medios, 2 Bajos). Todos fueron corregidos en el commit `ee3c547` con pruebas de regresión dedicadas (`tests/test_matching_review_fixes.py` y `tests/test_matching_revisar.py`):

1. **Crítico #1 (`identidad.py`):** refresco in-place de `dim_trade_item` (`tmp_ti_refresh`) cuando un Trade Item queda sin otros SKUs activos o cambia `rule_version`, evitando auto-conflictos y huérfanos.
2. **Crítico #2 (`revisar.py`):** flujo completo de `cambio_sku_humano` (`MATCH` guarda nueva huella y `critical_sig`; `NON_MATCH` desliga el SKU reciclado hacia un Trade Item provisional), cierre atómico de bridge por `(retailer, sku_id)` y descarte automático de ítems hermanos pendientes en cola.
3. **Crítico #3 (`equivalentes.py` y `historial.py`):** selección de unidad (`g`/`ml` vs `u`) por cada regla declarativa (rescatando papel higiénico con metraje `"30m"`) y validación estricta de compatibilidad de unidades en la vista Gold `equivalentes` con respaldo de `dim_trade_item.contenido_total`.
4. **Alto #4 (`identidad.py` y `revisar.py`):** detección alcanzable de `colision_gtin_distinto` en el alta `N1` y `ON CONFLICT ... DO UPDATE` en `trade_item_gtin` al fusionar manualmente.
5. **Alto #5 (`extractor.py` e `identidad.py`):** cotas numéricas (`1..5000` unidades, `< 1e6` valor, `< 1e7` base) para impedir `numeric field overflow` / `INT4` por títulos con fechas o EANs pegados a tallas `L`/`U`/`G`.
6. **Alto #6 (`identidad.py`):** `_trade_item_to_ext` alineado con `extract_record_v1` (`norm_text`, recuperación de marca multipalabra con espacios, `head` desde el título y deducción de `contenido_es`).
7. **Alto #7 (`fichas.py`):** semántica upsert en `build_fichas` para preservar fichas de bimestres archivados tras `make subido`.
8. **Alto #8 (`identidad.py`):** cálculo de `es_marketplace` sobre todos los `precios/dt=*.parquet` locales en vez de solo los últimos 3 días.
9. **Medio #9 (`probabilistico.py`, `revisar.py`, `identidad.py`, `equivalentes.py`, `historial.py`):** ruptura de simetría entre provisionales en `--retailer all`, `pg_advisory_xact_lock` en transacciones escritoras y reconstrucción atómica de `data/historial.duckdb` vía archivo temporal.
10. **Medio #10 (`daily_run.py`):** `run_identity_step` actualiza `fichas.parquet` y `historial.duckdb` incluso cuando `PGDATABASE` no está configurado, cumpliendo su contrato.
11. **Medio #11 (`equivalentes.py`, `daily_run.py`):** regex precompiladas en `load_comparison_rules` y omisión de reescritura completa de `equivalentes` cuando `skus_processed == 0` y la versión de reglas ya coincide.
12. **Bajo #12 (`probabilistico.py`, `db.py`):** copia productiva `config/matching/idf_v0.json` y resolución dinámica del cliente PostgreSQL más reciente en `/usr/lib/postgresql/*/bin/`.
13. **Bajo #13 (`sql/migrations/003_e185_align_varchar.sql`):** alineación de `match_review_log.suggested_match` a `VARCHAR(48)` y `bridge_sku_trade_item.(rule_version, model_version)` a `VARCHAR(80)`.

---

## 4. Evidencia de Comandos Ejecutados al Cierre

```text
$ make verify
Rust: cargo fmt --check && cargo clippy --all-targets --locked -- -D warnings && cargo test --locked
  src/lib.rs:  150 passed; 0 failed
  src/main.rs:  15 passed; 0 failed
Python: .venv/bin/pytest -q
  293 passed in 15.65s

$ make identidad-migrate
PostgreSQL conectado: db=retail_intel user=balonzifer ver=14.24 (Ubuntu 14.24-0ubuntu0.22.04.1)
Migraciones aplicadas=['003_e185_align_varchar.sql'] omitidas=['001_base_schema.sql', '002_e183_identidad.sql']

$ make equivalentes && make historial
Grupos de comparación (cg-v1.0.0+aaf4f387a8e0): grupos=161 trade_items_asignados=5566/92534
Historial abierto: data/historial.duckdb (714,611 filas en precios, 106,493 productos únicos)

$ make identidad-verify-recovery
Invariantes producción (D1 + SCD2): OK (d1_missing_traceability=0, bridge_active=106493, bridge_closed=49)
Pruebas de recuperación en sandbox aislado: TODAS OK
  - idempotencia_d3_c2: OK (0.019 s)
  - rollback_atómico: OK
  - cambio_un_sku_d4: OK
  - inviolabilidad_humana_a5: OK
  - pg_dump_restore: OK

$ make identidad-backup
Respaldo generado: data/backups/retail_intel_2026-11-25.dump (sha256=470daf711a3dc276...)

$ make referencia-verificar
sello: OK | ids desconocidos: 0 | zonas: 1260 iguales | pendientes: 0 | nombres: 420/420
```

---

## 5. Lo que Queda Fuera de Alcance / Decisiones Exclusivas del Propietario

- **No verificado:** escala sintética `×5` (~500k registros, criterio `C4`); actualmente medido sobre 106,493 SKUs reales (`~32 s` frío, `~882 MB` RAM).
- **N3 automático:** permanece apagado (`n3_auto_enabled = false`); toda unión sin código/llave exacta sigue pasando por revisión humana (`make revisar-cola`, 450 candidatos `abstencion_n3` pendientes).
- **Acciones reservadas al propietario (no ejecutadas automáticamente):**
  - Merge de `feat/e1.8-identidad` a `main`, `git push` y creación de tags.
  - Activación del temporizador systemd (`make install-timer && systemctl --user enable --now retail-intel-daily.timer`).
  - Manejo de `state/tottus_ean_cache.json` (dejado intacto en disco según preferencia del propietario).
