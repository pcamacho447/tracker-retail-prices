# Plan 3: Canasta Ponderada INEI, Parser de Multicombos y Tracking Black Friday Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Expandir las reglas de grupos de comparación sin marca de 29 a ~45 tipos de producto, incorporar ponderadores oficiales del IPC de Lima Metropolitana (INEI) para calcular el costo mensual de una canasta líder vs. canasta de marca propia en soles, construir un parser determinístico para promociones multi-unidad (`2x1`, `3x2`, `2do al X%`, `NxS/Y`) y configurar la ventana de seguimiento del Black Friday y Cyber (15 nov al 02 dic).

**Architecture:** Se extiende `config/matching/comparacion.json` con ~16 nuevos tipos de alta rotación (cervezas, té/infusiones, papel toalla, lejía, lavavajillas líquido/pasta, etc.) con sus correspondientes tests de falsos positivos en alimentos preparados o cosméticos. Se añade `config/analisis/canasta_inei.json` con ponderaciones oficiales del INEI normalizadas a base 100 de alimentos de supermercado. Se crea `scripts/matching/promociones.py` que procesa la columna JSON `promociones` de `precios` para calcular el precio unitario efectivo multi-unidad sin heurísticas opacas. Se añade una vista analítica en DuckDB para segmentar el panel balanceado entre Pre-BF (15–26 nov), Black Friday (27–29 nov) y Cyber (30 nov–02 dic).

**Tech Stack:** Python 3.12 (stdlib, DuckDB 2.0.0, Polars), JSON declarativo.

**Spec:** Hallazgos en `docs/analisis/reporte-precios-retail-pe.md` (§ 2, § 3 y § 4), metodología de precios relativos INEI (Índice de Precios al Consumidor de Lima Metropolitana).

## Global Constraints

- El parser de promociones debe ser 100 % determinístico: regex puras sobre la cadena observada de promoción; sin adivinar condiciones de tarjeta si el texto no lo indica expresamente.
- Las nuevas reglas en `comparacion.json` no deben alterar el hash de reglas del matching primario (`compute_rules_hash`), garantizando aislamiento entre identidad y comparación.
- Toda ponderación INEI debe ser auditable y referenciar la estructura oficial de la canasta familiar (Metodología IPC Base 2021).

## Review Focus

1. Reglas de `comparacion.json` para nuevos tipos (ej. `cerveza` o `leche_especial`) que clasifiquen erróneamente cócteles alcohólicos, vinagres de alcohol o fórmulas infantiles médicas.
2. Texto de promoción malformado en VTEX (ej. `"2 x S/ NaN"` o `"Lleva 2do con desc"`) que provoque excepciones de punto flotante en el parser.
3. Productos con empaque multi-pack nativo (ej. Six Pack 6x355ml) combinado con una promoción "Lleva 2x1" calculando erróneamente el contenido unitario base.
4. Ponderadores INEI cuya suma por categoría difiera de 1.0 (o 100 %) al filtrar productos que no se comercializan en supermercados.
5. Ruptura del panel temporal balanceado en días con caídas de recolección en cadenas específicas.

---

### Task 1: Expansión declarativa de `comparacion.json` (29 → ~45 tipos)

**Files:**
- Modify: `config/matching/comparacion.json`
- Test: `tests/test_matching_comparacion_expansion.py`

**Interfaces:**
- Consumes: Fichas Silver con `brand`, `commercial_description`, `medida_base`, `contenido_unidad_base`.
- Produces: Asignación de Trade Items a los nuevos ~16 tipos (`cerveza`, `te_infusiones`, `papel_toalla`, `suavizante`, `lejia`, `limpiador_multiuso`, `lavavajillas_liquido`, `lavavajillas_pasta`, `pasta_dental`, `desodorante`, `jabon_tocador`, `toallitas_humedas`, `leche_sin_lactosa`, `cafe_soluble`, `cafe_grano_molido`, `galletas_basicas`).

- [ ] **Step 1: Write the failing test for new comparison types**

