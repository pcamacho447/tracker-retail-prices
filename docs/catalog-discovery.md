# Resultados del Descubrimiento de Catálogo en Vivo (Fase E1.7 / E1.7.1)

Fecha de auditoría: 2026-11-15  
Entorno: Producción (`feat/e1.7-cobertura-diaria`)  
Presupuesto ejecutado: 167 requests (límite estricto: ≤ 300 requests a 2 req/s)

---

## 1. Análisis de `robots.txt`

Se consultaron y guardaron localmente los archivos `robots.txt` de los cuatro retailers bajo auditoría (`data/scratch/robots/*.txt`):

| Retailer | Host | Estado HTTP | Reglas Declaradas Reales | Afección a Rutas Usadas |
|---|---|---|---|---|
| **Plaza Vea** | `www.plazavea.com.pe` | 200 OK | `Disallow: /checkout`, `Disallow: /sitemap/brand-{1,2,3}.xml` | `/api/catalog_system/*` **Permitido** |
| **Metro** | `www.metro.pe` | 200 OK | `Disallow: /img/*`, `/account/*`, `/login/*`, `/checkout/*`, `/quick-view/*`, `/espiar/*`, `/buscapagina/*`; `Allow: /colecciones/*` | `/api/catalog_system/*` **Permitido** |
| **Wong** | `www.wong.pe` | 200 OK | `Disallow: /img/*`, `/account/*`, `/login/*`, `/checkout/*`, `/busca/*`, `/quick-view/*`, `/espiar/*`, `/Site/*.aspx`; `Allow: /colecciones/*` | `/api/catalog_system/*` **Permitido** |
| **Tottus** | `tottus.falabella.com.pe` | 200 OK | **El host no publica `robots.txt`** (responde con página HTML «Página no encontrada» de 872 KB) | `/tottus-pe/category/*`, `/tottus-pe/search` **Permitido** |

**Conclusión:** Ninguna regla de `robots.txt` prohíbe las rutas de catálogo que usamos (`/api/catalog_system/pub/category/tree/3`, `/api/catalog_system/pub/products/search`, `/tottus-pe/category/*`).

---

## 2. Resumen del Catálogo Total Descubierto

| Retailer | Motor / Plataforma | Departamentos (L1) | Consultas Hoja | Total Productos Declarados | Sitemaps de Referencia (Muestreo) |
|---|---|---|---|---|---|
| **Plaza Vea** | VTEX | 40 | 3,319 | 710,246 | ~654,000 URLs estimadas (14 archivos `product-0`..`product-13`) |
| **Metro** | VTEX | 26 | 690 | 25,162 | ~25,000 URLs estimadas (25 archivos `product-0`..`product-24`) |
| **Wong** | VTEX | 27 | 702 | 33,881 | ~33,000 URLs estimadas (33 archivos `product-0`..`product-32`) |
| **Tottus** | Next.js / Falabella | 13 | 13 | 12,161 | N/A (Falabella no publica sitemap para Tottus) |
| **TOTAL** | — | **106** | **4,724** | **781,450** | **~712,000 URLs estimadas** |

*Nota metodológica sobre sitemaps:*
Se muestrearon 25 requests sobre un total de 72 archivos de sitemap declarados. Las cifras de URLs son estimaciones aproximadas basadas en la cantidad de archivos multiplicada por su capacidad supuesta (~1,000 URLs/archivo en Metro/Wong y ~47,000 URLs/archivo en Plaza Vea).

---

## 3. Departamentos con más de 2,500 productos y Tope por Consulta

En VTEX, la API tiene un tope técnico de 2,500 productos por consulta (`query_cap`).
- **Medición de descubrimiento:** Durante la fase de descubrimiento solo se midieron los totales a nivel de departamento (L1). El total de productos por consulta hoja individual se medirá de forma efectiva durante la primera corrida completa mediante la cabecera `resources` (`total_available`), y cualquier consulta truncada será reportada con las alertas `D2_INCOMPLETE` o `D3_LOW_COVERAGE`.
- **Plaza Vea:** Los departamentos masivos (Abarrotes, Limpieza, Electrohogar, Tecnología) superan los 2,500 productos agregados, pero el árbol se descompone en hojas de nivel 3 o 4 para minimizar el impacto del tope.
- **Tottus:** `cat7040473` (Alimentos y Bebidas) declara 3,529 productos. Se comprobó empíricamente que su paginación Next.js soporta páginas avanzadas: la página 74 (última a 48 ítems/página) respondió con 39 productos válidos sin corte en 2,500.

