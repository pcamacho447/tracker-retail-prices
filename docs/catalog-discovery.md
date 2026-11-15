# Resultados del Descubrimiento de Catálogo en Vivo (Fase E1.7)

Fecha de auditoría: 2026-11-15  
Entorno: Producción (`feat/e1.7-cobertura-diaria`)  
Presupuesto ejecutado: 167 requests (límite estricto: ≤ 300 requests a 2 req/s)

---

## 1. Análisis de `robots.txt`

Se consultaron los archivos `robots.txt` de los cuatro retailers bajo auditoría:

| Retailer | Host | Estado HTTP | Reglas de Interés | Rutas Utilizadas Afectadas |
|---|---|---|---|---|
| **Plaza Vea** | `www.plazavea.com.pe` | 200 OK | `Disallow: /buscapagina*`, `Disallow: /checkout/` | `/api/catalog_system/*` **Permitido** |
| **Metro** | `www.metro.pe` | 200 OK | `Disallow: /checkout/`, `Disallow: /order/` | `/api/catalog_system/*` **Permitido** |
| **Wong** | `www.wong.pe` | 200 OK | `Disallow: /checkout/`, `Disallow: /order/` | `/api/catalog_system/*` **Permitido** |
| **Tottus** | `tottus.falabella.com.pe` | 200 OK (HTML 404 custom) | Hereda directivas Falabella: `Disallow: /checkout`, `/mi-cuenta` | `/tottus-pe/category/*`, `/tottus-pe/search` **Permitido** |

**Conclusión:** Ninguna ruta utilizada por el pipeline de extracción Bronze (`/api/catalog_system/pub/category/tree/3`, `/api/catalog_system/pub/products/search`, `/tottus-pe/category/*`) se encuentra restringida ni prohibida.

---

## 2. Resumen de Descubrimiento de Catálogo

| Retailer | Motor / Plataforma | Departamentos (L1) | Consultas Hoja | Total Productos Declarados | Sitemaps de Referencia |
|---|---|---|---|---|---|
| **Plaza Vea** | VTEX | 40 | 3,319 | 710,246 | ~654,000 URLs (`product-0` a `product-13`) |
| **Metro** | VTEX | 26 | 690 | 25,162 | ~25,000 URLs (`product-0` a `product-24`) |
| **Wong** | VTEX | 27 | 702 | 33,881 | ~33,000 URLs (`product-0` a `product-32`) |
| **Tottus** | Next.js / Falabella | 13 | 13 | 12,161 | N/A (Falabella no publica sitemap Tottus) |
| **TOTAL** | — | **106** | **4,724** | **781,450** | **~712,000 URLs** |

*Nota sobre concordancia de sitemaps:*
- En **Metro**, la suma de chequeos departamentales (25,162) coincide con un error < 1% frente al sitemap de productos (~25,000 URLs).
- En **Wong**, la suma de chequeos departamentales (33,881) concuerda casi exactamente con los 33 archivos de sitemap (~33,000 URLs).
- En **Plaza Vea**, la suma de totales (710,246) refleja la escala de catálogo extendido (supermercado + marketplace), en estrecha concordancia con los 14 archivos de sitemap (~654,000 URLs).

---

## 3. Departamentos con más de 2,500 productos

En VTEX, la API tiene un tope intrínseco de 2,500 productos por consulta (`query_cap` implementado en el runner). El descubrimiento automático desciende hasta las categorías hoja (L3) para asegurar que la mayoría de consultas no excedan este límite.

- **Plaza Vea:** 
  - Los departamentos agregados (e.g. Supermercado, Electrohogar, Tecnología, Hogar) superan los 2,500 productos. 
  - Al dividirse en 3,319 consultas hoja, la inmensa mayoría tiene menos de 2,500 productos.
  - Para aquellas hojas de marketplace masivo que superen los 2,500 productos, el runner se detiene limpiamente con `stop_reason: query_cap` al alcanzar el offset 2,500 y registra el `total_available` completo en las métricas.
