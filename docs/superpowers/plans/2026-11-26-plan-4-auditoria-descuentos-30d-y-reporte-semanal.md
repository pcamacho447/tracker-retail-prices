# Plan 4: Auditoría de Descuentos 30d, Detección de Shrinkflation y Reporte Semanal a Costo $0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implementar reglas analíticas en SQL/DuckDB sobre ventana móvil de 30 días para auditar ofertas engañosas (descuentos ficticios por inflación de precio lista y precios "en oferta" superiores a la mediana histórica) y reducciones encubiertas de gramaje (*shrinkflation*), y automatizar la generación dominical de un informe HTML estático interactivo publicado a costo $0/mes.

**Architecture:** Se construyen vistas analíticas sobre `data/historial.duckdb` que calculan para cada SKU y Trade Item: 1) la mediana y percentil 10 de `selling_price` en ventana de 30 días, flaggeando como oferta dudosa cualquier descuento donde `list_price` subió >10 % en los 7 días previos o `selling_price` ≥ mediana histórica; 2) cambios en `contenido_total` para un mismo `trade_item` o par marca/tipo que alerten de *shrinkflation*. Se implementa `scripts/reporte_semanal.py` que compila las métricas de la semana en un único archivo HTML estático liviano (<3 MB), autónomo y sin dependencias externas, programable vía temporizador systemd los domingos por la noche.

**Tech Stack:** Python 3.12 (stdlib, DuckDB 2.0.0, Jinja2 / HTML5/CSS nativo, Plotly standalone), systemd user timer.

**Spec:** Hallazgos en `docs/analisis/reporte-precios-retail-pe.md` (§ 2.3 sobre dispersión y ofertas reales vs. ficticias), normativa de protección al consumidor sobre publicidad engañosa (Indecopi).

## Global Constraints

- No generar dependencias de servidores web activos ni servicios en la nube de pago. El reporte debe ser un archivo `.html` 100 % estático y autónomo visible localmente o desplegable en GitHub Pages / almacenamiento estático.
- Las consultas DuckDB de ventana móvil de 30 días deben operar en streaming o por particiones para no exceder 1.5 GB de memoria RAM.
- No alterar esquemas de tablas Silver ni Bronce; toda la auditoría corre como vistas analíticas en `data/historial.duckdb`.

## Review Focus

1. SKUs con menos de 14 observaciones en los 30 días marcados erróneamente como "oferta ficticia" por falta de soporte estadístico.
2. Variaciones legítimas de empaque (ej. presentación familiar vs individual) confundidas con *shrinkflation* debido a extracción laxa de contenido.
3. Ventanas móviles que cruzan cambios de mes o días sin captura generando divisiones por cero en el cálculo de inflación de precio lista.
4. Archivo HTML generado con scripts externos (CDNs) bloqueados en entornos sin acceso a internet o por extensiones de privacidad.
5. Temporizador systemd dominical que se solapa con la recolección diaria nocturna de las 06:00 PET.

---

### Task 1: Detección SQL en DuckDB de ofertas dudosas y precios inflados (30 días)

**Files:**
- Create: `scripts/analisis/auditoria_descuentos.py`
- Modify: `scripts/historial.py:380-420`
- Test: `tests/test_analisis_auditoria_descuentos.py`

**Interfaces:**
- Consumes: Tabla `precios` y tabla `bridge_sku_trade_item` en `data/historial.duckdb`.
- Produces: Vista `auditoria_ofertas_30d` con columnas `es_descuento_ficticio: bool`, `list_price_inflado_pct: float`, `selling_vs_mediana_30d_pct: float`.

- [ ] **Step 1: Write the failing test for fake discount detection**

```python
# tests/test_analisis_auditoria_descuentos.py
import duckdb
from scripts.analisis.auditoria_descuentos import build_fake_discount_query

def test_detects_inflated_list_price_fake_discount():
    con = duckdb.connect(":memory:")
    # Simular producto con precio regular 10.0 durante 20 días, que sube list_price a 15.0 y oferta a 11.0
    con.execute("""
    CREATE TABLE precios (dt DATE, retailer VARCHAR, sku_id VARCHAR, list_price DOUBLE, selling_price DOUBLE);
    INSERT INTO precios VALUES 
        ('2026-11-01', 'metro', 'sku1', 10.0, 10.0),
        ('2026-11-15', 'metro', 'sku1', 10.0, 10.0),
        ('2026-11-20', 'metro', 'sku1', 15.0, 11.0);
    """)
    query = build_fake_discount_query()
    con.execute(f"CREATE VIEW test_auditoria AS {query}")
    res = con.execute("SELECT es_descuento_ficticio FROM test_auditoria WHERE dt = '2026-11-20'").fetchone()
    assert res is not None
    assert res[0] is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_analisis_auditoria_descuentos.py -v`
