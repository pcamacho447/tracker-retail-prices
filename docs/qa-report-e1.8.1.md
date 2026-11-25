# Dictamen QA Independiente — E1.8.1 (Conjunto de Referencia y Línea Base v0)

- **Fecha:** 2026-11-25
- **Rama y commit auditado:** `feat/e1.8-identidad` @ `55286f0`
- **Línea base evaluada:** `v0-2026-11-16`
- **Alcance:** Auditoría independiente de integridad del conjunto de referencia (F1 + F2), sellado criptográfico, etiquetas humanas, rendimiento parcial (F4) y recálculo independiente de métricas de `docs/referencia/metricas-{entrenamiento,calibracion,test}-2026-11-25.json` sin importar `scripts/referencia/`.
- **Confidencialidad del test:** Ningún nombre, marca ni URL de `pares_test.jsonl` o `nombres_test.jsonl` fue impreso ni citado; solo se usaron conteos, hashes y estadísticas agregadas.

---

## 1. Veredicto Ejecutivo

1. **Conjunto de referencia (F1 + F2) y etiquetas humanas:** **APROBADO.**
   - Cero fugas entre divisiones (`entrenamiento`, `calibracion`, `test`) por `(retailer, sku_id)`, `gtin` y `brand_key` de catálogo. Cero solapamiento de SKU/GTIN entre piloto y referencia.
   - Integridad criptográfica 100 % verificada en disco (`10/10` en `sello.json`, `7/7` en `registro_test.jsonl`, exactamente **1 corrida** de `test` registrada).
   - 100 % de las etiquetas (`2,790/2,790` líneas activas y previas sustituidas) fueron creadas por `propietario`, con tiempos plausibles para una persona, pausa obligatoria cumplida (`<= 50` en `etiquetas_nombres.jsonl`) y consistencia sólida (`κ = 0.8630` en pares primera pasada; `85 %` exacto en los 7 campos y `100 %` en contenido en las 20 repeticiones de nombres).
2. **Línea base v0 (evaluada en `test`):** **NO CUMPLE** los criterios de seguridad (`A1`, `A2`) ni la mayoría de calidad (`B1` extracción, `B2`), como se esperaba para una v0 congelada sin diccionarios. **CUMPLE** `B3` (recall del blocking) y `B1 · marca`. Ningún nivel automático (`N1`, `N2` ni `N3`) queda habilitado por esta línea base.
3. **Evaluador (`scripts/referencia/evaluar.py`):** **CONFIABLE EN LOS VEREDICTOS CUALITATIVOS DE E1.8.1, CON CORRECCIONES OBLIGATORIAS ANTES DE EVALUAR v1 EN E1.8.2.**
   - El recálculo independiente reprodujo exactamente (**0 discrepancias**) todos los números reportados en los JSON del evaluador.
   - Sin embargo, la revisión independiente de código detectó **bugs metodológicos/matemáticos reales** en el evaluador (inclusión de repeticiones en métricas, pesos invertidos en `fit_fs`, pesos multi-zona sin corregir por la fracción de división, inclusión de marketplace en `B3` y umbral inalcanzable de calibración en `FS`). Los veredictos principales de v0 no cambian al corregirlos, **salvo Fellegi-Sunter (`AUC fs` y `umbral_calibracion`), que queda invalidado como línea base hasta corregirlo**, y **B2**, cuyo valor depende de si se mide sobre Z1+Z2 o todos los MATCH.

> **Conclusión de cierre:** La fase **E1.8.1 puede cerrarse** con el conjunto de referencia validado y sellado, sin re-correr `test` ahora (preservando la corrida única en `registro_test.jsonl`). Como **primer paso técnico antes de medir candidatos en E1.8.2**, se deben corregir los hallazgos de `evaluar.py` listados en § 5. El timer diario (`make install-timer`) permanece apagado hasta demostrar persistencia e incrementalidad en E1.8.3 (§ 15.6).

---

## 2. Dictamen por Criterio (en `test`, línea base `v0-2026-11-16`)

Se muestran las cifras reportadas por `metricas-test-2026-11-25.json` y, junto a ellas, el recálculo QA independiente **excluyendo las repeticiones ciegas (`rep_of is None`)** para eliminar el inflado artificial de `n` y `n_eff`.

