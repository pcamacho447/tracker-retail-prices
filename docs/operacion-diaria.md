# Guía de Operación Diaria (Fase E1.7)

Esta guía documenta la operación, supervisión y mantenimiento del orquestador de recolección diaria de Retail Pricing Intelligence Perú (`retail-intel-pe`).

---

## 1. Arquitectura de la Corrida Diaria

La recolección se ejecuta una vez al día a las **06:00 America/Lima (UTC-5)** coordinada por `scripts/daily_run.py`:

1. **Adquisición de Candado:** Exclusión mutua no bloqueante en `data/.daily_run.lock`.
2. **Chequeos Previos:** Verifica espacio libre en disco (mínimo 5 GiB) y existencia del binario compilado en modo release (`rust-ingestor/target/release/ingestor`).
3. **Descubrimiento y Recolección:**
   - **Plaza Vea, Metro, Wong (VTEX):**
     1. Paso `discover`: Extrae el árbol de categorías VTEX (`/api/catalog_system/pub/category/tree/3`) aplicando el alcance de supermercado (`--scope-file config/catalog/scope.json`) y particiona los departamentos en tramos de precio disjuntos (`P:[lo TO hi]`). Si el plan de hoy ya existe, tiene tramos y fue generado hoy en hora Lima (`plan_is_fresh`), el orquestador salta el descubrimiento para no repetir sondas. Si el descubrimiento falla, recurre automáticamente al plan del día anterior (`D7_PLAN_FALLBACK`).
     2. Paso `collect`: Recolecta las consultas con `--page-size 50 --max-pages 50 --resume`.
   - **Tottus (Falabella):**
     - Paso `collect`: Ejecuta el plan versionado `config/catalog/tottus.json`, recorriendo cada categoría en **dos pasadas** (orden de precio ascendente `sortBy=derived.price.search,asc` y descendente `sortBy=derived.price.search,desc`) para garantizar cobertura exhaustiva ante la inestabilidad de paginación de Next.js, con `--page-size 48 --max-pages 200 --resume`.
   - **Presupuesto de Peticiones:** La corrida completa consume aproximadamente **~2,000–2,400 requests diarias** (~150 de descubrimiento y sondeos de precio + ~1,000 Plaza Vea + ~250 Metro + ~330 Wong + ~260 Tottus), completándose en ~20–30 minutos a 2 req/s.
4. **Reintentos Automáticos:** Un paso `collect` que falle se reintenta tras 10 minutos (`RETRY_DELAY_SECS = 600`). En tiendas VTEX, si el fallo proviene de errores HTTP 500 divisibles, `_split_failed_vtex_slices` subdivide los tramos afectados (usando corte geométrico en rangos abiertos `> S/ 10,000`) y ejecuta hasta **2 pases adicionales de convergencia** cada 2 minutos (`VTEX_SUBSLICE_RETRY_DELAY_SECS = 120`, tope `MAX_VTEX_COLLECT_ATTEMPTS = 4`). Tras cambios en `rust-ingestor/`, compilar el binario de producción con `make release`.
5. **Auditoría y Gate In-Process:** Ejecuta `inspect_bronze.py` sobre la partición del día evaluando el contrato Bronze v2 (se descarta `G5_RUN_STATUS` porque el estado de la corrida lo gestionan `D1` y `D2`).
6. **Reporte y Métricas:** Genera `data/reports/daily-<YYYY-MM-DD>.json` y `data/reports/daily-<YYYY-MM-DD>.md` informando porcentaje de agotados y paquetes pendientes para subir.
7. **Tablas Livianas, Empaquetado y Poda:** Construye `data/tablas/precios/dt=<YYYY-MM-DD>.parquet` y actualiza el catálogo `data/tablas/productos/<periodo>.parquet`. Si un bimestre anterior cerró, empaqueta `data/para_drive/retail-intel-<periodo>/` y notifica al usuario. Poda particiones crudas de Bronze, catálogo y logs con más de 7 días de antigüedad que cuenten con tablas o marca de subida.
8. **Limpieza de Caché:** Purga los índices de deduplicación diarios `data/bronze/blobs/seen_hashes/dt=*.json` con más de 7 días de antigüedad.
9. **Identidad Canónica, Fichas Silver y Equivalentes (E1.8, fail-safe):** Si `PGDATABASE` está definido (cargado desde `~/.config/retail-intel-pe/env`), actualiza incrementalmente `data/tablas/fichas/fichas.parquet`, sincroniza `N1`/`N1b`/`N2` + SCD2 en PostgreSQL 14, actualiza `dim_comparison_group` (`equivalentes`), exporta Parquet a `data/tablas/identidad/` y reconstruye `data/historial.duckdb`. Un fallo en PostgreSQL nunca interrumpe la ingesta de precios ni las tablas livianas: registra `D13_IDENTIDAD_FAILED` en el reporte.