Expected: FAIL

- [ ] **Step 3: Implement window functions in `scripts/analisis/auditoria_descuentos.py`**

Construir la consulta con funciones de ventana por rango calendario en DuckDB (filtrando `NOT COALESCE(es_marketplace, false)` y exigiendo soporte mínimo de observaciones `n_obs_30d >= 10` salvo cuando se detecte un salto brusco de `list_price` en los 7 días calendario previos):
```sql
SELECT
    dt, retailer, sku_id, list_price, selling_price,
    count(*) OVER w_30d AS n_obs_30d,
    median(selling_price) OVER w_30d AS mediana_30d,
    min(list_price) OVER w_prev_7d AS min_list_prev_7d,
    CASE 
        WHEN list_price > selling_price + 0.005
             AND count(*) OVER w_30d >= 10
             AND selling_price >= median(selling_price) OVER w_30d THEN true
        WHEN list_price > selling_price + 0.005
             AND (list_price - min(list_price) OVER w_prev_7d) / NULLIF(min(list_price) OVER w_prev_7d, 0) > 0.15 THEN true
        ELSE false
    END AS es_descuento_ficticio
FROM precios
WHERE NOT COALESCE(es_marketplace, false) AND selling_price > 0
WINDOW 
    w_30d AS (PARTITION BY retailer, sku_id ORDER BY dt RANGE BETWEEN INTERVAL 30 DAYS PRECEDING AND 1 DAY PRECEDING),
    w_prev_7d AS (PARTITION BY retailer, sku_id ORDER BY dt RANGE BETWEEN INTERVAL 7 DAYS PRECEDING AND 1 DAY PRECEDING)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_analisis_auditoria_descuentos.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/analisis/auditoria_descuentos.py tests/test_analisis_auditoria_descuentos.py
git commit -m "feat(analisis): add 30-day fake discount and inflated list price detection in DuckDB"
```

---

### Task 2: Detección de *shrinkflation* (reducción de contenido a precio constante o mayor)

**Files:**
- Create: `scripts/analisis/shrinkflation.py`
- Test: `tests/test_analisis_shrinkflation.py`

**Interfaces:**
- Consumes: Fichas históricas en `data/tablas/fichas/` y precios en `data/historial.duckdb`.
- Produces: Reporte de SKUs o Trade Items donde `contenido_total` disminuyó (ej. 1000g -> 900g, 400g -> 360g) mientras el precio unitario base aumentó >5 %.

- [ ] **Step 1: Write test for shrinkflation alert**

```python
# tests/test_analisis_shrinkflation.py
from scripts.analisis.shrinkflation import detect_shrinkflation_events

def test_detect_shrinkflation_grammage_reduction():
    # Simular serie de producto cuyo peso baja de 1000 a 900 g manteniendo el precio
    events = [
        {"dt": "2026-11-01", "sku_id": "sku_arroz", "contenido_total": 1000.0, "precio": 4.50},
        {"dt": "2026-11-20", "sku_id": "sku_arroz", "contenido_total": 900.0, "precio": 4.50},
    ]
    alerts = detect_shrinkflation_events(events)
    assert len(alerts) == 1
    assert alerts[0]["delta_contenido_pct"] == -10.0
    assert alerts[0]["alza_precio_unitario_pct"] > 10.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_analisis_shrinkflation.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `detect_shrinkflation_events` in `scripts/analisis/shrinkflation.py`**

Identificar variaciones en el tiempo del atributo `contenido_total` dentro del mismo SKU o código de barra GTIN, alertando cuando la reducción de tamaño sea entre 3 % y 25 % y el precio por unidad base suba.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_analisis_shrinkflation.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/analisis/shrinkflation.py tests/test_analisis_shrinkflation.py
git commit -m "feat(analisis): add shrinkflation detection for grammage reduction at constant price"
```

---

### Task 3: Generador dominical de reporte HTML estático e interactivo ($0/mes)