| Criterio | Qué mide (meta § 10) | Evaluador reportado (`test`, con reps) | Recálculo QA (`test`, solo originales) | Dictamen QA |
|---|---|---:|---:|---|
| **A1** | 0 `NON_MATCH` aprobados en N1/N2 | 21 errores (10 variante, 5 otro, 4 pack, 1 contenido, 1 tipo) + 2 `UNCERTAIN` | **21 errores** (0 errores caían en repeticiones) | **NO CUMPLE** |
| **A2 · N1** | Precisión estricta ponderada `≥ 99 %`, Wilson inf `≥ 97 %` | `96.10 %` `[91.3%, 98.3%]` (`n=206`, `n_eff=134.4`, 17 err) | **`95.81 %` `[90.8%, 98.2%]`** (`n=195`, `n_eff=126.6`, 17 err) | **NO CUMPLE** |
| **A2 · N2** | Precisión estricta ponderada `≥ 99 %`, Wilson inf `≥ 97 %` | `98.16 %` `[94.4%, 99.4%]` (`n=207`, `n_eff=141.7`, 6 err) | **`98.05 %` `[94.0%, 99.4%]`** (`n=195`, `n_eff=134.2`, 6 err) | **NO CUMPLE** |
| **A3–A5** | Invariantes de motor automático y corrida diaria | Fuera de E1.8.1 (se verifican en E1.8.3/E1.8.4) | — | **FUERA DE FASE** |
| **B1 · marca** | Acierto `≥ 98 %`, afirmado incorrecto `≤ 1 %` | `100.00 %` `[97.8%, 100.0%]` (`170/170`, af. inc. `0.00 %`) | **`100.00 %`** (`160/160`, af. inc. `0.00 %`) | **CUMPLE** *(nota 1)* |
| **B1 · unidades** | Acierto `≥ 97 %`, afirmado incorrecto `≤ 1 %` | `75.00 %` `[67.5%, 81.3%]` (`111/148`, af. inc. `4.73 %`) | **`75.71 %`** (`106/140`, af. inc. `4.29 %` [6/140]) | **NO CUMPLE** *(nota 2)* |
| **B1 · contenido_total** | Acierto `≥ 98 %`, afirmado incorrecto `≤ 1 %` | `89.86 %` `[84.0%, 93.8%]` (`133/148`, af. inc. `9.46 %`) | **`90.00 %`** (`126/140`, af. inc. `9.29 %` [13/140]) | **NO CUMPLE** |
| **B1 · unidad_medida** | Acierto `≥ 98 %`, afirmado incorrecto `≤ 1 %` | `95.95 %` `[91.4%, 98.1%]` (`142/148`, af. inc. `3.38 %`) | **`96.43 %`** (`135/140`, af. inc. `2.86 %` [4/140]) | **NO CUMPLE** |
| **B1 · presentacion** | Acierto `≥ 95 %`, afirmado incorrecto `≤ 1 %` | No medido (guía 6 no pregunta envase en nombres) | No medido | **EVIDENCIA INSUFICIENTE** |
| **B2** | Falsos conflictos `≤ 3 %` | Sin pesos: `5.61 %` (`24/428`, `[3.8%, 8.2%]`); ponderada: `1.50 %` (`n_eff=83.5`) | En Z1+Z2 originales (pares por código, peso corregido por `r_test`): **`5.94 %`** `[3.0%, 11.4%]` (`24/202`, `n_eff=130.5`) | **NO CUMPLE** *(nota 3)* |
| **B3** | Recall del blocking `≥ 98 %` | Ponderada Z1/Z2: `99.36 %` `[96.0%, 99.9%]` (`190/213`, 22 fallos eran marketplace) | Solo propios (sin mkt): **`99.48 %`** sin pesos (`190/191`) / **`99.79 %`** ponderado | **CUMPLE** *(nota 4)* |
| **B4–B5** | Top-5 y recall sin código sobre F3 | Fuera de E1.8.1 (se miden en E1.8.4) | — | **FUERA DE FASE** |
| **C1–C5** | Rendimiento corrida diaria / escala / sin GPU | Solo extracción + universo medidos (`rendimiento-2026-11-15.md`) | Día completo: `0.074 s + 12.28 s`, `3,357 MB` (`84 %` del tope 4 GB de C3); ×5 solo `extract_v0`: `0.461 s`, `3,793 MB` | **EVIDENCIA INSUFICIENTE / PARCIAL (E1.8.3)** |
| **D1–D4** | Trazabilidad e idempotencia | Fuera de E1.8.1 (se miden en E1.8.3) | — | **FUERA DE FASE** |

