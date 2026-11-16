# Tablas Livianas, Catálogo Bimestral e Historial (`tablas.md`)

Esta guía describe el modelo de datos analítico de `retail-intel-pe`, los esquemas de Parquet, el ciclo de vida bimestral y las consultas típicas en DuckDB.

---

## 1. Esquema y Claves de Unión

El sistema extrae diariamente datos limpios del almacenamiento Bronze crudo y los organiza en dos tablas livianas:

### 1.1. Tabla Diaria de Precios (`precios`)
- **Ubicación:** `data/tablas/precios/dt=YYYY-MM-DD.parquet`
- **Granularidad:** 1 fila por combinación `(retailer, sku_id)` observada en el día (la de mayor `scraped_at`).
- **Esquema (`PRECIOS_SCHEMA`):**
  - `dt` (`date32`): Fecha de negocio en hora Lima (UTC-5).
  - `retailer` (`string`): Identificador de la tienda (`plazavea`, `metro`, `wong`, `tottus`).
  - `sku_id` (`string`): Código SKU único del producto en el retailer.
  - `seller_name` (`string`): Nombre del vendedor o tienda.
  - `category_path` (`string`): Ruta taxonómica observada.
  - `list_price` (`float64`): Precio de lista regular o tachado.
  - `selling_price` (`float64`): Precio de venta u oferta general.
  - `card_price` (`float64`): Precio especial con tarjeta de fidelización (Oh!, Cencosud, CMR), si aplica.
  - `card_program` (`string`): Nombre del programa de tarjeta (`oh`, `cencosud`, `cmr`).
  - `promociones` (`list<string>`): Lista ordenada de etiquetas de promociones vigentes (e.g. `2X9.9`, `2DO A 50%`, `Tag - Metro X`).

> [!NOTE]
> **Política de Productos Agotados (Fase E1.7.4):** Por decisión del propietario, los productos sin stock o sin oferta activa **no se recolectan** a partir de la fase E1.7.4 (se filtran en la consulta con `P:[0.01 TO 999999.99]`). Las plataformas VTEX indexan productos agotados con precio 0.00, lo cual no aporta al análisis de tendencias de precios. En consecuencia:
> - Un SKU ausente de la tabla `precios` en una fecha determinada indica que el producto se encontraba **agotado** o **retirado** del catálogo de la tienda ese día.
> - Si un producto recolectado llegase a presentar `selling_price` nulo por inconsistencias de catálogo, se preserva en la tabla para trazabilidad.
> - El volumen de productos agotados declarados por cada departamento se contabiliza durante el descubrimiento diario y se informa en el reporte como **Agotados declarados**.

### 1.2. Tabla Bimestral de Productos (`productos`)
- **Ubicación:** `data/tablas/productos/<periodo>.parquet` (e.g. `2026-11_2026-12.parquet`)
- **Granularidad:** 1 fila por combinación `(retailer, sku_id)` a lo largo del bimestre.
- **Esquema (`PRODUCTOS_SCHEMA`):**
  - `retailer` (`string`): Identificador del retailer.
  - `sku_id` (`string`): Código SKU.
  - `product_id` (`string`): ID de producto padre o identificador de catálogo.
  - `ean` (`string`): Código de barras EAN/GTIN-13 validado.
  - `raw_name` (`string`): Nombre del producto según el retailer.
  - `brand` (`string`): Marca.
  - `category_path` (`string`): Categoría del catálogo.
  - `measurement_unit` (`string`): Unidad de medida declarada (`un`, `kg`, etc.).
  - `unit_multiplier` (`float64`): Multiplicador de unidad de venta.
  - `product_url` (`string`): Enlace canonical a la página del producto.
  - `first_seen` (`date32`): Primera fecha del bimestre en la que se observó el producto.
  - `last_seen` (`date32`): Última fecha del bimestre en la que se observó el producto.

### 1.3. Clave de Unión
Ambas tablas se relacionan de forma unívoca a través de la clave compuesta:
```sql
ON precios.retailer = productos.retailer AND precios.sku_id = productos.sku_id
```

---

## 2. Pesos Medidos y Almacenamiento

Mediciones empíricas tomadas el 15 de noviembre de 2026 sobre 92,414 productos observados en Lima:

