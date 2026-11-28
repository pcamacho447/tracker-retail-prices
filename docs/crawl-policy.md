# Política de Rastreo Operativa (`docs/crawl-policy.md`)

**Estado:** Vigente para recolección diaria E1.7 · **Alcance:** Ingestor Bronze (`rust-ingestor`, contrato `2.0.0`) · **Retailers cubiertos:** `plazavea`, `metro`, `wong`, `tottus`

Este documento describe exclusivamente los controles de acceso HTTP, límites de tasa y reglas operativas verificadas en el código fuente del ingestor, junto con las decisiones de gobierno aprobadas por el propietario para la recolección periódica.

---

## 1. Superficie de Endpoints y Alcance de Acceso

El ingestor accede **únicamente a endpoints públicos de catálogo/búsqueda y páginas públicas de detalle de producto (PDP)**. No utiliza inicio de sesión, cuentas de usuario, cookies de sesión autenticada ni bypass de controles de acceso.

| Retailer | Adaptador | Base URL verificada | Endpoints consultados | Autenticación / Login |
| :--- | :--- | :--- | :--- | :---: |
| `plazavea` | `VtexAdapter` | `https://www.plazavea.com.pe` | Árbol: `GET /api/catalog_system/pub/category/tree/3`<br>Búsqueda: `GET /api/catalog_system/pub/products/search?fq=C:/{depto}/&fq=P:[a TO b]&_from={offset}&_to={to}` | No |
| `metro` | `VtexAdapter` | `https://www.metro.pe` | Árbol: `GET /api/catalog_system/pub/category/tree/3`<br>Búsqueda: `GET /api/catalog_system/pub/products/search?fq=C:/{depto}/&fq=P:[a TO b]&_from={offset}&_to={to}` | No |
| `wong` | `VtexAdapter` | `https://www.wong.pe` | Árbol: `GET /api/catalog_system/pub/category/tree/3`<br>Búsqueda: `GET /api/catalog_system/pub/products/search?fq=C:/{depto}/&fq=P:[a TO b]&_from={offset}&_to={to}` | No |
| `tottus` | `FalabellaListingAdapter` | `https://tottus.falabella.com.pe` | Listado por categorías: `GET /tottus-pe/category/{cat}/{nombre}?sortBy=derived.price.search%2C{asc\|desc}&page={page}` (o búsqueda libre `GET /tottus-pe/search?Ntt={termino}&page={page}`) + PDP pública `GET {product_url}` solo si `--enrich-tottus-pdp` está activo | No |

### Reglas de extracción asociadas al tráfico

- **Tamaño de página VTEX:** `VtexAdapter::build_page_url` y `fetch_page` acotan `page_size` con `page_size.clamp(1, 50)`.
- **Enriquecimiento PDP en Tottus (`--enrich-tottus-pdp`):** Desactivado por defecto en la CLI y prohibido en la corrida diaria. Cuando se habilita manualmente, solo consulta la PDP de SKUs cuyo `ean` en el listado es `None` y que no poseen entrada previa en la caché (`state/tottus_ean_cache.json`) con `pdp_checked == true` y `source == "tottus_pdp_ssr"`.
- **Contexto geográfico (`--postal-code`):** Ningún adaptador implementa aún contexto geográfico real (`RetailerAdapter::applies_geo_context()` retorna `false`). Por diseño, `--postal-code` no modifica las peticiones HTTP enviadas a los retailers y se registra `NULL` en Bronze, trazando el valor solicitado únicamente en `metrics-*.json`.

---

## 2. Límites de Tasa, Reintentos, User-Agent y Freno ante Bloqueos

Todos los controles HTTP están centralizados en `RateLimitedHttpClient` (`rust-ingestor/crates/ingestor/src/http.rs`):

| Parámetro | Valor implementado | Detalle |
| :--- | :--- | :--- |
| **Tasa máxima de peticiones** | **`2 req/s`** | Máximo 2 peticiones por segundo hacia un mismo dominio |
| **Ráfaga permitida (burst)** | **`1`** | Sin acumulación de ráfagas |
| **Concurrencia HTTP** | Secuencial por corrida CLI | Instancia única compartida entre listado y PDPs, espera asíncrona sobre limitador |
| **Timeout por petición** | **`20 s`** | Timeout de conexión y lectura |
| **Reintentos máximos** | **`3` reintentos** | Hasta 4 intentos totales por URL en errores transitorios |
| **Política de backoff** | Exponencial **`500 ms * 2^attempt`** (`429`/transporte) y **`4,000 ms * 2^attempt`** (`5xx`) | Intervalos `500 ms, 1,000 ms, 2,000 ms` para `429`/transporte; `4 s, 8 s, 16 s` (`28 s` acumulados) para `5xx` a fin de superar el caché negativo de borde CDN (~10–20 s) |
| **Códigos HTTP exitosos** | Cualquier `2xx` | Incluye `200 OK` y `206 Partial Content` (VTEX) |
| **Condiciones reintentables** | HTTP `429`, HTTP `5xx` (`500..=599`), errores de transporte y lectura | Espera y reintenta; respeta cabecera `Retry-After` si viene en 429 |
| **Condiciones NO reintentables** | Otros códigos `4xx` (p. ej. `403`, `404`) | Abortan inmediatamente la petición sin reintento local |
| **Cabeceras por defecto** | `Accept: application/json, text/html, application/xhtml+xml;q=0.9, */*;q=0.8`; `Accept-Language: es-PE,es;q=0.9,en;q=0.8` | Cabeceras estándar de contenido y localización |
| **User-Agent identificado** | `retail-intel-pe/<versión> (proyecto personal no comercial; +https://github.com/pcamacho447/tracker-retail-prices)` | Identifica el proyecto y su repositorio público de forma transparente |