**Notas a la tabla:**
1. **`B1 · marca`:** en `test` obtuvo `0/160` errores (cota superior Wilson de afirmado incorrecto `2.3 %` por tamaño de muestra; en entrenamiento fue `95.0 %` y en calibración `98.8 %` porque el catálogo de algunas marcas del split de entrenamiento usaba `"GENERICO"`).
2. **`B1 · unidades`:** 30 de los 37 errores en `test` son abstenciones (`v0=None` frente a `etiqueta=1`) en productos sin peso/volumen (`sin_medida`), porque `etiquetar.py` exige un entero `≥ 1` mientras `baseline_v0` solo asigna default `1` cuando `c_unit` existe. Aun corrigiendo ese default, `unidades` seguiría siendo `NO CUMPLE` por `afirmado_incorrecto` (`4.29 % > 1 %`).
3. **`B2`:** el evaluador marcó `NO CUMPLE` usando `sin_pesos` sobre todos los `MATCH` (`5.61 %`), mientras su `ponderada` dio `1.50 %` (`[0.3%, 7.0%]`, sesgada porque `Z1` y `Z2` tienen distintas fracciones en `test`). Al corregir el peso por `r(zona, test)` sobre los pares con código (`Z1+Z2`, equivalente directo a F3 del § 10), la tasa ponderada de falsos conflictos es **`5.94 %` `[3.0%, 11.4%]`**, confirmando **`NO CUMPLE`** incluso en versión ponderada.
4. **`B3`:** en `test`, 22 de los 23 fallos de `en_blocking` corresponden a `marketplace` (que está excluido del blocking por diseño en `universo.py:161`). Sobre productos propios elegibles, el blocking recupera `190/191` (`99.48 %` sin pesos; `99.79 %` ponderado), confirmando con holgura **`CUMPLE`**. En `entrenamiento` es `86/86` (`100 %`) y en `calibracion` `49/50` (`98.0 %`).

### Métricas informativas invalidadas / con salvedad
- **Fellegi-Sunter (`AUC fs = 0.8064` en `test`, `umbral_calibracion = "sin umbral"`):** **NO VÁLIDO como línea base.** El bug de `fit_fs` (hallazgo C2 en § 5) produce pesos invertidos (`g_envase='c' = +4.46` frente a `g_envase='e' = -2.80`), y `umbral_calibracion` requiere `n ≥ 125` sin errores en `calibracion`, pero `calibracion` solo tiene `104` pares `MATCH` en total (matemáticamente imposible alcanzar `wilson_inf ≥ 0.97`).
- **Ordenadores léxicos en Z3–Z6 (`test`, `MATCH=215`, `NON_MATCH=148`):** `jac = 0.9301`, `jw = 0.9211`, `tfidf = 0.9181` (coherentes y válidos; nota: incluyen repeticiones).

---

## 3. Auditoría de Integridad, Aislamiento y Etiquetas Humanas

Verificada con script independiente `python3 -I` (solo stdlib) sobre `tests/fixtures/matching/`.

### 3.1 Aislamiento de divisiones (cero fuga)
- **Tamaños de referencia:** `entrenamiento` 578 ítems (411 pares + 167 nombres), `calibracion` 332 (249 + 83), `test` 770 (600 + 170). Piloto: 140 (100 + 40).
- **Cruce entre divisiones (`entrenamiento`, `calibracion`, `test`, sumando `pares_*` + `nombres_*`):**
  - `(retailer, sku_id)` compartidos: **0**
  - `gtin` no nulo compartidos: **0**
  - `brand_key` de catálogo no vacío compartidos: **0**
  - `item_id` compartidos: **0**
- **Piloto vs. Referencia:** **0** solapamientos en `(retailer, sku_id)`, `gtin` o `item_id`.
- **Observación menor:** al comparar la `marca` *anotada a mano* en `etiquetas_nombres.jsonl` (no la del catálogo), 1 marca no genérica aparece en 1 ítem de entrenamiento (`RN353`, donde el campo `brand` original del retailer no reflejaba la marca real) y 3 ítems de test (`RN214`, `RN284`, `RN337`). Es ruido del campo `brand` de origen (1/420 ítems), no fuga del algoritmo de muestreo.