| Recurso | Peso Medido | Retención / Frecuencia | Espacio Estimado |
|---|---|---|---|
| **Tabla diaria `precios`** | **0.65 MB / día** | Diaria (se consolida al cerrar bimestre) | ~20 MB / mes (~240 MB / año) |
| **Tabla catálogo `productos`** | **~4 MB / bimestre** | Bimestral (se actualiza diariamente) | ~24 MB / año |
| **Paquete bimestral para Drive** | **~45–50 MB / bimestre** | 1 vez cada 2 meses | ~300 MB / año en Google Drive |
| **Crudo Bronze (`data/bronze/`)** | **162 MB / día** (88% `raw_payload`) | **7 días** de retención en disco | ~1.1 GB en disco local |

El uso de tablas livianas reduce el volumen de almacenamiento histórico en más del **99%** en comparación con almacenar el JSON crudo a largo plazo (59 GB/año vs ~300 MB/año).

---

## 3. Ciclo de Vida Bimestral y Subida Manual a Google Drive

Para eliminar la dependencia de credenciales OAuth de `rclone` y evitar costos de infraestructura en la nube, el almacenamiento histórico adopta un flujo de subida manual cada 2 meses:

```
[ Ingesta Diaria ]
       │
       ▼
[ Construcción Tablas ] ──> data/tablas/precios/dt=YYYY-MM-DD.parquet
       │                    data/tablas/productos/<periodo>.parquet
       ▼
[ Poda Crudo (7 días) ] ──> Se elimina data/bronze/dt=D si D < today - 7
       │
       │ Al finalizar bimestre (today > end_date)
       ▼
[ Empaquetado Automático ] ──> data/para_drive/retail-intel-<periodo>/
                                ├── precios_<periodo>.parquet
                                ├── productos_<periodo>.parquet
                                ├── reportes/
                                ├── LEEME.txt
                                └── SHA256SUMS
       │
       ▼ (El propietario sube la carpeta a mano a su Drive)
       │
       ▼
[ Confirmación de Subida ] ──> `make subido PERIODO=<periodo>`
                                ├── Valida SHA256SUMS
                                ├── Escribe marca data/tablas/subidos/<periodo>.json
                                └── Elimina paquete y tablas locales del bimestre
```

### 3.1. Confirmación de Subida
Tras subir la carpeta generada en `data/para_drive/` a su Google Drive personal, el propietario ejecuta:
```bash
make subido PERIODO=2026-11_2026-12
```
Este comando valida la integridad de los archivos contra `SHA256SUMS`, registra la marca en `data/tablas/subidos/` y borra de forma segura las tablas locales y el paquete para recuperar espacio en disco.

### 3.2. Consulta del Historial Descargado
Cuando se desea realizar análisis sobre datos históricos archivados:
1. Descargar la carpeta `retail-intel-<periodo>` desde Google Drive hacia `data/historial/`.
2. Ejecutar:
   ```bash
   make historial
   ```
3. El comando valida checksums y genera `data/historial.duckdb` exponiendo las vistas unificadas `precios` y `productos` (combinando paquetes descargados y tablas locales actuales).

---

## 4. Consultas de Ejemplo en DuckDB

### 4.1. Serie de Tiempo de Precios de un SKU Específico
```sql
SELECT 
    dt,
    retailer,
    sku_id,
    list_price,
    selling_price,
    card_price,
    promociones
FROM precios
WHERE retailer = 'metro' AND sku_id = '101'
ORDER BY dt;
```

### 4.2. Precio Promedio Semanal por Categoría (Excluyendo Agotados)
```sql
SELECT 
    date_trunc('week', dt) AS semana,
    retailer,
    category_path,
    COUNT(*) AS observaciones,
    ROUND(AVG(selling_price), 2) AS precio_promedio,
    ROUND(MIN(selling_price), 2) AS precio_minimo,
    ROUND(MAX(selling_price), 2) AS precio_maximo
FROM precios
WHERE selling_price IS NOT NULL
GROUP BY 1, 2, 3
ORDER BY semana DESC, retailer, category_path;
```

### 4.3. Consulta Combinada con Catálogo de Productos
```sql
SELECT 
    p.dt,
    p.retailer,
    pr.brand,
    pr.raw_name,
    pr.ean,
    p.category_path,
    p.selling_price,
    p.card_price,
    p.promociones
FROM precios p
JOIN productos pr
    ON p.retailer = pr.retailer AND p.sku_id = pr.sku_id
WHERE p.dt = '2026-11-15'
  AND p.selling_price IS NOT NULL
ORDER BY p.selling_price DESC
LIMIT 10;
```