---

## 4. Métricas Medidas en el Piloto (Disco y Tráfico)

A diferencia de estimaciones genéricas de filas tabulares, la medición empírica sobre los archivos Parquet ZSTD del piloto (`data/bronze/dt=2026-11-14/`) evidencia el impacto de almacenar el payload completo (`raw_payload`):

| Retailer | Bytes / Fila SKU (ZSTD) | % Ocupado por `raw_payload` | Tráfico Medido / Página (20 ítems) |
|---|---|---|---|
| **Plaza Vea** | 2,197 B | 84 % | ~0.723 MB |
| **Metro** | 8,132 B | 97 % | ~0.723 MB |
| **Wong** | 6,886 B | 96 % | ~0.723 MB |
| **Tottus** | 643 B | 40 % | ~0.150 MB |

- **Escenario Catálogo Completo (Descartado):** Extraer los 781,450 productos declarados representaría ~2 GB/día de almacenamiento Parquet y ~12 GB/día de transferencia de red, de los cuales el 96% en Plaza Vea corresponde a productos de marketplace fuera del negocio de supermercado.

---

## 5. Alcance Supermercado (Decisión del Propietario)

Para evitar saturación con categorías no relevantes de marketplace (e.g. tecnología, electrohogar, vestuario), el propietario determinó **restringir la recolección exclusivamente al rubro supermercado**: alimentos, bebidas (incluyendo alcohólicas) y limpieza. El 15-nov-2026 el propietario amplió el alcance a **higiene y cuidado personal y mascotas**; sigue fuera bebé. En Plaza Vea, Belleza (`C:/1138/`, 37,228 productos) queda fuera: es un departamento aparte de Cuidado Personal y Salud (decisión del planificador, editable en `scope.json`). En Metro y Wong la higiene viene en un solo departamento, "Higiene, Salud y Belleza", que entra completo.

El alcance está formalizado en `config/catalog/scope.json` y `config/catalog/tottus.json`:

### Departamentos en Alcance y Totales Medidos

#### Plaza Vea (16 departamentos, total: 77,753 productos)
- `C:/431/` Abarrotes: 3,388
- `C:/399/` Limpieza: 4,720
- `C:/4180/` Vinos, licores y cervezas: 1,865
- `C:/493/` Panadería y Pastelería: 1,142
- `C:/478/` Desayunos: 1,095
- `C:/2/` Bebidas: 770
- `C:/621/` Quesos y Fiambres: 715
- `C:/845/` Lácteos y Huevos: 620
- `C:/1383/` Mercado Saludable: 582
- `C:/77/` Frutas y Verduras: 541
- `C:/814/` Carnes, Aves y Pescados: 430
- `C:/1046/` Packs: 421
- `C:/210/` Congelados: 282
- `C:/1073/` Pollo Rostizado y Comidas Preparadas: 267
- `C:/297/` Cuidado Personal y Salud: 49,265
- `C:/620/` Mascotas: 11,650

#### Metro (14 departamentos, total: 14,023 productos)
- `C:/1700/` Abarrotes: 2,984
- `C:/1900/` Limpieza: 1,186
- `C:/2100/` Cervezas, Vinos y Licores: 1,358
- `C:/1001253/` Desayuno: 1,188
- `C:/1001436/` Lácteos: 846
- `C:/1800/` Aguas y Bebidas: 651
- `C:/1001327/` Carnes, Aves y Pescados: 580
- `C:/800/` Frutas y Verduras: 568
- `C:/1001374/` Panadería y Pastelería: 507
- `C:/1400/` Embutidos y Fiambres: 451
- `C:/1200/` Congelados: 378
- `C:/1001402/` Comidas y Rostizados: 215
- `C:/2200/` Higiene, Salud y Belleza: 2,144
- `C:/2000/` Mascotas: 967