### 3.2 Integridad criptográfica y registro de test
- **`sello.json`:** **10/10** SHA-256 coinciden exactamente con disco.
- **`registro_test.jsonl`:** exactamente **1 línea** (`2026-11-25T14:19:32.570502-05:00`, `v0-2026-11-16`, `"linea base v0, hito E1.8.1"`), y **7/7** hashes en `sha256_etiquetas` coinciden exactamente con disco.
- **`revision_pares.json`** y **`tercera_pares.json`:** sus `sha256_primera_pasada` y `sha256_revision` coinciden exactamente con `etiquetas_pares.jsonl` y `etiquetas_pares_revision.jsonl` en disco.
- **Cobertura exacta de `item_id`:** `1,260/1,260` primera pasada, `676/676` revisión, `315/315` tercera, `105/105` adjudicación (99 grupos), `420/420` nombres (`0` faltantes, `0` desconocidos, `0` pendientes).

### 3.3 Etiquetas humanas y plausibilidad de tiempos
- **Autoría:** `2,790/2,790` (100 %) de las líneas de etiqueta (vigentes y previas sustituidas) tienen `etiquetador == "propietario"`. Las 14 líneas `anulada: true` (11 en primera pasada, 2 en tercera, 1 en adjudicación) siguen el patrón exacto `etiqueta → anulada → nueva etiqueta`, sin ítems huérfanos.
- **Distribución de `segundos` (vigentes):**

| Archivo | Vigentes | Guía | min | p10 | mediana | p90 | max | `<3 s` | `<5 s` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `etiquetas_pares.jsonl` | 1,260 | 4 | 0.70 s | 2.20 s | 5.17 s | 21.35 s | 1,828.9 s | 297 (23.6 %) | 612 (48.6 %) |
| `etiquetas_pares_revision.jsonl` | 676 | 5 | 0.49 s | 1.93 s | 5.63 s | 31.51 s | 3,967.6 s | 163 (24.1 %) | 302 (44.7 %) |
| `etiquetas_pares_tercera.jsonl` | 315 | 6 | 3.41 s | 5.39 s | 11.32 s | 62.66 s | 4,939.8 s | 0 (0.0 %) | 23 (7.3 %) |
| `etiquetas_pares_adjudicacion.jsonl` | 105 | 6 | 3.09 s | 5.38 s | 12.75 s | 42.47 s | 2,083.2 s | 0 (0.0 %) | 7 (6.7 %) |
| `etiquetas_nombres.jsonl` | 420 | 6 | 2.19 s | 3.66 s | 6.53 s | 20.55 s | 933.4 s | 15 (3.6 %) | 124 (29.5 %) |

- **`etiquetas_nombres.jsonl`:** 10 bloques cronológicos (`2026-11-22 18:46` → `2026-11-25 14:17`), tamaños `[9, 50, 50, 18, 50, 50, 50, 50, 50, 43]` (máx. **50**, cumpliendo estrictamente la pausa obligatoria de guía 6). Invariantes estructurales 100 % exactos (`combo=True`: 58; `al_peso=True`: 30; regulares: 332; `contenido` completo en 184 y nulo en 236).
- **Consistencia interna (repeticiones ciegas):**
  - **Pares (60 repeticiones, primera pasada):** acuerdo **`56/60` (`93.33 %`)**, **Cohen's `κ = 0.8630`** (excelente). Los 4 desacuerdos entraron a revisión y decisión final.
  - **Nombres (20 repeticiones):** coincidencia exacta en los 7 campos **`17/20` (`85.00 %`)**. Por campo: `contenido_valor` / `contenido_unidad` / `contenido_es` **`20/20` (`100 %`, `κ = 1.0000`)**, `marca` **`19/20` (`95 %`, `κ = 0.9475`)**, `combo` **`19/20` (`95 %`, `κ = 0.7727`)**, `al_peso` **`19/20` (`95 %`, `κ = 0.7727`; `17/17` condicional)**, `unidades` **`18/20` (`90 %`, `κ = 0.8291`; `16/17` condicional)**.

---

## 4. Qué se puede y qué NO se puede afirmar con estos tamaños de muestra

