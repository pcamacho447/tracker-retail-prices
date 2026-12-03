# Diseño — Auditoría forense de extracción y cálculo de precios (`2026-11-26` a `2026-12-01`)

- **Fecha:** 2026-12-01 · **Tipo:** estudio forense de calidad de datos (no modifica código ni tablas productivas)
- **Estado:** Aprobado por el propietario (Enfoque A)

## 1. Intención y por qué
Responder con evidencia verificable si los precios están bien extraídos y bien calculados en los últimos días, determinando la causa raíz de cifras inusualmente altas (`S/ 4,000`–`S/ 7,000`+): si se originan en el ingestor Rust (`Bronze`), en la transformación a tablas (`precios`/`productos`), en contaminación de *marketplace*, en errores de unidades/dosis de `fichas.py` (`precio_por_unidad_base`), en mala categorización o en productos reales de lujo. El resultado incluye una **lista curada solo de productos activos hoy (`2026-12-01`) con sus `product_url`** para contrastar los precios extraídos directamente en las páginas web de cada cadena.

## 2. Objetivos, no-objetivos y anti-objetivos
- **Objetivos:**
  1. Auditar la fidelidad en 3 capas: `Bronze (raw_payload JSON)` → `precios/productos` → `fichas / precio_unitario / equivalentes / mismo_producto`.
  2. Cuantificar y clasificar automáticamente toda anomalía de precios en los últimos días (`2026-11-26` a `2026-12-01`, con línea base desde `2026-11-15`), separando error de extracción, error de cálculo/unidad, ruido de marketplace y valor legítimo.
  3. Entregar un **reporte Markdown auditado** (`docs/analisis/auditoria-extraccion-precios-2026-12-01.md`) con gráficos de diagnóstico (300 DPI) y cifras 100 % trazables a `docs/analisis/assets/auditoria_extraccion_2026-12-01.json`.
  4. Entregar la **lista de verificación web solo de hoy (`2026-12-01`)** en Markdown clicable (`docs/analisis/lista-revision-links-2026-12-01.md`) y CSV editable (`docs/analisis/assets/lista-revision-links-2026-12-01.csv`) con columnas listas para anotar el precio real observado en la web.
- **No-objetivos:** modificar `rust-ingestor/`, `scripts/tables.py`, `scripts/matching/fichas.py`, datos Parquet/DuckDB ni actualizar el reporte comercial general (`docs/analisis/reporte-precios-retail-pe.md`). Las correcciones de código quedarán como recomendaciones priorizadas tras la revisión web manual.
- **Anti-objetivos:** ocultar o borrar outliers automáticamente; mezclar *marketplace* con canal propio sin etiquetarlo; promediar precios unitarios entre unidades incompatibles (`kg`/`L`/`u`); asumir que un precio alto es bug sin verificar `raw_payload` ni incluir una muestra de control de precios normales.

## 3. Restricciones
- **Solo lectura estricta:** `duckdb.connect('data/historial.duckdb', read_only=True)` y lectura *read-only* de `data/bronze/dt=*/retailer=*/part-*.parquet`.
- **Entorno aislado:** usar `.venv` para tests unitarios (`pytest`) y `~/.local/share/venvs/retail-analisis` para la ejecución completa con gráficos; sin modificar `requirements.lock.txt`, `.venv`, fixtures productivos ni `state/tottus_ean_cache.json`.
- **Reproducibilidad y red:** semilla determinística fija `20261201`; cero llamadas HTTP automáticas durante el análisis; figuras PNG a 300 DPI; `make verify` (Rust + Python) debe seguir en verde.

## 4. Enfoques considerados
1. **Enfoque A (elegido) — Auditoría forense en 3 capas + lista priorizada y muestra de control de hoy (`2026-12-01`).** Aísla con rigor la capa exacta donde nace cada anomalía (`Bronze`, `precios`, `fichas`/`precio_unitario`) y permite validar tanto sospechosos como precios normales. *Trade-off:* no actualiza el informe comercial general.
2. **Enfoque B — Triaje rápido solo de precios extremos.** Rápido, pero no verifica `raw_payload` ni detecta errores silenciosos en precios cotidianos (como `unit_multiplier`).
3. **Enfoque C — Actualizar el estudio completo (`15 nov – 01 dic`) con capítulo de auditoría.** Demasiado amplio antes de confirmar la calidad de extracción.

## 5. Diseño de la auditoría y entregables

### 5.1 Ventana temporal y fuentes
- **Ventana principal ("últimos días"):** `2026-11-26` a `2026-12-01` (`5` capturas en `historial.duckdb`: `26, 27, 29, 30 nov y 01 dic`; se documenta explícitamente que `2026-11-28` existe en Bronze pero no está materializado en `precios`, sin alterar tablas).
- **Línea base histórica:** `2026-11-15` a `2026-12-01` (`13` capturas) únicamente para detectar saltos anómalos respecto a la mediana previa de cada SKU.
- **Corte exclusivo de links:** `dt = 2026-12-01`.