---

## 2. Gestión del Temporizador Systemd (`systemd --user`)

Las unidades de systemd se encuentran en `ops/systemd/` y se instalan con `make install-timer`:
- `retail-intel-daily.service`: Unidad `Type=oneshot` que carga `EnvironmentFile=-%h/.config/retail-intel-pe/env` e invoca `scripts/daily_run.py`.
- `retail-intel-daily.timer`: Temporizador con `OnCalendar=*-*-* 06:00:00 America/Lima` y `Persistent=true`.
- `retail-intel-weekly.service`: Unidad `Type=oneshot` que carga `EnvironmentFile=-%h/.config/retail-intel-pe/env` e invoca `scripts/reporte_semanal.py`.
- `retail-intel-weekly.timer`: Temporizador semanal con `OnCalendar=Sun *-*-* 23:00:00 America/Lima` y `Persistent=true`.

### Pasos de Activación (a cargo del propietario)

Para dejar la recolección automática programada y activa de noche:

```bash
# 1. Instalar unidades del temporizador systemd:
make install-timer

# 2. Activar y programar para las 06:00 Lima:
systemctl --user enable --now retail-intel-daily.timer

# 3. Habilitar permanencia de usuario para que corra sin sesión interactiva:
loginctl enable-linger $USER

# 4. Verificar programación y próxima ejecución:
systemctl --user list-timers retail-intel-daily.timer
```

### Comandos de Control y Desactivación
```bash
# Verificar estado:
systemctl --user status retail-intel-daily.timer

# Desactivar temporizador:
systemctl --user disable --now retail-intel-daily.timer
```

### Ejecución Manual
```bash
# Dry-run para inspeccionar pasos sin llamar a la red:
make daily-dry-run

# Ejecución real manual:
make daily
```

---

## 3. Monitoreo y Logs

### Inspección de Logs en Tiempo Real
```bash
# Logs del servicio systemd:
journalctl --user -u retail-intel-daily -f

# Logs de la ejecución de hoy:
journalctl --user -u retail-intel-daily --since today

# Logs específicos por retailer y paso:
tail -f data/logs/dt=$(date +%Y-%m-%d)/plazavea-collect.log
tail -f data/logs/dt=$(date +%Y-%m-%d)/metro-collect.log
tail -f data/logs/dt=$(date +%Y-%m-%d)/wong-collect.log
tail -f data/logs/dt=$(date +%Y-%m-%d)/tottus-collect.log
```

---

## 4. Códigos de Diagnóstico y Reglas de Calidad (`D0`–`D7`, `D9`–`D12`)

El reporte diario evalúa las siguientes reglas operativas y de negocio:

| Código | Significado | Criterio de Activación | Acción Recomendada |
| :--- | :--- | :--- | :--- |
| `D0_MISSING_DAYS` | Días sin reporte | Existen fechas entre el último reporte y hoy sin archivo `daily-<fecha>.json`. | Verificar si el equipo estuvo apagado o el servicio inactivo. |
| `D1_RETAILER_FAILED:<r>` | Fallo de retailer | El paso `collect` de `<r>` terminó con código de error, tras el reintento o, si fue un bloqueo (`D12`), sin reintento. | Revisar `data/logs/dt=<fecha>/<r>-collect.log` para WAF/403/429 o cambios en API. |
| `D2_INCOMPLETE:<r>` | Consulta incompleta | Alguna consulta terminó con `max_pages`, `query_cap`, `error` o `blocked`. | Si es `query_cap` (2,500 productos en VTEX), verificar división en tramos de precio. Si es `max_pages`, evaluar aumentar límite. |
| `D3_LOW_COVERAGE:<r>` | Cobertura baja | `collected / total con precio < 0.98` a nivel departamento (evaluado contra `department_checks` si están presentes con `total > 0`; en su defecto, `collected / expected < 0.98` a nivel de consultas). | Verificar si el retailer ocultó categorías o si la API limitó resultados. |
| `D4_DROP:<r>` | Caída abrupta | La cantidad de productos distintos cayó más de 15% frente al día previo. | Confirmar si hubo un evento masivo de despublicación o bloqueo parcial. (Nota: en la transición E1.7.4 puede activarse legítimamente al excluir agotados). |
| `D5_PRICE_NULLS:<r>` | Precios nulos excesivos | Tasa de filas sin `selling_price` entre productos disponibles (`availability_status != 'out_of_stock'`) superior al 5%. | Auditar payload crudo en `scripts/inspect_bronze.py` por cambios en esquema de precios. (Los agotados se informan aparte). |
| `D6_GATE` | Fallo de Contrato Bronze v2 | Se violaron reglas del contrato Bronze (G1-G4, G6). | Revisar salida de `make gate` y `data/reports/daily-<fecha>.md`. |
| `D7_PLAN_FALLBACK:<r>` | Plan de respaldo usado | El paso `discover` falló y se recurrió al plan del día anterior. | Inspeccionar log de `discover` para identificar fallos en el árbol de categorías VTEX o sondeos de precio. |
| `D9_TABLES_FAILED` | Fallo de tablas livianas | Falló la construcción de tablas diarias (`precios` o `productos`). | Revisar errores en `scripts/daily_run.py` o archivos Parquet corruptos en Bronze. |
| `D10_PACKAGE_FAILED` | Fallo de empaquetado bimestral | Excepción al consolidar el paquete para Drive (`package_period`). | Verificar espacio en disco o permisos en `data/para_drive/`. |
| `D11_PRUNE_FAILED` | Fallo de poda de crudo | Excepción durante la eliminación de particiones crudas viejas (`prune_raw`). | Verificar permisos de archivo en `data/bronze/` o procesos concurrentes. |
| `D12_BLOCKED:<r>` | Tienda bloqueada (403/429) | El recolector recibió 2 respuestas 403 o 429 consecutivas en `<r>` y abandonó la tienda por el día (código 3). | Nada que hacer el mismo día (al día siguiente se vuelve a intentar). Si el bloqueo se repite 2 días seguidos, avisar al planificador. |
| `D13_IDENTIDAD_FAILED` | Fallo en capa de identidad (E1.8) | Excepción al actualizar fichas Silver, PostgreSQL 14 o `equivalentes` en el paso post-tablas. | Verificar estado de PostgreSQL 14 (`pg_lsclusters`, puerto 5433) y re-ejecutar `make fichas && make identidad && make equivalentes && make historial`. Las tablas de precios no se ven afectadas. |

---

## 5. Tablas Livianas, Ciclo Bimestral y Subida a Drive

A partir de la fase E1.7.3, el sistema ya no utiliza `rclone` ni almacena el JSON crudo a largo plazo. En su lugar, utiliza tablas livianas en Parquet ZSTD y un paquete bimestral que el propietario sube manualmente a su Drive.

> [!NOTE]
> La variable `RETAIL_INTEL_ARCHIVE_REMOTE` ya no es utilizada por el orquestador y puede eliminarse con seguridad de `~/.config/retail-intel-pe/env`. No se requiere instalar ni configurar `rclone`.