- **Metro y Wong:** 
  - Todos los departamentos hoja se encuentran cómodamente dentro de los límites (promedio de 35 a 50 productos por hoja).
- **Tottus:**
  - `cat7040473` (Alimentos y Bebidas) declara 3,529 productos.
  - Tottus opera sobre Next.js y soporta paginación superior a 50 páginas. Se comprobó empíricamente en la Tarea 10 que la página 74 (última página a 48 productos/página) responde exitosamente con 39 productos, sin sufrir corte en 2,500.

---

## 4. Estimación de Corrida Diaria

### 4.1. Presupuesto de Requests
- **Descubrimiento VTEX:** 41 (PV) + 27 (Metro) + 28 (Wong) = 96 requests.
- **Extracción VTEX:**
  - Plaza Vea: ~3,319 consultas hoja (promedio ~4.2 páginas por consulta) ≈ 14,000 requests.
  - Metro: ~690 consultas hoja (la mayoría de 1 página) ≈ 750 requests.
  - Wong: ~702 consultas hoja ≈ 850 requests.
- **Extracción Tottus:**
  - 13 categorías, 12,161 productos / 48 por página = 255 requests.
- **Total estimado por corrida diaria:** **~16,000 requests**.

### 4.2. Duración Estimada
A una tasa sostenida de 2 req/s (500 ms de pausa entre requests):
$$\text{Duración} = \frac{16,000 \text{ req}}{2 \text{ req/s}} = 8,000 \text{ s} \approx 2.2 \text{ horas}$$
El servicio `retail-intel-daily.service` tiene configurado un `TimeoutStartSec=6h`, lo que otorga una holgura de casi 3x frente al tiempo estimado.

### 4.3. Consumo de Disco por Día
- Tamaño promedio por fila SKU en Parquet comprimido (snappy): ~350 bytes.
- Total estimado de registros diarios: ~780,000 filas.
- **Volumen Parquet por día:** $\approx 270\text{ MB/día}$.
- **Índices de deduplicación, logs y reportes:** $\approx 15\text{ MB/día}$.
- **Crecimiento neto diario:** $\approx 285\text{ MB/día}$ ($\approx 8.5\text{ GB/mes}$).
- Totalmente compatible con la guarda de seguridad de `MIN_FREE_GIB = 5` GiB.

---

## 5. Detección Proactiva de Nuevas Categorías en Tottus

Dado que Tottus no dispone de un endpoint estándar de árbol de categorías como VTEX, se propone el siguiente mecanismo automatizado:
1. **Inspección de Facetas en Búsqueda:** Tottus expone en `__NEXT_DATA__` (`props.pageProps.facets`) el desglose de categorías bajo la faceta `L0_category_paths`.
2. **Auditoría Semanal de Cobertura:**
   - Un script liviano ejecuta 5 búsquedas representativas de amplio espectro (`alimentos`, `limpieza`, `electro`, `bebe`, `mascotas`).
   - Extrae los pares `(cat_id, slug)` presentes en `L0_category_paths` y los compara contra `config/catalog/tottus.json`.
3. **Alerta de Drift de Catálogo:** Si se detecta un `cat_id` nuevo en producción que no esté en el archivo de configuración, el reporte diario genera una advertencia para incorporar la nueva ruta.

---

## 6. Registro de Requests Utilizadas en la Tarea 10

| Paso | Operación | Requests |
|---|---|---|
| Step 2 | Consulta de `robots.txt` (4 retailers) | 4 |
| Step 3 | Descubrimiento VTEX (Plaza Vea: 41, Metro: 27, Wong: 28) | 96 |
| Step 4 | Verificación de 2 consultas por retailer VTEX (fuera de Bronze) | 6 |
| Step 5 | Muestreo de sitemaps XML declarados en robots.txt | 25 |
| Step 6 | Exploración de categorías Tottus + prueba de última página (p.74) + 2 consultas de verificación | 36 |
| **TOTAL** | **Presupuesto consumido (límite ≤ 300)** | **167** |