**Files:**
- Create: `scripts/reporte_semanal.py`
- Create: `config/analisis/template_reporte.html`
- Modify: `Makefile:115-125`
- Test: `tests/test_analisis_reporte_semanal.py`

**Interfaces:**
- Consumes: Vistas de `mismo_producto`, `equivalentes`, `auditoria_ofertas_30d` y gráficos interactivos Plotly generados en HTML standalone.
- Produces: Archivo `data/reports/reporte_semanal_YYYY-MM-DD.html` completamente autocontenido con CSS moderno (dark/light mode), tablas ordenables y gráficos interactivos sin dependencias externas.

- [ ] **Step 1: Write test for weekly HTML generator**

```python
# tests/test_analisis_reporte_semanal.py
from pathlib import Path
from scripts.reporte_semanal import generate_weekly_report

def test_generate_weekly_report_creates_standalone_html(tmp_path):
    output_html = tmp_path / "test_report.html"
    generate_weekly_report(output_path=output_html, days=7, mock_data=True)
    assert output_html.exists()
    content = output_html.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in content
    assert "Canasta Básica" in content
    assert "Descuentos Ficticios" in content
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_analisis_reporte_semanal.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `scripts/reporte_semanal.py` and template**

Crear el generador que extrae los datos de DuckDB, renderiza el template HTML con CSS Grid moderno y responsive, e incrusta gráficos SVG vectoriales y componentes interactivos Plotly 100 % offline (`fig.to_html(include_plotlyjs=True, full_html=False)` en la primera figura y `include_plotlyjs=False` en las siguientes, sin depender de CDNs externos).
Añadir a `Makefile`:
```makefile
reporte-semanal:
	$(VENV_ANALISIS)/bin/python scripts/reporte_semanal.py
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_analisis_reporte_semanal.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/reporte_semanal.py config/analisis/template_reporte.html Makefile tests/test_analisis_reporte_semanal.py
git commit -m "feat(analisis): implement standalone weekly HTML report generator with make target"
```

---

### Task 4: Configuración del servicio y temporizador systemd dominical

**Files:**
- Create: `ops/systemd/retail-intel-weekly.service`
- Create: `ops/systemd/retail-intel-weekly.timer`
- Modify: `Makefile:23-27`

**Interfaces:**
- Consumes: Script `scripts/reporte_semanal.py` y runtime de usuario systemd.
- Produces: Ejecución automática programada todos los domingos a las 23:00 PET para generar el reporte semanal consolidado.

- [ ] **Step 1: Create systemd service and timer files**

```ini
# ops/systemd/retail-intel-weekly.service
[Unit]
Description=Retail Intel PE Weekly Analysis Report Generator
After=network.target

[Service]
Type=oneshot
WorkingDirectory=%h/projects/tracker_retail_prices
ExecStart=%h/.local/share/venvs/retail-analisis/bin/python scripts/reporte_semanal.py
StandardOutput=journal
StandardError=journal
```

```ini
# ops/systemd/retail-intel-weekly.timer
[Unit]
Description=Run Retail Intel PE weekly report every Sunday at 23:00 PET

[Timer]
OnCalendar=Sun *-*-* 23:00:00 America/Lima
Persistent=true

[Install]
WantedBy=timers.target
```

- [ ] **Step 2: Update Makefile install target**

Actualizar `make install-timer` para instalar y registrar tanto el timer diario como el semanal:
```makefile
install-timer:
	install -D -m644 ops/systemd/retail-intel-daily.service $(HOME)/.config/systemd/user/retail-intel-daily.service
	install -D -m644 ops/systemd/retail-intel-daily.timer $(HOME)/.config/systemd/user/retail-intel-daily.timer
	install -D -m644 ops/systemd/retail-intel-weekly.service $(HOME)/.config/systemd/user/retail-intel-weekly.service
	install -D -m644 ops/systemd/retail-intel-weekly.timer $(HOME)/.config/systemd/user/retail-intel-weekly.timer
	systemctl --user daemon-reload
```

- [ ] **Step 3: Verify systemd syntax and files**

Run: `systemd-analyze verify ops/systemd/retail-intel-weekly.*`
Expected: 0 errors

- [ ] **Step 4: Commit**

```bash
git add ops/systemd/retail-intel-weekly.service ops/systemd/retail-intel-weekly.timer Makefile
git commit -m "ops(systemd): add weekly Sunday report generator service and timer"
```