### 5.1. Retención Local del Crudo (7 Días)
- Las particiones crudas `data/bronze/dt=D`, `data/catalog/dt=D` y `data/logs/dt=D` se conservan localmente por **7 días**.
- El orquestador purga automáticamente las carpetas con `D < today - 7` **únicamente** si ese día ya cuenta con su tabla `precios` generada o si el bimestre correspondiente ya fue marcado como subido.
- La carpeta `data/archive/` y los reportes en `data/reports/` permanecen intactos y nunca son podados.

### 5.2. Ciclo de Paquetes Bimestrales
1. **Generación Diaria:** Cada día se actualiza `data/tablas/precios/dt=YYYY-MM-DD.parquet` y `data/tablas/productos/<periodo>.parquet`.
2. **Empaquetado Automático:** En la primera corrida tras cerrar un bimestre (e.g. el 1 de enero para `2026-11_2026-12`), el orquestador arma la carpeta:
   `data/para_drive/retail-intel-<periodo>/`
   con:
   - `precios_<periodo>.parquet` (unión consolidada de precios).
   - `productos_<periodo>.parquet` (catálogo bimestral).
   - `reportes/` (reportes diarios del período).
   - `LEEME.txt` (resumen y guía de subida).
   - `SHA256SUMS` (hashes de verificación).
   El reporte diario y `notify-send` avisan que hay un paquete listo.
3. **Subida Manual:** El propietario sube la carpeta `retail-intel-<periodo>` a su Google Drive personal.
4. **Confirmación de Subida:** El propietario ejecuta:
   ```bash
   make subido PERIODO=2026-11_2026-12
   ```
   Esto verifica los checksums, crea la marca `data/tablas/subidos/<periodo>.json` y borra de forma segura la carpeta del paquete y las tablas diarias locales del período.
5. **Consulta Histórica:** Para consultar datos antiguos descargados desde Drive, el propietario los copia a `data/historial/` y corre:
   ```bash
   make historial
   ```
   lo que genera `data/historial.duckdb` exponiendo las vistas `precios` y `productos`. Detalle completo de consultas en [tablas.md](tablas.md).

### 5.3. KPIs Diarios de Ingeniería, Procesos y Calidad del Dato
El orquestador persiste un histórico permanente de métricas en `data/reports/kpis_diarios.parquet` (1 fila por fecha y tienda), el cual **nunca es podado**:
- **Ingeniería de Ingesta (Rust):** Duración, throughput real (`SKUs/s`), latencia media (`avg_latency_ms`), percentil 95 (`p95_latency_ms`), pico de memoria RAM (`peak_ram_mb`), tasa de error HTTP y descartes/duplicados.
- **Procesos y Orquestación:** SLA de corridas limpias en ventana de 7/30 días, reintentos de `collect`, uso de plan de respaldo (`D7`), bloqueos (`D12`) y cronometraje de fases (`discover`, `collect`, `tables`, `prune`, `total`).
- **Calidad del Dato (QA):** Cobertura por departamento (`collected / expected`), completitud de atributos (`% gtin` GS1 válido, `% brand`, `% measurement_unit`), penetración de ofertas con tarjeta (`% card_price`), churn diario de SKUs (% altas y bajas frente a ayer) e inversiones de precio (`selling_price > list_price`).
- **Almacenamiento:** MB crudos en Bronze, MB de tabla `precios.parquet`, ratio de compresión/ahorro y espacio libre en disco post-poda.

#### Comandos de Consulta y Backfill
```bash
# Ver resumen en terminal de los últimos 7 días:
make kpis

# Reconstruir o actualizar el histórico Parquet sobre reportes existentes:
make kpis-backfill

# Consultar métricas en SQL via DuckDB:
make historial
duckdb data/historial.duckdb -c "SELECT dt, retailer, duration_secs, skus_per_sec, p95_latency_ms, peak_ram_mb, coverage_rate, gtin_valid_rate FROM kpis_diarios ORDER BY dt DESC, retailer;"
```

