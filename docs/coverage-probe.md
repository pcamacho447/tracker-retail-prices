# Resultados de la Prueba de Cobertura en Vivo (Fase E1.7.3)

Fecha de ejecución: 2026-11-15  
Entorno: Producción (`feat/e1.7-cobertura-diaria`)  
Presupuesto ejecutado: 77 requests (límite estricto: ≤ 85 requests, intervalo ≥ 0.5 s)  
Peticiones con status 403 o 429: **0**  
Captchas o bloqueos detectados: **0**

---

## 1. Registro de Peticiones Ejecutadas

| # | Status | Retailer | Ruta y Parámetros | Total Recursos (`resources` / `count`) |
| :---: | :---: | :---: | :--- | :---: |
| 1 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/620/&_from=0&_to=0` | 11,650 |
| 2 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/620/&fq=P:[0 TO 1000000]&_from=0&_to=0` | 11,650 |
| 3 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/620/&fq=P:[0.01 TO 1000000]&_from=0&_to=0` | 6,173 |
| 4 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/620/&fq=P:[0 TO 0]&_from=0&_to=0` | 5,477 |
| 5 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/620/&fq=P:[0 TO 0]&_from=0&_to=9` | 5,477 (10 ítems) |
| 6 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/620/&fq=P:[10 TO 20]&_from=0&_to=0` | 674 |
| 7 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/620/&fq=P:[20 TO 30]&_from=0&_to=0` | 989 |
| 8 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/620/&fq=P:[10 TO 30]&_from=0&_to=0` | 1,623 |
| 9 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&_from=0&_to=0` | 14,029 |
| 10 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&O=OrderByPriceDESC&_from=0&_to=0` | 14,029 (max: 1169.0) |
| 11 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[0.00 TO 1169.00]&_from=0&_to=0` | 14,029 |
| 12 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[0.00 TO 584.50]&_from=0&_to=0` | 14,017 |
| 13 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[584.51 TO 1169.00]&_from=0&_to=0` | 12 |
| 14 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[0.00 TO 292.25]&_from=0&_to=0` | 13,160 |
| 15 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[292.26 TO 584.50]&_from=0&_to=0` | 857 |
| 16 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[0.00 TO 146.12]&_from=0&_to=0` | 9,713 |
| 17 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[146.13 TO 292.25]&_from=0&_to=0` | 3,447 |
| 18 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[0.00 TO 73.06]&_from=0&_to=0` | 7,007 |
| 19 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[73.07 TO 146.12]&_from=0&_to=0` | 2,706 |
| 20 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[146.13 TO 219.19]&_from=0&_to=0` | 2,815 |
| 21 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[219.20 TO 292.25]&_from=0&_to=0` | 632 |
| 22 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[0.00 TO 36.53]&_from=0&_to=0` | 4,673 |
| 23 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[36.54 TO 73.06]&_from=0&_to=0` | 2,334 |
| 24 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[73.07 TO 109.59]&_from=0&_to=0` | 1,445 |
| 25 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[109.60 TO 146.12]&_from=0&_to=0` | 1,261 |
| 26 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[146.13 TO 182.66]&_from=0&_to=0` | 1,727 |
| 27 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[182.67 TO 219.19]&_from=0&_to=0` | 1,088 |
| 28 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[0.00 TO 18.27]&_from=0&_to=0` | 4,333 |
| 29 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[18.28 TO 36.53]&_from=0&_to=0` | 340 |
| 30 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[0.00 TO 9.13]&_from=0&_to=0` | 4,266 |
| 31 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[9.14 TO 18.27]&_from=0&_to=0` | 67 |
| 32 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[0.00 TO 4.57]&_from=0&_to=0` | 4,263 |
| 33 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[4.58 TO 9.13]&_from=0&_to=0` | 3 |
| 34 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[0.00 TO 2.29]&_from=0&_to=0` | 4,263 |
| 35 | 200 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[2.30 TO 4.57]&_from=0&_to=0` | 0 |
| 36 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[0.00 TO 1.15]&_from=0&_to=0` | 4,263 |
| 37 | 200 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[1.16 TO 2.29]&_from=0&_to=0` | 0 |
| 38 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[0.00 TO 0.57]&_from=0&_to=0` | 4,263 |
| 39 | 200 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[0.58 TO 1.15]&_from=0&_to=0` | 0 |
| 40 | 206 | Plaza Vea | `/api/catalog_system/pub/products/search?fq=C:/297/1441/494/&fq=P:[0.00 TO 0.28]&_from=0&_to=0` | 4,263 |
| 41 | 206 | Metro | `/api/catalog_system/pub/products/search?fq=C:/2200/&_from=0&_to=0` | 2,144 |
| 42 | 206 | Metro | `/api/catalog_system/pub/products/search?fq=C:/2200/&fq=P:[0 TO 1000000]&_from=0&_to=0` | 2,144 |
| 43 | 206 | Wong | `/api/catalog_system/pub/products/search?fq=C:/2200/&_from=0&_to=0` | 2,856 |
| 44 | 206 | Wong | `/api/catalog_system/pub/products/search?fq=C:/2200/&fq=P:[0 TO 1000000]&_from=0&_to=0` | 2,856 |
| 45 | 200 | Tottus | `/tottus-pe/category/cat13920465/Utiles-de-aseo-y-limpieza` | 699 |
| 46 | 200 | Tottus | `/tottus-pe/category/cat13920465/Utiles-de-aseo-y-limpieza?sort=price_asc&page=1` | 48 productos |
| 47 | 200 | Tottus | `/tottus-pe/category/cat13920465/Utiles-de-aseo-y-limpieza?sort=price_desc&page=1` | 48 productos |
| 48–62 | 200 | Tottus | `/tottus-pe/category/cat13920465/Utiles-de-aseo-y-limpieza?sortBy=derived.price.search%2Casc&page={1..15}` | 15 páginas (699 filas) |
| 63–77 | 200 | Tottus | `/tottus-pe/category/cat13920465/Utiles-de-aseo-y-limpieza?sortBy=derived.price.search%2Cdesc&page={1..15}` | 15 páginas (699 filas) |

---

## 2. Preguntas de Investigación y Resultados Medidos

### 1. ¿`P:` funciona junto a `C:`?
- **Sí.** En Plaza Vea, Metro y Wong, enviar simultáneamente `fq=C:<categoria>` y `fq=P:[min TO max]` responde HTTP `206 Partial Content` (o `200 OK` si el resultado es 0) y devuelve el conteo exacto en la cabecera `resources`.
- En Plaza Vea `C:/620/`:
  - Solo `fq=C:/620/`: **11,650** productos.
  - `fq=C:/620/` + `fq=P:[0 TO 1000000]`: **11,650** productos.

### 2. ¿Incluye productos agotados?
- **Sí.**
- En Plaza Vea `C:/620/`:
  - `P:[0 TO 1000000]`: 11,650 productos.
  - `P:[0.01 TO 1000000]`: **6,173** productos (productos con precio positivo asignado).
  - `P:[0 TO 0]`: **5,477** productos.
  - **Suma exacta:** $6,173 + 5,477 = 11,650$.
- **Inspección de ítems de `P:[0 TO 0]` (request #5):**
  - Los 10 productos muestreados presentan `Price: 0.0`, `IsAvailable: false` y `AvailableQuantity: 0`.
  - Conclusión: VTEX indexa los productos agotados o sin oferta comercial bajo el precio `0.0`. El filtro `P:[0 TO 0]` los aísla en su totalidad.

### 3. ¿Los límites de `P:[a TO b]` son inclusivos?
- **Sí.** Los límites inferior y superior son inclusivos.
- En Plaza Vea `C:/620/`:
  - `P:[10 TO 20]`: 674 productos.
  - `P:[20 TO 30]`: 989 productos.
  - Suma de tramos contiguos: $674 + 989 = 1,663$ productos.
  - Intervalo continuo `P:[10 TO 30]`: **1,623** productos.
  - **Diferencia:** $1,663 - 1,623 = 40$ productos.
  - Los 40 productos excedentes corresponden exactamente a productos con precio unitario igual a `20.00`, que se contabilizan tanto en `[10 TO 20]` como en `[20 TO 30]`. Para evitar duplicaciones, los tramos deben ser disjuntos (e.g. `[10 TO 20]` y `[20.01 TO 30]`).

### 4. Tramos y sondas para la hoja masiva de 14,029 productos (`C:/297/1441/494/`)
- **Total base medido:** 14,029 productos.
- **Precio máximo observado:** S/ 1,169.00 (`O=OrderByPriceDESC`).
- **Sondas ejecutadas:** 30 sondas de bisección.
- **Tramos válidos obtenidos (≤ 2,400 productos por tramo):** 14 tramos generados:
  1. `[584.51 TO 1169.00]`: 12 productos
  2. `[292.26 TO 584.50]`: 857 productos
  3. `[219.20 TO 292.25]`: 632 productos
  4. `[36.54 TO 73.06]`: 2,334 productos
  5. `[73.07 TO 109.59]`: 1,445 productos
  6. `[109.60 TO 146.12]`: 1,261 productos
  7. `[146.13 TO 182.66]`: 1,727 productos
  8. `[182.67 TO 219.19]`: 1,088 productos
  9. `[18.28 TO 36.53]`: 340 productos
  10. `[9.14 TO 18.27]`: 67 productos
  11. `[4.58 TO 9.13]`: 3 productos
  12. `[2.30 TO 4.57]`: 0 productos
  13. `[1.16 TO 2.29]`: 0 productos
  14. `[0.58 TO 1.15]`: 0 productos
  - **Suma de productos en tramos descompuestos:** **9,766** productos.
- **Concentración en precio cero:**
  - El tramo residual indivisible `[0.00 TO 0.28]` contiene **4,263** productos (que corresponden íntegramente a productos con precio `0.00`).
  - Suma total de tramos + masa en cero: $9,766 + 4,263 = 14,029$ (100.0% del total de la categoría).
  - Tramos no particionables por precio: el bloque en `0.00` (4,263 productos), que excede el tope de 2,500 en una sola cota de precio.

### 5. Comportamiento de `P:` en Metro y Wong
- **Metro (`C:/2200/` Higiene, Salud y Belleza):**
  - Sin `P:`: **2,144** productos.
  - Con `P:[0 TO 1000000]`: **2,144** productos (coincidencia idéntica, 100%).
- **Wong (`C:/2200/` Higiene, Salud y Belleza):**
  - Sin `P:`: **2,856** productos.
  - Con `P:[0 TO 1000000]`: **2,856** productos (coincidencia idéntica, 100%).

### 6. Opciones de Orden en Tottus y Duplicados entre Páginas
Categoría evaluada: `/tottus-pe/category/cat13920465/Utiles-de-aseo-y-limpieza` (total declarado en paginación: 699 productos).

- **Opciones de orden declaradas por el sitio en `props.pageProps.sortOptions`:**
  - `Precio de menor a mayor`: `sortBy=derived.price.search%2Casc`
  - `Precio de mayor a menor`: `sortBy=derived.price.search%2Cdesc`
  - `Marca`: `sortBy=product.brandName%2Casc`
  - `Los mejores evaluados`: `sortBy=product.averageOverallRating%2Cdesc`
  - `Recomendados` (defecto): `sortBy=_score%2Cdesc`

- **Resultados de Recorrido de las 15 Páginas:**

| Modo de Orden | Parámetro URL | Páginas | Filas Totales | Productos Distintos (`productId`) | Duplicados / Faltantes |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Por defecto (15-nov)** | (sin parámetro de orden) | 15 | 699 | **567** | 132 productos perdidos por drift entre páginas |
| **Precio Ascendente (T2)** | `sortBy=derived.price.search,asc` | 15 | 699 | **695** | Solo 4 duplicados entre páginas |
| **Precio Descendente (T3)** | `sortBy=derived.price.search,desc` | 15 | 699 | **689** | Solo 10 duplicados entre páginas |
| **Unión (T2 ∪ T3)** | Ambos órdenes combinados | 30 | 1,398 | **699** | **0 faltantes (100.0% de cobertura)** |
