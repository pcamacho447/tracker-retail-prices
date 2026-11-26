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
  - `seller_name` (`string`): Nombre del vendedor o tienda. En Tottus, si es nulo y pertenece a venta directa (`TOTTUS_PERU`), se normaliza a `"Tottus"`.
  - `category_path` (`string`): Ruta taxonómica observada.
  - `list_price` (`float64`): Precio de lista regular o tachado. Igual a `selling_price` cuando no hay descuento activo en la tienda.
  - `selling_price` (`float64`): Precio de venta u oferta general.
  - `card_price` (`float64`): Precio especial con tarjeta de fidelización (Oh!, Cencosud, Wong Prime, CMR), si aplica.
  - `card_program` (`string`): Programa de tarjeta de crédito del retailer (`Oh!`, `Cencosud`, `Wong Prime`, `CMR`). Metro y Wong no publican el precio con tarjeta en las páginas de listado del catálogo, por lo que `card_price` casi siempre es nulo allí.
  - `promociones` (`list<string>`): Lista ordenada de etiquetas de promociones vigentes (e.g. `2X9.9`, `2DO A 50%`, `Tag - Metro X`).
  - `seller_id` (`string`): Identificador del vendedor en el retailer (`1` para tienda propia en VTEX, `TOTTUS_PERU` en Tottus, o código de merchant en marketplace).
  - `es_marketplace` (`bool`): Indicador de si el vendedor es un seller externo (`seller_id != OWN_SELLERS[retailer]`). `false` para venta directa de la tienda, `true` para sellers de marketplace, o `null` si no se dispone del identificador.
  - `departamento` (`string`): Nombre normalizado del departamento comercial del producto (primer segmento de categoría en VTEX, o nombre mapeado en Tottus).

> [!NOTE]
> **Política de Productos Agotados:** Se excluyen de la tabla `precios` las filas cuya última observación del día tuvo estado `out_of_stock`. Las plataformas VTEX indexan productos agotados con precio 0.00, lo cual no aporta a la tendencia de precios reales. Un SKU ausente de la tabla `precios` en una fecha determinada indica que el producto se encontraba **agotado** o **retirado** del catálogo de la tienda ese día.

### 1.2. Tabla Bimestral de Productos (`productos`)
- **Ubicación:** `data/tablas/productos/<periodo>.parquet` (e.g. `2026-11_2026-12.parquet`)
- **Granularidad:** 1 fila por combinación `(retailer, sku_id)` a lo largo del bimestre.
- **Esquema (`PRODUCTOS_SCHEMA`):**
  - `retailer` (`string`): Identificador del retailer.
  - `sku_id` (`string`): Código SKU.
  - `product_id` (`string`): ID de producto padre o identificador de catálogo.
  - `ean` (`string`): Código de barras EAN/código crudo declarado en el catálogo.
  - `raw_name` (`string`): Nombre del producto según el retailer.
  - `brand` (`string`): Marca.
  - `category_path` (`string`): Categoría del catálogo.
  - `measurement_unit` (`string`): Unidad de medida declarada (`un`, `kg`, etc.).
  - `unit_multiplier` (`float64`): Multiplicador de unidad de venta.
  - `product_url` (`string`): Enlace canonical a la página del producto.
  - `first_seen` (`date32`): Primera fecha del bimestre en la que se observó el producto.
  - `last_seen` (`date32`): Última fecha del bimestre en la que se observó el producto.
  - `gtin` (`string`): Código GTIN normalizado a 14 dígitos con verificación de dígito verificador GS1 Módulo 10 (`null` si no tiene formato válido o falla la comprobación). Códigos internos de 3 a 7 dígitos quedan en `null`.
  - `gtin_interno` (`bool`): `true` si el GTIN corresponde a rangos GS1 20–29 de uso interno de la cadena (`gtin[1] == '2'`), `false` para GTINs globales estándar, o `null` si `gtin` es nulo.

### 1.3. Claves de Unión, Series de Precio y Comparación entre Tiendas
- **Dentro de la misma tienda (Precios con Productos):**
  ```sql
  ON precios.retailer = productos.retailer AND precios.sku_id = productos.sku_id
  ```
- **Series de tiempo de precio:** Se construyen identificando de manera única por `(retailer, sku_id, seller_id)`. Para estudiar únicamente la oferta de la tienda propia, filtrar `es_marketplace = false`.
- **Comparación de productos entre tiendas:**
  Se realiza uniendo a través de `productos.gtin` cuando no es nulo.
  - Códigos con `gtin_interno = false` son identificadores globales estándar (GS1) comparables entre todas las tiendas que los publiquen.
  - Códigos con `gtin_interno = true` representan prefijos de uso interno de la cadena (GS1 20–29) y únicamente son comparables entre tiendas del mismo grupo empresarial (Metro y Wong, pertenecientes a Cencosud).
  - Tottus no publica códigos de barras en su catálogo público (`gtin` nulo).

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