> [!IMPORTANT]
> Tras actualizar el código en `rust-ingestor/` con `p95_latency_ms`, es necesario compilar el binario release para producción ejecutando:
> ```bash
> make release
> ```

### 5.4. Comandos Operativos de Identidad y Equivalentes (E1.8)
Todos cargan automáticamente `PGPORT=5433` y `PGDATABASE=retail_intel` desde `~/.config/retail-intel-pe/env`:
```bash
# Construir / actualizar fichas Silver, identidad determinística (N1/N1b/N2) y equivalentes:
make fichas && make identidad && make equivalentes && make historial

# Encolar candidatos probabilísticos (Fellegi-Sunter v1, Tottus -> otras tiendas):
make identidad-candidatos

# Revisar manualmente la cola (decisiones humanas permanentes, nunca sobrescritas):
make revisar-cola

# Generar respaldo pg_dump rotativo (conserva los últimos 4 dumps en data/backups/) y verificar recuperación en sandbox:
make identidad-backup
make identidad-verify-recovery
```

### 5.5. Notificaciones Remotas Opcionales (`$0/mes`)
`scripts/daily_run.py` envía alertas con nivel `CRITICAL` (`D1_RETAILER_FAILED`, `D6_GATE`, `D12_BLOCKED`, `D13_IDENTIDAD_FAILED`) o `WARN` (resto de violaciones `D0–D13`) de forma *fail-safe* sin interrumpir la corrida. Puedes habilitar canales en `~/.config/retail-intel-pe/env`:
```bash
# Canal ntfy (público o auto-hospedado)
RETAIL_NOTIFY_NTFY_URL="https://ntfy.sh/tu-topico-privado"

# Canal Telegram Bot API (requiere ambos valores)
RETAIL_NOTIFY_TELEGRAM_TOKEN="123456:ABC..."
RETAIL_NOTIFY_TELEGRAM_CHAT_ID="-100123456789"
```
Si ninguno está configurado (o falla la red), mantiene `notify-send` como fallback local.

---

## 6. Limitaciones Conocidas

1. **Cruce de Medianoche (Hora Lima):**
   Si una corrida manual o con reintentos pesados cruza la medianoche de Lima (UTC-5), las peticiones ejecutadas después de las 00:00 se registrarán bajo la partición `dt` del día siguiente. La corrida programada oficial corre a las 06:00 Lima, suficientemente alejada de la medianoche para evitar particiones partidas.

---

## 7. Reglas Operativas y Decisiones del Propietario

1. **Sesión de Usuario y Linger (`loginctl enable-linger`):**
   - Por defecto, `systemd --user` solo ejecuta temporizadores si el usuario mantiene una sesión iniciada (`Linger=no`).
   - Si el propietario desea que el temporizador se ejecute aunque no haya iniciado sesión tras un reinicio del host, puede ejecutar opcionalmente:
     ```bash
     loginctl enable-linger $USER
     ```
   - Esta es una decisión exclusiva del propietario del sistema.

2. **Días Perdidos:**
   - La información de precios y promociones minoristas es efímera. Un día en el que no se ejecutó la recolección **no se recupera retrospectivamente**.

3. **Compilación Release tras Actualizaciones:**
   - Después de cada `git merge` o pull en `main`, es mandatorio ejecutar:
     ```bash
     make release
     ```
     para que `scripts/daily_run.py` ejecute la versión más reciente del binario del ingestor.

---

## 8. Bitácora de Incidentes Operativos

El historial detallado de incidentes de infraestructura, contingencias y eventos operativos se mantiene en [bitacora-operativa.md](bitacora-operativa.md).

- **2026-11-19 al 2026-11-20 (INC-2026-11-21):** Interrupción de 48 horas por apagón eléctrico en el host local. Riesgo aceptado bajo política de costo cero en etapa de experimentación; se activó diagnóstico esperado `D0_MISSING_DAYS`. Reanudado con `make daily` el 2026-11-21.

