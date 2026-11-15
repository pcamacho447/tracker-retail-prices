# Guía de Operación Diaria (Fase E1.7)

Esta guía documenta la operación, supervisión y mantenimiento del orquestador de recolección diaria de Retail Pricing Intelligence Perú (`retail-intel-pe`).

---

## 1. Arquitectura de la Corrida Diaria

La recolección se ejecuta una vez al día a las **06:00 America/Lima (UTC-5)** coordinada por `scripts/daily_run.py`:

1. **Adquisición de Candado:** Exclusión mutua no bloqueante en `data/.daily_run.lock`.
2. **Chequeos Previos:** Verifica espacio libre en disco (mínimo 5 GiB) y existencia del binario compilado en modo release (`rust-ingestor/target/release/ingestor`).
3. **Descubrimiento y Recolección:**
   - **Plaza Vea, Metro, Wong (VTEX):**
     1. Paso `discover`: Extrae el árbol de categorías VTEX (`/api/catalog_system/pub/category/tree/3`) aplicando el alcance de supermercado (`--scope-file config/catalog/scope.json`) y genera el plan `data/catalog/dt=<YYYY-MM-DD>/<retailer>.json`. Si falla, recurre automáticamente al plan del día anterior.
     2. Paso `collect`: Recolecta las consultas hoja con `--page-size 50 --max-pages 50 --resume`.
   - **Tottus (Falabella):**
     - Paso `collect`: Ejecuta el plan versionado de supermercado `config/catalog/tottus.json` con `--page-size 48 --max-pages 200 --resume`.
4. **Reintentos Automáticos:** Un paso `collect` que falle se reintenta exactamente una vez tras 10 minutos (`RETRY_DELAY_SECS = 600`).
5. **Auditoría y Gate In-Process:** Ejecuta `inspect_bronze.py` sobre la partición del día evaluando el contrato Bronze v2 (se descarta `G5_RUN_STATUS` porque el estado de la corrida lo gestionan `D1` y `D2`).
6. **Reporte y Métricas:** Genera `data/reports/daily-<YYYY-MM-DD>.json` y `data/reports/daily-<YYYY-MM-DD>.md`.
7. **Sincronización a Google Drive y Retención:** Si está configurado `RETAIL_INTEL_ARCHIVE_REMOTE`, copia y verifica los días pendientes (`rclone copy` + `rclone check`), respalda `data/reports/` y purga localmente particiones verificadas de más de 30 días.
8. **Limpieza de Caché:** Purga los índices de deduplicación diarios `data/bronze/blobs/seen_hashes/dt=*.json` con más de 7 días de antigüedad.

---

## 2. Gestión del Temporizador Systemd (`systemd --user`)

Las unidades de systemd se encuentran en `ops/systemd/`:
- `retail-intel-daily.service`: Unidad `Type=oneshot` que invoca `scripts/daily_run.py`.
- `retail-intel-daily.timer`: Temporizador con `OnCalendar=*-*-* 06:00:00 America/Lima` y `Persistent=true`.

### Instalación
```bash
make install-timer
```
*(Copia las unidades a `~/.config/systemd/user/` y recarga systemd daemon).*