### 5.2 Seis módulos de auditoría forense
1. **Fidelidad `Bronze (raw_payload) → precios/productos` (`dt = 2026-12-01`):** re-parseo independiente del JSON crudo (`commertialOffer.Price`, `ListPrice` para VTEX; `prices[]` para Falabella/Tottus) comparando contra las columnas extraídas en Bronze y en `precios` (tolerancia `S/ 0.01`, contemplando que `tables.py` rellena `list_price = selling_price` cuando `bronze.list_price IS NULL`), más chequeo de inversiones (`selling_price > list_price + 0.01`, `card_price > selling_price + 0.01`, `selling_price <= 0` o nulos) y consistencia de `seller_id` / `es_marketplace` (incluyendo conteo explícito de `es_marketplace IS NULL`).
2. **Precios absolutos extremos (`selling_price` y `list_price`):** perfilado separado de **canal propio** vs. **marketplace**; detección robusta intra-departamento por cadena usando *z-score* modificado sobre log-precio (`|z_MAD| > 3.5` e IQR `Q3 + 3×IQR`), identificando productos de lujo reales vs. productos mal categorizados vs. precios absurdos de *marketplace*.
3. **Auditoría de `precio_por_unidad_base` y `equivalentes` (`fichas.py`):** clasificación determinística de los casos extremos (`>= S/ 500/kg o L` y outliers `|z_MAD| > 3.5` dentro de cada grupo de `equivalentes`) en 4 causas raíz:
   - `typo_unidad_retailer` (p. ej. `1 g` en harina, `3.785 ml` en quitamanchas, `1.75ml` en licores),
   - `bug_parser_multipack` (p. ej. `200 Sobres de 1 gr c/u` sin multiplicar),
   - `bug_parser_dosis_mg` (suplementos donde `mg` de principio activo se tomó como peso neto),
   - `formato_pequeno_legitimo` (azafrán, sérums, aceites esenciales).
4. **Productos `al_peso` y `unit_multiplier != 1.0`:** inventario por cadena VTEX (`0.1`, `0.2`, `0.25`, `0.5`, `1.2 kg`), comparando `selling_price`, `unit_multiplier` y `factor_base` de `fichas` para detectar posibles dobles divisiones o mezcla precio/kg vs. precio/fracción.
5. **Dinámica de saltos bruscos (`2026-11-26` a `2026-12-01`) y brechas entre cadenas (`mismo_producto`):** SKUs con variación `>= 2.0×` entre capturas recientes, brecha `max/min > 2.0×` entre cadenas para el mismo producto canónico, y resumen del impacto de la regla activa `auditoria_ofertas_30d` (`n_obs_30d >= 10`).
6. **Lista de revisión manual de hoy (`2026-12-01`) — Solo productos usados en el análisis:**
   - **Bloque P0 (Críticos):** cualquier discrepancia `raw_payload` vs. `precios`, todos los extremos absolutos canal propio (`>= S/ 1,000` + mal categorizados detectados), top `15` de marketplace absurdo (`>= S/ 3,000`), y top `30` de `precio_por_unidad_base` rotos (balanceados por causa raíz).
   - **Bloque P1 (Sospechosos):** muestra de productos `al_peso` (`unit_multiplier != 1`, hasta `20`), saltos `>= 2.0×` activos hoy (hasta `20`) y brechas `> 2.0×` en `mismo_producto` hoy (con el link de cada cadena involucrada).
   - **Bloque Control (Normalidad):** muestra estratificada aleatoria (`n = 40`: `10` por cadena, semilla `20261201`, cubriendo cuartiles de precio) para estimar tasa de exactitud global con IC 95 % de Wilson tras la revisión web.
   - **Formato:** tabla Markdown clicable (`docs/analisis/lista-revision-links-2026-12-01.md`) + CSV (`docs/analisis/assets/lista-revision-links-2026-12-01.csv`) con columnas `prioridad`, `categoria_alerta`, `retailer`, `canal`, `sku_id`, `raw_name`, `departamento`, `list_price`, `selling_price`, `card_price`, `precio_unitario`, `medida_base`, `factor_base`, `unit_multiplier`, `causa_probable`, `product_url`, `precio_web_observado`, `coincide_web`, `comentario`.

### 5.3 Orquestación con Superpowers y agentes `va-data-ai`
- **`va-data-engineer`:** verificación de la trazabilidad `Bronze (raw_payload)` → `precios/productos` → `fichas` (reglas VTEX/Falabella, `unit_multiplier`, `es_marketplace`).
- **`va-sql-pro`:** revisión y optimización de consultas DuckDB (prevención de duplicados, *joins* limpios, manejo de nulos y particiones).
- **`va-data-scientist`:** validación estadística (`exploratory-data-analysis` + `statistical-analysis`: `z_MAD` en escala logarítmica, estratificación de control, IC de Wilson y sensibilidad de métricas sin contaminantes).
- **`va-data-analyst`:** revisión de taxonomía de fallos, narrativa ejecutiva del reporte Markdown y priorización práctica de la lista de URLs.

## 6. Lo que queda al constructor
Diseño estético exacto de los gráficos 300 DPI (respetando la paleta fija por cadena: Plaza Vea rojo, Metro amarillo-ocre, Wong verde, Tottus azul), redacción detallada de las secciones del reporte y ordenamiento fino dentro de cada bloque de prioridad.