#### Wong (16 departamentos, total: 19,230 productos)
- `C:/1700/` Abarrotes: 3,826
- `C:/1900/` Limpieza: 1,245
- `C:/2100/` Cervezas, Vinos y Licores: 2,801
- `C:/1001253/` Desayuno: 1,525
- `C:/1001436/` Lácteos: 1,046
- `C:/1800/` Aguas y Bebidas: 720
- `C:/1001327/` Carnes, Aves y Pescados: 685
- `C:/800/` Frutas y Verduras: 638
- `C:/1001374/` Panadería y Pastelería: 607
- `C:/1400/` Embutidos y Fiambres: 426
- `C:/1200/` Congelados: 513
- `C:/1001402/` Comidas y Rostizados: 258
- `C:/1001739/` Vive Sano: 957
- `C:/2200/` Higiene, Salud y Belleza: 2,852
- `C:/2000/` Mascotas: 1,018
- `C:/1001673/` Dermocosmética: 113

#### Tottus (4 categorías, total: 6,215 productos)
- `/tottus-pe/category/cat7040473/Alimentos-y-bebidas`: 3,529
- `/tottus-pe/category/cat13920465/Utiles-de-aseo-y-limpieza`: 699
- `/tottus-pe/category/cat40498/Belleza-higiene-y-salud`: 1,718
- `/tottus-pe/category/cat8050466/Mascotas`: 269

### Estimación Previa y Medición Real de Almacenamiento (15-nov-2026)

- **Total productos en alcance:** **117,221 productos declarados** (85% menos que el catálogo total sin filtrar). Plaza Vea Cuidado Personal y Salud aporta 49,265 por sí solo.
- **Volumen de requests diario estimado:** **~3,700 requests** (productos/50 + una página parcial por hoja; 1,246 hojas VTEX) (incluyendo descubrimiento con scope y paginación a 50 ítems/página en VTEX y 48 en Tottus).
- **Duración estimada:** **~30–40 minutos** a 2 req/s.
- **Almacenamiento Crudo Medido (15-nov-2026):** **162 MB/día de Parquet Bronze** (88% del peso concentrado en la columna `raw_payload`, principalmente planes de cuotas bancarias en Metro y colecciones internas).
- **Nuevo Esquema de Guardado Liviano (Fase E1.7.3):**
  - **Tabla diaria `precios`:** ~0.65 MB/día (~240 MB/año).
  - **Tabla catálogo `productos`:** ~4 MB por bimestre (~24 MB/año).
  - **Retención de crudo:** 7 días de almacenamiento Bronze local (~1.1 GB de espacio acotado en disco).
  - **Paquetes bimestrales:** ~50 MB por bimestre (~300 MB/año) subidos manualmente a Google Drive por el propietario sin herramientas externas ni credenciales permanentes.
- **Hojas con más de 2,500 productos:** Se corrigen mediante particionamiento por rangos de precio `fq=P:[min TO max]` a nivel de departamento, validado en la prueba de cobertura y formalizado en la fase E1.7.4.

---

## 6. Tramos de Precio por Departamento (Fase E1.7.4)

Para mitigar definitivamente el tope de 2,500 productos de VTEX y recuperar productos colgados de categorías intermedias (sin requerir recorrer miles de hojas individuales), la fase E1.7.4 introduce el **descubrimiento por tramos de precio a nivel departamental**:

### 6.1. Mecanismo de Bisección (`split_by_price`)
1. **Conteo inicial del departamento:** Para cada departamento en alcance, se ejecutan dos consultas `resources`:
   - Total declarado: `fq=C:<dep_id>` (almacenado como `total_all`).
   - Total con precio: `fq=C:<dep_id>&fq=P:[0.01 TO 999999.99]` (almacenado como `total`).
   - Los productos con precio 0.00 corresponden a artículos agotados y quedan excluidos de la recolección.