### Freno ante Bloqueos (2 consecutivas con 403/429)

- Si dos páginas consecutivas responden con código HTTP `403` o `429`, el recolector aborta inmediatamente esa tienda por el día.
- Marca el estado de la corrida y las consultas restantes como `"blocked"` y sale con código de salida `3`.
- El orquestador diario (`scripts/daily_run.py`) no reintenta la tienda ni aplica plan de respaldo ante un código `3`: la deja por el día, registra la violación `D12_BLOCKED:<r>` en el reporte diario y envía una notificación de escritorio (`notify-send`).
- Un 403/429 aislado seguido de páginas buenas no detiene la tienda. La corrida queda `partial_error` (código 2), el orquestador la reintenta una vez a los 10 minutos y el reporte marca `D2_INCOMPLETE`.
- Un 403/429 durante el descubrimiento deja la tienda por el día (código 3), sin plan de respaldo.

---

## 3. Presupuesto de Peticiones: Medición Diaria vs. Piloto Histórico

### Presupuesto Diario Medido (Fase E1.7, 15-nov-2026)
En la corrida completa con alcance de supermercado y partición por tramos de precio:
- **Total peticiones ejecutadas:** **2,141 requests** más **13 reintentos**.
- **Tiempo total de ejecución:** **~38 minutos** (incluyendo 10 minutos de espera del reintento de orquestación).
- **Incidencias de bloqueo:** **0 respuestas 403/429**.
- **Distribución medida (requests exitosas):**
  - Descubrimiento: 132 (Plaza Vea 63, Metro 31, Wong 38).
  - Recolección: Plaza Vea 1,069, Metro 287, Wong 393, Tottus 260.

### Referencia Histórica: Piloto E1.6 (`<= 65` requests)
*(Histórico)* El piloto inicial de verificación del contrato Bronze v2 utilizó parámetros mínimos:

| Retailer | Comando piloto (parámetros) | Páginas máximas | Presupuesto máximo de requests |
| :--- | :--- | :---: | :--- |
| `plazavea` | `--categories lacteos,abarrotes --page-size 20 --max-pages 2` | 4 | `4` (listado VTEX) |
| `metro` | `--categories lacteos,abarrotes,televisor --page-size 20 --max-pages 2` | 6 | `6` (listado VTEX) |
| `wong` | `--categories lacteos,abarrotes,televisor --page-size 20 --max-pages 2` | 6 | `6` (listado VTEX) |
| `tottus` | `--categories leche --max-pages 1 --enrich-tottus-pdp` | 1 | `1` listado + hasta `48` PDPs = hasta `49` |
| **TOTAL PILOTO** | **4 corridas** | **17 páginas** | **`<= 65` requests HTTP totales** |

---

## 4. Decisiones del propietario y Gobernanza

1. **Identificación del `User-Agent`:**
   - **DECIDIDO (15-nov-2026):** Se implementó el User-Agent identificado del proyecto con enlace al repositorio público y sin correo electrónico:
     `retail-intel-pe/<versión> (proyecto personal no comercial; +https://github.com/pcamacho447/tracker-retail-prices)`.

2. **Revisión de Términos de Servicio (ToS) y `robots.txt` por retailer:**
   - `robots.txt` revisado en E1.7: ninguna de las rutas consultadas (`/api/catalog_system/...`, `/tottus-pe/category/...`) está prohibida por directivas de exclusión de robots (ver detalle en `docs/catalog-discovery.md`).
   - **Términos y condiciones de cada tienda: pendiente de lectura por el propietario.**
   - *Registro de lectura y conformidad del propietario:* ____________________ (Fecha y notas).

3. **Ventanas horarias y cadencia de ejecución:**
   - **DECIDIDO (Fase E1.7):** Cadencia estricta de 1 corrida al día a las 06:00 America/Lima (`UTC-5`) coordinada por `scripts/daily_run.py` y programada con systemd user timer (`retail-intel-daily.timer`), con reintentos únicos tras 10 minutos y límite estricto de 2 req/s. Supervisión en `docs/operacion-diaria.md`.

4. **Alcance de catálogo y prudencia de tráfico:**
   - **DECIDIDO (Fase E1.7.1 y E1.7.2):** Restringido al rubro supermercado (alimentos, bebidas, limpieza, higiene/cuidado personal y mascotas; sin bebé) a través de `config/catalog/scope.json` y `config/catalog/tottus.json`.
   - **Tráfico medido:** La corrida completa representa **2,141 requests/día** (+13 reintentos) en ~38 minutos, sin respuestas 403/429 en esa corrida.
   - **Desactivación permanente de PDPs en Tottus:** Por decisión expresa del propietario, `--enrich-tottus-pdp` **nunca se utiliza en la corrida diaria**.