```python
# tests/test_matching_comparacion_expansion.py
import json
from pathlib import Path
from scripts.matching.equivalentes import load_comparison_rules, classify_trade_item

def test_cerveza_comparison_group():
    raw = json.loads(Path("config/matching/comparacion.json").read_text(encoding="utf-8"))
    type_ids = {t["type_id"] for t in raw["tipos"]}
    assert "cerveza" in type_ids
    rules = load_comparison_rules()
    group = classify_trade_item(
        {
            "commercial_description": "Cerveza Rubia Pilsen Callao Lata 355 ml",
            "brand": "pilsen",
            "contenido_total": 355.0,
            "contenido_unidad_base": "ml",
            "pack_units": 1,
            "combo": False,
            "al_peso": False,
        },
        rules,
    )
    assert group is not None
    assert group["group_code"].startswith("cerveza:")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_matching_comparacion_expansion.py -v`
Expected: FAIL (`AssertionError: 'cerveza' in type_ids`)

- [ ] **Step 3: Define 16 new comparison types in `config/matching/comparacion.json`**

Agregar las entradas a la lista `"tipos"` con claves `type_id`, `category_id`, `comparison_unit`, `allowed_units`, `include_any`, `exclude_any`, `traits`, `default_trait` y `size_buckets` (ej. latas 310–355 ml vs botellas 620–650 ml; rollos de papel toalla por unidad; lejías por litro).

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_matching_comparacion_expansion.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add config/matching/comparacion.json tests/test_matching_comparacion_expansion.py
git commit -m "feat(matching): expand comparison groups to ~45 basket types in comparacion.json"
```

---

### Task 2: Ponderadores IPC Lima Metropolitana (INEI) y Canasta Líder vs. Propia

**Files:**
- Create: `config/analisis/canasta_inei.json`
- Create: `scripts/analisis/canasta_ponderada.py`
- Test: `tests/test_analisis_canasta_inei.py`

**Interfaces:**
- Consumes: Vista `equivalentes` en `data/historial.duckdb` y metadato `marcas_propias`.
- Produces: Módulo que calcula el costo total mensual de la canasta de consumo representativa para una familia típica limeña en cada supermercado, comparando `Canasta Marcas Líderes` vs `Canasta Marcas Propias`.

- [ ] **Step 1: Write test for INEI basket weights and calculation**

```python
# tests/test_analisis_canasta_inei.py
import json
from pathlib import Path
from scripts.analisis.canasta_ponderada import calcular_costo_canasta_ponderada

def test_canasta_inei_weights_sum_to_one():
    config = json.loads(Path("config/analisis/canasta_inei.json").read_text())
    total_weight = sum(item["peso_relativo"] for item in config["items"])
    assert round(total_weight, 4) == 1.0000

def test_calculo_costo_canasta_mock():
    # Prueba de cálculo con datos de precios simulados
    precios_tienda = {"arroz": 3.50, "aceite_cocina": 7.00, "leche_evaporada": 4.00}
    costo = calcular_costo_canasta_ponderada(precios_tienda)
    assert costo > 0.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_analisis_canasta_inei.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `config/analisis/canasta_inei.json` and `scripts/analisis/canasta_ponderada.py`**

Estructurar los pesos basados en la estructura del IPC de Alimentos y Bebidas de Lima Metropolitana del INEI para los 25 alimentos básicos más consumidos (arroz, aceite vegetal, leche evaporada, pollo/atún, huevos, azúcar, fideos, avena, etc.). Implementar agregación de precios medianos por cadena diferenciando marcas propias vs marcas del fabricante.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_analisis_canasta_inei.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add config/analisis/canasta_inei.json scripts/analisis/canasta_ponderada.py tests/test_analisis_canasta_inei.py
git commit -m "feat(analisis): implement official INEI basket weights for brand vs private-label comparison"
```

---

### Task 3: Parser determinístico de promociones multi-unidad (`promociones[]`)

**Files:**
- Create: `scripts/matching/promociones.py`
- Test: `tests/test_matching_promociones_parser.py`

**Interfaces:**
- Consumes: Texto de promociones observado en scraping (ej. `"2x1 en toda la marca"`, `"Lleva 3 por S/ 10"`, `"2do con 70% de descuento"`), `selling_price: float`.
- Produces: `EffectivePromo(unidades_requeridas: int, precio_total_combo: float, precio_unitario_efectivo: float, tipo_promo: str)`.

- [ ] **Step 1: Write test for promo regex patterns**

```python
# tests/test_matching_promociones_parser.py
from scripts.matching.promociones import parse_promocion_texto