### 4.3. Comparación de Precios entre Tiendas por GTIN (Barras GS1)
```sql
-- Comparar precio del mismo producto entre Metro y Plaza Vea (venta directa)
WITH prod_gtin AS (
    SELECT retailer, sku_id, gtin, brand, raw_name
    FROM productos
    WHERE gtin IS NOT NULL AND gtin_interno = false
)
SELECT 
    pr1.gtin,
    pr1.brand,
    pr1.raw_name AS nombre_metro,
    p1.selling_price AS precio_metro,
    p2.selling_price AS precio_plazavea,
    ROUND(p1.selling_price - p2.selling_price, 2) AS diff_precio
FROM precios p1
JOIN prod_gtin pr1
    ON p1.retailer = pr1.retailer AND p1.sku_id = pr1.sku_id
JOIN prod_gtin pr2
    ON pr1.gtin = pr2.gtin AND pr2.retailer = 'plazavea'
JOIN precios p2
    ON p2.retailer = pr2.retailer AND p2.sku_id = pr2.sku_id AND p1.dt = p2.dt
WHERE p1.dt = '2026-11-15'
  AND p1.retailer = 'metro'
  AND p1.es_marketplace = false
  AND p2.es_marketplace = false
ORDER BY diff_precio DESC
LIMIT 10;
```

### 4.4. Vistas Gold sobre Fichas Silver (`fichas`, `precio_unitario`, `mismo_producto`)
Cuando existe `data/tablas/fichas/fichas.parquet` (generado con `make fichas`), `make historial` expone tres vistas adicionales en `data/historial.duckdb`:
- **`fichas`:** atributos extraídos con `v1` (`marca_norm`, `combo`, `al_peso`, `unidades`, `contenido_total`, `medida_base`, `factor_base`, `envase`, `tokens_sin_explicar`, `estado_ficha`), huella SHA-256 estable y atributos de origen rescatados de bronze (`orig_tipo_producto`, `orig_contenido_neto`, `orig_presentacion`, `orig_unidades_pack`).
- **`precio_unitario`:** une `precios` con `fichas` y calcula `precio_por_unidad_base` (S/ por `kg`, `L` o `u`), excluyendo combos (`NULL`). En productos pesables (`al_peso = true`, `measurement_unit = 'kg'`), `selling_price` ya viene expresado por kilo (`factor_base = 1.0`).
- **`mismo_producto`:** agrupa SKUs de al menos dos tiendas por código (`gtin` global o `gtin_interno` entre Metro y Wong) con `precio_min`, `precio_max`, `brecha_pct` y `tiene_conflicto_ficha` (avisa si dos SKUs que comparten código difieren en contenido, pack, combo o marca madre).

```sql
-- Top 10 brechas de precio en productos que cruzan por código sin conflicto de ficha
SELECT dt, gtin, n_tiendas, tiendas, precio_min, precio_max, brecha_pct
FROM mismo_producto
WHERE dt = (SELECT max(dt) FROM precios)
  AND NOT tiene_conflicto_ficha
ORDER BY brecha_pct DESC
LIMIT 10;

-- Precio por kilo/litro más bajo del día en una categoría (excluyendo combos y marketplace)
SELECT retailer, sku_id, marca_norm, selling_price, medida_base, precio_por_unidad_base
FROM precio_unitario
WHERE dt = (SELECT max(dt) FROM precios)
  AND NOT es_marketplace
  AND medida_base = 'L'
  AND precio_por_unidad_base IS NOT NULL
ORDER BY precio_por_unidad_base ASC
LIMIT 10;
```

### 4.5. Grupos de Comparación sin Marca (`equivalentes`, E1.8.5)
Cuando se ejecuta `make equivalentes` (tras `make identidad`), PostgreSQL llena `dim_comparison_group` y `bridge_trade_item_comparison_group` con reglas declarativas de `config/matching/comparacion.json` (sin similitud textual, excluyendo combos, pesables y falsos positivos) y exporta los Parquet a `data/tablas/identidad/`. Al ejecutar `make historial`, DuckDB expone la vista Gold `equivalentes` para comparar alternativas equivalentes por **S/ por kg o L** entre marcas y tiendas propias (excluye marketplace):

```sql
-- Opción más barata por kg/L en cada grupo de canasta básica hoy
SELECT
    group_code,
    group_description,
    retailer,
    marca_norm,
    descripcion_canonica,
    selling_price,
    precio_por_unidad_base,
    comparison_unit,
    n_tiendas_grupo,
    n_marcas_grupo
FROM equivalentes
WHERE dt = (SELECT max(dt) FROM precios)
  AND rank_barato_en_grupo = 1
ORDER BY category_id, group_code, retailer;

-- Comparar todas las marcas y tiendas de arroz extra (750 g–1 kg) hoy
SELECT
    rank_barato_en_grupo,
    retailer,
    marca_norm,
    descripcion_canonica,
    selling_price,
    precio_por_unidad_base,
    brecha_vs_barato_pct
FROM equivalentes
WHERE dt = (SELECT max(dt) FROM precios)
  AND group_code = 'arroz:extra:750_1050g'
ORDER BY precio_por_unidad_base ASC
LIMIT 15;
```