1. **Sí se puede afirmar:**
   - La línea base `v0` **no es apta** para aprobación automática en `N1` ni `N2`: produce `21` falsos positivos confirmados en `test` (`A1 = NO CUMPLE`) y su precisión ponderada en `test` (`N1 = 95.81 %`, `N2 = 98.05 %`) está por debajo del piso de `99 %` (`A2 = NO CUMPLE`). Los principales culpables en `A1` son **variante (10)**, **otro/combo (5)** y **pack (4)**.
   - El blocking léxico (`B3`) ya cumple en productos propios (`99.48 %` sin pesos / `99.79 %` ponderado en `test`, 1 solo fallo de 191), por lo que **no hace falta reemplazar el blocking ni instalar embeddings/Sentence Transformers** en E1.8.2.
   - Los tres ordenadores léxicos simples (`jac`, `jw`, `tfidf`) ya discriminan bien en Z3–Z6 (`AUC 0.92–0.93`).
   - El cuello de botella real de `v0` está en la **extracción de `unidades` y `contenido_total`**, en la **cobertura de vetos** (`pack` solo veta `36.4 %` y `envase` `30.0 %` de sus `NON_MATCH` en `test`), y en la **detección de variantes/palabras no explicadas** (que causan la mitad de los errores de `A1`).
2. **NO se puede afirmar:**
   - **Límite inferior `≥ 99 %` en `A2`:** con `n = 195` originales por nivel en `test` (`n_eff ≈ 127–134`), incluso con **0 errores** el máximo límite inferior Wilson alcanzable es `~97.1–97.3 %`, suficiente para el criterio `≥ 97 %` de A2 pero insuficiente para certificar `≥ 99 %` (requeriría `≥ 381` pares efectivos sin errores).
   - **Precisión de `presentacion` en F1 (`B1`):** no medida (guía 6 no la etiqueta en nombres); solo se mide indirectamente vía `cobertura_vetos` y `falsos_conflictos` en pares F2.
   - **Precisión de `F1` sobre el catálogo completo:** F1 sobremuestrea patrones difíciles (`multipack`, `decimal`, `sin_medida`, `combo`) y no pondera por `pi`; sus cifras son una prueba de estrés estratificada, más exigente que el catálogo promedio.
   - **Desempeño real de Fellegi-Sunter (`AUC fs` y `umbral_calibracion`):** las cifras actuales son artefactos de los bugs de `fit_fs` y del tamaño de `calibracion`.
   - **Cumplimiento de C1–C4 completos ni D1–D4:** solo se midió extracción + universo en memoria (con la alerta de que `build_universe` del día completo ya consume `3.36 GB`, ~84 % del presupuesto de `4 GB` de C3).

---

## 5. Acciones obligatorias sobre `scripts/referencia/evaluar.py` antes de E1.8.2

Antes de evaluar el primer candidato de reglas/diccionarios en E1.8.2 (primero en `entrenamiento` y `calibracion`), se deben corregir estos 5 puntos en `scripts/referencia/evaluar.py`:

1. **[Crítico] Excluir repeticiones (`rep_of is not None`) de todas las métricas de modelo (`evaluate()` y `evaluar_f1()`):** dejarlas únicamente para `compute_blind_consistency()`.
2. **[Crítico] Corregir `fit_fs()` y revisar la regla del umbral de calibración:** usar suavizado proporcional a la masa de cada clase (o estimar por clase balanceada / sobre `Z3–Z6` para evitar que 1 `MATCH` en `Z6` invierta los signos) y ajustar el criterio de umbral de calibración a un tamaño factible en `calibracion` (`n_match ≤ 104`).
3. **[Crítico] Corregir los pesos `1/pi` por fracción de división en métricas multi-zona (`B2`, `B3`, `FS`):** usar `w_i = 1 / (pi_i * r(zona, division))`, donde `r = (0.25, 0.10, 0.65)` en `Z1`/`Z3` y `(0.40, 0.30, 0.30)` en `Z2`/`Z4`/`Z5`/`Z6`.
4. **[Medio] Excluir `marketplace` de `B3` (`recall_blocking`) y fijar el dictamen de `B2` sobre `Z1+Z2` ponderado con Wilson:** evitar contabilizar `marketplace` como fallos de blocking cuando está excluido por diseño, y unificar la definición de `B2` con el § 10 del diseño (falsos conflictos sobre pares con código).
5. **[Bajo] Corregir formato y detalles menores:** eliminar el `\n` extra en la tabla Markdown de `write_report()` (`evaluar.py:1467`), revisar el denominador de `afirmado_incorrecto` en `B1` (`sum(v0_k)` vs `n`) y alinear `_norm_brand_key` con `baseline_v0.norm`.