def test_parse_2x1():
    res = parse_promocion_texto("2x1 en leches seleccionadas", selling_price=5.00)
    assert res is not None
    assert res.unidades == 2
    assert res.precio_total == 5.00
    assert res.precio_unitario_efectivo == 2.50

def test_parse_segundo_al_porcentaje():
    # 2do con 70% dscto: precio = 10 + 3 = 13 para 2 unidades -> 6.50 c/u
    res = parse_promocion_texto("2do al 70% de descuento", selling_price=10.00)
    assert res is not None
    assert res.unidades == 2
    assert res.precio_total == 13.00
    assert res.precio_unitario_efectivo == 6.50

def test_parse_nx_precio_fijo():
    res = parse_promocion_texto("Lleva 3 por S/ 12.00", selling_price=5.00)
    assert res is not None
    assert res.unidades == 3
    assert res.precio_total == 12.00
    assert res.precio_unitario_efectivo == 4.00
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_matching_promociones_parser.py -v`
Expected: FAIL

- [ ] **Step 3: Implement deterministic promo parser in `scripts/matching/promociones.py`**

Construir parser con patrones regex precompilados y seguros (cubriendo tanto texto libre como etiquetas VTEX reales de Metro/Wong tipo `Tag-p2con40|...`, `Tag-p2x23.90|...`, `Tag-p3x2|...` y `2X9.9`):
1. `(?:tag-p)?(\d+)\s*[xX]\s*(\d+)\b` cuando el segundo grupo es entero pequeño `< primer_grupo` (ej. `2x1`, `3x2`, `Tag-p3x2`).
2. `(?:(?:2do|segundo)\s*(?:al|con)\s*(\d+)%|tag-p2con(\d+))` (ej. `2do al 50%`, `Tag-p2con40`).
3. `(?:(?:lleva\s*)?(\d+)\s*(?:por|x)\s*s\/?\.?\s*(\d+(?:\.\d+)?)|(?:tag-p)?(\d+)\s*[xX]\s*(\d+\.\d+))` (ej. `3 por S/ 10`, `Tag-p2x23.90`, `2X9.9`).
Manejo estricto de errores devolviendo `None` ante textos no estructurados, `selling_price <= 0` o precios promocionales mayores al `selling_price`.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_matching_promociones_parser.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/matching/promociones.py tests/test_matching_promociones_parser.py
git commit -m "feat(matching): add deterministic multiunit promotions parser"
```

---

### Task 4: Segmentación temporal para tracking de Black Friday y Cyber (15 nov – 02 dic)

**Files:**
- Create: `scripts/analisis/segmentacion_campana.py`
- Modify: `scripts/historial.py:330-370`
- Test: `tests/test_analisis_campana_bf.py`

**Interfaces:**
- Consumes: Vistas de precios con fechas `dt` desde `2026-11-15` en adelante.
- Produces: Clasificación analítica de periodos: `PRE_BF` (15–26 nov), `BLACK_FRIDAY` (27–29 nov), `CYBER` (30 nov–02 dic), y cálculo de variaciones relativas de precios contra la línea base pre-evento.

- [ ] **Step 1: Write test for campaign phase classification**

```python
# tests/test_analisis_campana_bf.py
from datetime import date
from scripts.analisis.segmentacion_campana import classify_campaign_phase

def test_campaign_phase_classification():
    assert classify_campaign_phase(date(2026, 11, 20)) == "PRE_BF"
    assert classify_campaign_phase(date(2026, 11, 28)) == "BLACK_FRIDAY"
    assert classify_campaign_phase(date(2026, 12, 1)) == "CYBER"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_analisis_campana_bf.py -v`
Expected: FAIL

- [ ] **Step 3: Implement campaign segmentation helper and DuckDB analytical view**

Definir `classify_campaign_phase` y exponer una vista o función auxiliar en `scripts/historial.py` que permita segmentar métricas (descuentos, cambios de precio Jevons y volatilidad) por fase comercial.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/test_analisis_campana_bf.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/analisis/segmentacion_campana.py scripts/historial.py tests/test_analisis_campana_bf.py
git commit -m "feat(analisis): add Black Friday and Cyber temporal segmentation view"
```