2. **Bisección recursiva:** Si el total con precio supera `SLICE_TARGET = 2400`, el rango se subdivide recursivamente.
   - **Punto de corte (`split_point`):** Se calcula la media geométrica entera `round(sqrt(lo * hi))`, acotada entre S/ 1.00 (`100` céntimos) y S/ 10,000.00 (`1_000_000` céntimos) para concentrar cortes en rangos de consumo masivo. Si cae fuera o coincide con un extremo, se recurre al punto medio aritmético.
   - **Sondeo unilateral:** Se consulta únicamente el sub-rango izquierdo `[lo, mid]`; el conteo del sub-rango derecho se obtiene de forma exacta por diferencia aritmética (`total - left_count`), ahorrando el 50% de las peticiones de sondeo.
3. **Fusión de tramos contiguos (`merge_adjacent`):** Una vez concluida la bisección, los tramos adyacentes cuya suma de productos sea menor o igual a 2,400 se fusionan en un único tramo continuo.
4. **Cobertura exhaustiva y disjunta:** Los tramos generados cubren de forma continua y sin solapamiento desde S/ 0.01 hasta S/ 999,999.99 (`[lo, mid]`, `[mid + 0.01, hi]`).

### 6.2. Formato de Consulta y Codificación de URLs
- **En el plan JSON (`data/catalog/dt=YYYY-MM-DD/<retailer>.json`):**
  ```json
  "C:/431/ P:[0.01 TO 25.40]"
  ```
- **En la petición HTTP enviada a VTEX:**
  El adaptador codifica los parámetros como pares `fq` separados con codificación URL de corchetes y espacios:
  ```http
  /api/catalog_system/pub/products/search?fq=C:/431/&fq=P:%5B0.01%20TO%2025.40%5D&_from=0&_to=49
  ```

### 6.3. Constantes de Particionamiento
- `PRICE_FLOOR_CENTS = 1` (S/ 0.01)
- `PRICE_CEIL_CENTS = 99_999_999` (S/ 999,999.99)
- `SLICE_TARGET = 2400` (objetivo por tramo, dejando 100 productos de margen frente al tope 2,500)
- `MAX_COUNT_PROBES_PER_RETAILER = 200` (límite estricto de seguridad para sondeos de conteo por cadena)

### 6.4. Respaldo y Manejo de Fallos
Si cualquier consulta de conteo falla o no retorna la cabecera `resources`, el proceso de descubrimiento falla inmediatamente sin emitir un plan parcial o corrupto. En tal circunstancia, el orquestador diario (`daily_run.py`) activa automáticamente el plan del día anterior (`D7_PLAN_FALLBACK`), garantizando la continuidad de la recolección.

### 6.5. Evidencia Experimental
Este diseño fue contrastado y validado empíricamente en `docs/coverage-probe.md`, confirmando que:
- La sintaxis `fq=P:[lo TO hi]` opera de forma consistente en Plaza Vea, Metro y Wong.
- Los límites son inclusivos y no generan duplicados ni huecos en las fronteras de corte.
- Recupera más de 20,000 productos omitidos previamente en subcategorías que excedían el tope de 2,500 en Plaza Vea y productos vinculados a niveles intermedios de la taxonomía.

---

## 7. Detección Proactiva de Nuevas Categorías en Tottus

Dado que Tottus opera sobre Next.js y no dispone de árbol VTEX:
1. Las facetas de categoría se encuentran en `props.pageProps.facets` bajo la clave `L0_category_paths`.
2. Una auditoría periódica de búsqueda puede rastrear términos clave (`alimentos`, `limpieza`) para detectar si se incorporan nuevos IDs o slugs departamentales en `config/catalog/tottus.json`.

---

## 8. Registro de Requests Utilizadas en la Tarea 10

| Paso | Operación | Requests |
|---|---|---|
| Step 2 | Consulta de `robots.txt` (4 retailers) | 4 |
| Step 3 | Descubrimiento VTEX (Plaza Vea: 41, Metro: 27, Wong: 28) | 96 |
| Step 4 | Verificación de 2 consultas por retailer VTEX (fuera de Bronze) | 6 |
| Step 5 | Muestreo de sitemaps XML declarados en robots.txt | 25 |
| Step 6 | Exploración de categorías Tottus + prueba de última página (p.74) + 2 consultas de verificación | 36 |
| **TOTAL** | **Presupuesto consumido (límite ≤ 300)** | **167** |