### Activación y Desactivación
```bash
# Activar y programar para las 06:00 Lima:
systemctl --user enable --now retail-intel-daily.timer

# Verificar programación y próxima ejecución:
systemctl --user list-timers retail-intel-daily.timer

# Desactivar:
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

## 4. Códigos de Diagnóstico y Reglas de Calidad (`D0`–`D8`)

El reporte diario evalúa 9 reglas operativas y de negocio:

| Código | Significado | Criterio de Activación | Acción Recomendada |
| :--- | :--- | :--- | :--- |
| `D0_MISSING_DAYS` | Días sin reporte | Existen fechas entre el último reporte y hoy sin archivo `daily-<fecha>.json`. | Verificar si el equipo estuvo apagado o el servicio inactivo. |
| `D1_RETAILER_FAILED:<r>` | Fallo de retailer | El paso `collect` de `<r>` terminó con código de error tras el reintento. | Revisar `data/logs/dt=<fecha>/<r>-collect.log` para WAF/403/429 o cambios en API. |
| `D2_INCOMPLETE:<r>` | Consulta incompleta | Alguna consulta terminó con `max_pages`, `query_cap` o `error`. | Si es `query_cap` (2,500 productos en VTEX), dividir la categoría en subcategorías. Si es `max_pages`, evaluar aumentar límite. |
| `D3_LOW_COVERAGE:<r>` | Cobertura baja | `collected / expected < 0.98` o chequeo de departamento `< 0.98`. | Verificar si el retailer ocultó categorías o si la API limitó resultados. |
| `D4_DROP:<r>` | Caída abrupta | La cantidad de productos distintos cayó más de 15% frente al día previo. | Confirmar si hubo un evento masivo de despublicación o bloqueo parcial. |
| `D5_PRICE_NULLS:<r>` | Precios nulos excesivos | Tasa de filas sin `selling_price` superior al 5%. | Auditar payload crudo en `scripts/inspect_bronze.py` por cambios en esquema de precios. |
| `D6_GATE` | Fallo de Contrato Bronze v2 | Se violaron reglas del contrato Bronze (G1-G4, G6). | Revisar salida de `make gate` y `data/reports/daily-<fecha>.md`. |
| `D7_PLAN_FALLBACK:<r>` | Plan de respaldo usado | El paso `discover` falló y se recurrió al plan del día anterior. | Inspeccionar log de `discover` para identificar fallos en el árbol de categorías VTEX. |
| `D8_ARCHIVE_FAILED` | Fallo de archivo Drive | No se pudo copiar o verificar algún día pendiente en Google Drive. | Revisar conectividad a internet, cuota de Google Drive o credenciales de `rclone`. |

---

## 5. Archivo en Google Drive y Retención Local

Para garantizar durabilidad histórica sin agotar el almacenamiento local del host, el orquestador implementa sincronización verificada hacia Google Drive vía `rclone` y poda local con 30 días de retención.

### 5.1. Configuración por el Propietario (Paso a Paso)

1. **Instalación de `rclone` en el sistema anfitrión:**
   ```bash
   sudo apt install rclone
   ```

2. **Configuración del remoto de Google Drive:**
   ```bash
   rclone config
   ```
   - Crear un nuevo remoto (e.g. `gdrive`).
   - Seleccionar tipo `drive` (Google Drive).
   - Dejar `client_id` y `client_secret` en blanco (o usar credenciales GCP propias del propietario).
   - En scope, seleccionar acceso completo (`drive`).
   - La autorización interactiva se abrirá en el navegador web local.
   - **Privacidad y seguridad:** Las credenciales y tokens OAuth quedan almacenados en `~/.config/rclone/rclone.conf`. El código del repositorio **nunca** lee, imprime ni commitea este archivo.

3. **Verificación de conexión con Drive:**
   ```bash
   rclone lsd gdrive:
   ```

4. **Variables de Entorno (`~/.config/retail-intel-pe/env`):**
   Crear el archivo de entorno en el home del usuario:
   ```bash
   mkdir -p ~/.config/retail-intel-pe
   cat << 'EOF' > ~/.config/retail-intel-pe/env
   RETAIL_INTEL_ARCHIVE_REMOTE=gdrive:retail-intel-pe
   # Opcional: User-Agent descriptivo acordado por el propietario
   # INGESTOR_USER_AGENT=retail-intel-pe/1.3.0 (+https://github.com/balonzifer/tracker_retail_prices)
   EOF
   chmod 600 ~/.config/retail-intel-pe/env
   ```
   Tanto el servicio systemd (`EnvironmentFile=-%h/.config/retail-intel-pe/env`) como los targets del Makefile (`daily`, `daily-dry-run`) leen automáticamente este archivo si existe.

### 5.2. Ciclo de Vida del Archivo y Retención Local (30 días)

- **Copia y Verificación Estricta:**
  Para cada día completado, se archivan tres directorios: `data/bronze/dt=<d>`, `data/catalog/dt=<d>` y `data/logs/dt=<d>`.
  El orquestador ejecuta:
  ```bash
  rclone copy <local> <remoto>/<destino> --checksum
  rclone check <local> <remoto>/<destino> --one-way
  ```
  Solo si todos los destinos del día retornan código 0, se genera la marca de verificación local en `data/archive_state/dt=<d>.json`.
  Los comandos destructivos (`sync`, `delete`, `purge`, `move`, `deletefile`) están **terminantemente prohibidos** en el código.

- **Reintentos Transparentes:**
  Si un día falla en archivarse (e.g. por pérdida temporal de conexión), queda registrado en `pending_archive_days()` y la corrida del día siguiente lo reintentará automáticamente.

- **Poda Local Segura:**
  Al finalizar la corrida, se evalúan particiones locales de más de 30 días de antigüedad (`d < today - 30`).
  Se purgan **únicamente** si cuentan con marca `archive_state` **y** una reverificación en caliente `rclone check ... --one-way` retorna 0.
  **Nunca se borran:** `data/reports/`, `data/bronze/checkpoints/`, `data/bronze/blobs/`, `data/archive/` ni las marcas en `data/archive_state/`. Los reportes consolidados permanecen siempre disponibles en local.

- **Recuperación de un Día Archivado:**
  Para restaurar una fecha antigua desde Google Drive al almacenamiento local:
  ```bash
  rclone copy gdrive:retail-intel-pe/bronze/dt=YYYY-MM-DD data/bronze/dt=YYYY-MM-DD
  ```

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
