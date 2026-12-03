# Auditoría forense de extracción de precios (`2026-12-01`)

## 1. Resumen ejecutivo

**Veredicto directo:** **Sí, los precios absolutos (`list_price`, `selling_price`, `card_price`) están correctamente extraídos** en el corte `2026-12-01`<!-- cifra:target_dt=2026-12-01 -->: sobre <!-- cifra:bronze_vs_precios.total_audited=89465 -->`89,465` SKUs auditados de extremo a extremo (`payload Bronze → parser Bronze → tabla precios`), se registraron <!-- cifra:bronze_vs_precios.payload_vs_bronze_mismatches=0 -->`0` discrepancias entre el payload crudo y Bronze, <!-- cifra:bronze_vs_precios.bronze_vs_precios_mismatches=0 -->`0` discrepancias entre Bronze y `precios`, <!-- cifra:bronze_vs_precios.parse_errors=0 -->`0` errores de parseo y <!-- cifra:bronze_vs_precios.inversions_total=0 -->`0` inversiones de jerarquía (`selling > list` o `card > selling`).

Los valores percibidos como "anómalos" en el rango de **S/ 4,000 a S/ 7,000+** (y superiores) **no provienen de un error del ingestor**, sino de tres fuentes distintas y separables:

1. **Canal `marketplace` en PlazaVea** (<!-- cifra:duckdb_forensics.cifras.cobertura_target_plazavea_marketplace=39974 -->`39,974` SKUs; total marketplace <!-- cifra:duckdb_forensics.cifras.cobertura_target_marketplace=39981 -->`39,981` incluyendo <!-- cifra:duckdb_forensics.cifras.cobertura_target_metro_marketplace=7 -->`7` en Metro): concentra <!-- cifra:duckdb_forensics.cifras.absolutos_marketplace_ge_500=1162 -->`1,162` SKUs con `selling_price ≥ S/ 500`, <!-- cifra:duckdb_forensics.cifras.absolutos_marketplace_ge_1000=403 -->`403` con `≥ S/ 1,000` y <!-- cifra:duckdb_forensics.cifras.absolutos_marketplace_ge_3000=116 -->`116` con `≥ S/ 3,000` (equipos médicos/industriales y vendedores externos; solo <!-- cifra:duckdb_forensics.cifras.absolutos_marketplace_causa_marketplace_absurdo=1 -->`1` caso absurdo evidente en consumo masivo).
2. **Canal `propio` legítimo de alta gama o electrohogar**: en los <!-- cifra:duckdb_forensics.cifras.cobertura_target_propio=49484 -->`49,484` SKUs propios, solo <!-- cifra:duckdb_forensics.cifras.absolutos_propio_ge_500=73 -->`73` superan `S/ 500`, <!-- cifra:duckdb_forensics.cifras.absolutos_propio_ge_1000=22 -->`22` superan `S/ 1,000` y apenas <!-- cifra:duckdb_forensics.cifras.absolutos_propio_ge_3000=2 -->`2` superan `S/ 3,000` (vinos de colección como Vega Sicilia Único). Además, <!-- cifra:duckdb_forensics.cifras.absolutos_propio_causa_mal_categorizado=5 -->`5` SKUs son durables mal categorizados en departamentos de cuidado personal.
3. **Inflación artificial en `precio_por_unidad_base` (`precio_unitario`)**: entre los <!-- cifra:duckdb_forensics.cifras.pu_propio_validos=47863 -->`47,863` SKUs propios con precio unitario válido, <!-- cifra:duckdb_forensics.cifras.pu_propio_ge_500=1150 -->`1,150` superan `S/ 500` por unidad base. De ellos, <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_n_excluidos_total=58 -->`58` casos extremos (`S/ 9,900` a `S/ 2,130,000/kg` o `/L`) se deben a errores de unidad en origen o de parseo en `fichas.py` (<!-- cifra:duckdb_forensics.cifras.pu_causa_bug_parser_multipack=36 -->`36` multipacks, <!-- cifra:duckdb_forensics.cifras.pu_causa_bug_parser_dosis_mg=15 -->`15` suplementos donde se tomó la dosis en `mg` como peso neto, y <!-- cifra:duckdb_forensics.cifras.pu_causa_typo_unidad_retailer=7 -->`7` typos del título en el retailer).

---

## 2. Metodología, ventana y trazabilidad `Bronze → precios`

La auditoría se ejecutó sobre `data/historial.duckdb` y los archivos Bronze del corte <!-- cifra:target_dt=2026-12-01 -->`2026-12-01`, cubriendo una ventana reciente de análisis desde <!-- cifra:window_start=2026-11-26 -->`2026-11-26` hasta `2026-12-01` (fechas disponibles en ventana: `2026-11-26`, `2026-11-27`, `2026-11-29`, `2026-11-30` y `2026-12-01`). El hueco del **`2026-11-28`** queda documentado como día sin ingesta en la serie histórica.

### Trazabilidad `Bronze → precios` (`2026-12-01`)

| Cadena | Auditados | En `precios` | Emparejados | Mismatch payload→Bronze | Mismatch Bronze→`precios` | `list_price` fill ignorado | Inversiones |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `metro` | <!-- cifra:bronze_vs_precios.by_retailer.metro.audited=13950 -->13,950 | 13,950 | 13,950 | <!-- cifra:bronze_vs_precios.by_retailer.metro.payload_vs_bronze_mismatches=0 -->0 | <!-- cifra:bronze_vs_precios.by_retailer.metro.bronze_vs_precios_mismatches=0 -->0 | 0 | 0 |
| `plazavea` | <!-- cifra:bronze_vs_precios.by_retailer.plazavea.audited=51036 -->51,036 | 51,036 | 51,036 | <!-- cifra:bronze_vs_precios.by_retailer.plazavea.payload_vs_bronze_mismatches=0 -->0 | <!-- cifra:bronze_vs_precios.by_retailer.plazavea.bronze_vs_precios_mismatches=0 -->0 | 0 | 0 |
| `tottus` | <!-- cifra:bronze_vs_precios.by_retailer.tottus.audited=6386 -->6,386 | 6,386 | 6,386 | <!-- cifra:bronze_vs_precios.by_retailer.tottus.payload_vs_bronze_mismatches=0 -->0 | <!-- cifra:bronze_vs_precios.by_retailer.tottus.bronze_vs_precios_mismatches=0 -->0 | <!-- cifra:bronze_vs_precios.by_retailer.tottus.list_price_fill_ignored=3199 -->3,199 | 0 |
| `wong` | <!-- cifra:bronze_vs_precios.by_retailer.wong.audited=18093 -->18,093 | 18,093 | 18,093 | <!-- cifra:bronze_vs_precios.by_retailer.wong.payload_vs_bronze_mismatches=0 -->0 | <!-- cifra:bronze_vs_precios.by_retailer.wong.bronze_vs_precios_mismatches=0 -->0 | 0 | 0 |
| **Total** | <!-- cifra:bronze_vs_precios.total_audited=89465 -->**89,465** | <!-- cifra:bronze_vs_precios.total_in_precios=89465 -->**89,465** | <!-- cifra:bronze_vs_precios.total_matched=89465 -->**89,465** | <!-- cifra:bronze_vs_precios.payload_vs_bronze_mismatches=0 -->**0** | <!-- cifra:bronze_vs_precios.bronze_vs_precios_mismatches=0 -->**0** | <!-- cifra:bronze_vs_precios.list_price_fill_ignored=3199 -->**3,199** | <!-- cifra:bronze_vs_precios.inversions_total=0 -->**0** |

El único comportamiento especial observado en `tottus` es esperado: en <!-- cifra:bronze_vs_precios.list_price_fill_ignored=3199 -->`3,199` SKUs sin `list_price` explícito en el payload, la capa Silver/Gold rellena `list_price = selling_price` sin alterar el precio de venta.

---

## 3. Análisis por eje

### 3.1 Precios absolutos: canal `propio` vs. `marketplace`

En `2026-12-01` hay <!-- cifra:duckdb_forensics.cifras.cobertura_target_skus_total=89465 -->`89,465` SKUs activos (`0` con canal <!-- cifra:duckdb_forensics.cifras.cobertura_target_desconocido=0 -->desconocido):
- **Propio (`propio`):** <!-- cifra:duckdb_forensics.cifras.cobertura_target_propio=49484 -->`49,484` SKUs (`wong`: <!-- cifra:duckdb_forensics.cifras.cobertura_target_wong_propio=18093 -->`18,093`, `metro`: <!-- cifra:duckdb_forensics.cifras.cobertura_target_metro_propio=13943 -->`13,943`, `plazavea`: <!-- cifra:duckdb_forensics.cifras.cobertura_target_plazavea_propio=11062 -->`11,062`, `tottus`: <!-- cifra:duckdb_forensics.cifras.cobertura_target_tottus_propio=6386 -->`6,386`).
- **Marketplace (`marketplace`):** <!-- cifra:duckdb_forensics.cifras.cobertura_target_marketplace=39981 -->`39,981` SKUs (`plazavea`: <!-- cifra:duckdb_forensics.cifras.cobertura_target_plazavea_marketplace=39974 -->`39,974`, `metro`: <!-- cifra:duckdb_forensics.cifras.cobertura_target_metro_marketplace=7 -->`7`).

En `propio`, se identificaron <!-- cifra:duckdb_forensics.cifras.absolutos_propio_zmad_gt_3_5=165 -->`165` SKUs con `z-score MAD > 3.5` dentro de su departamento y <!-- cifra:duckdb_forensics.cifras.absolutos_propio_extremos_total=199 -->`199` extremos totales: <!-- cifra:duckdb_forensics.cifras.absolutos_propio_causa_lujo_o_electro_legitimo=68 -->`68` son licores de alta gama o electrohogar legítimo, <!-- cifra:duckdb_forensics.cifras.absolutos_propio_causa_mal_categorizado=5 -->`5` son productos durables mal categorizados en higiene/belleza (por ejemplo, camas o secadoras), y <!-- cifra:duckdb_forensics.cifras.absolutos_propio_causa_canal_propio_revision=126 -->`126` quedan para revisión muestral. En `marketplace`, de los <!-- cifra:duckdb_forensics.cifras.absolutos_marketplace_ge_3000=116 -->`116` SKUs `≥ S/ 3,000`, <!-- cifra:duckdb_forensics.cifras.absolutos_marketplace_causa_marketplace_extremo=115 -->`115` corresponden a equipamiento médico/industrial y <!-- cifra:duckdb_forensics.cifras.absolutos_marketplace_causa_marketplace_absurdo=1 -->`1` a un precio absurdo de consumo masivo (`Shampoo Head & Shoulders 180ml` a `S/ 9,899.00`).

![Distribución de precios por canal y cadena](assets/fig_aud01_distribucion_canal.png)

### 3.2 `precio_por_unidad_base`, `equivalentes` y sensibilidad antes/después

De los <!-- cifra:duckdb_forensics.cifras.pu_propio_validos=47863 -->`47,863` SKUs propios con `precio_por_unidad_base` válido, <!-- cifra:duckdb_forensics.cifras.pu_propio_ge_500=1150 -->`1,150` superan `S/ 500` por unidad base y <!-- cifra:duckdb_forensics.cifras.pu_equivalentes_outliers=227 -->`227` grupos `equivalentes` presentan outliers internos. La clasificación causal de los `1,150` casos `≥ S/ 500` es:
- `formato_pequeno_legitimo`: <!-- cifra:duckdb_forensics.cifras.pu_causa_formato_pequeno_legitimo=416 -->`416` (sachets, especias, muestras o formatos pequeños con precio unitario naturalmente alto).
- `bug_parser_multipack`: <!-- cifra:duckdb_forensics.cifras.pu_causa_bug_parser_multipack=36 -->`36` (multipacks donde `factor_base` quedó como el peso de 1 unidad o se dividió mal).
- `bug_parser_dosis_mg`: <!-- cifra:duckdb_forensics.cifras.pu_causa_bug_parser_dosis_mg=15 -->`15` (suplementos donde `30Mg` o `200Mg` fue interpretado como peso neto en `kg`).
- `typo_unidad_retailer`: <!-- cifra:duckdb_forensics.cifras.pu_causa_typo_unidad_retailer=7 -->`7` (errores de origen en el título del retailer, p. ej. `1.75ml` en lugar de `1.75L` o `1 g` en lugar de `1 kg`).
- `precio_unitario_revision`: <!-- cifra:duckdb_forensics.cifras.pu_causa_precio_unitario_revision=676 -->`676` casos restantes de cola alta.

Al excluir únicamente los <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_n_excluidos_total=58 -->`58` errores confirmados (`36 + 15 + 7`), la mediana (`p50`) prácticamente no se mueve, pero las colas extremas (`p99` y `max`) se corrigen drásticamente:

| Medida | Excluidos | `n` antes | `p50` antes | `p95` antes | `p99` antes | `max` antes | `n` después | `p50` después | `p95` después | `p99` después | `max` después |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `kg` | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_kg_n_excluidos=45 -->45 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_kg_n_antes=23240 -->23,240 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_kg_p50_antes=47.0 -->47.00 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_kg_p95_antes=292.6667 -->292.67 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_kg_p99_antes=854.2333 -->854.23 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_kg_max_antes=2130000.0 -->2,130,000.00 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_kg_n_despues=23195 -->23,195 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_kg_p50_despues=46.8438 -->46.84 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_kg_p95_despues=289.0 -->289.00 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_kg_p99_despues=750.0 -->750.00 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_kg_max_despues=69066.6667 -->69,066.67 |
| `L` | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_L_n_excluidos=13 -->13 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_L_n_antes=15717 -->15,717 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_L_p50_antes=51.2857 -->51.29 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_L_p95_antes=449.0 -->449.00 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_L_p99_antes=4284.0 -->4,284.00 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_L_max_antes=66000.0 -->66,000.00 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_L_n_despues=15704 -->15,704 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_L_p50_despues=51.2857 -->51.29 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_L_p95_despues=445.0 -->445.00 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_L_p99_despues=3997.475 -->3,997.48 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_L_max_despues=66000.0 -->66,000.00 |
| `u` | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_u_n_excluidos=0 -->0 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_u_n_antes=8906 -->8,906 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_u_p50_antes=5.3167 -->5.32 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_u_p95_antes=59.9 -->59.90 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_u_p99_antes=143.415 -->143.42 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_u_max_antes=1549.0 -->1,549.00 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_u_n_despues=8906 -->8,906 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_u_p50_despues=5.3167 -->5.32 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_u_p95_despues=59.9 -->59.90 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_u_p99_despues=143.415 -->143.42 | <!-- cifra:duckdb_forensics.cifras.pu_sensibilidad_u_max_despues=1549.0 -->1,549.00 |

![Causas de precio unitario extremo y sensibilidad](assets/fig_aud02_causas_precio_unitario.png)

### 3.3 `al_peso` / `unit_multiplier`, saltos temporales y `mismo_producto`

- **`al_peso` / `unit_multiplier`:** se registran <!-- cifra:duckdb_forensics.cifras.al_peso_total_skus=1382 -->`1,382` SKUs en <!-- cifra:duckdb_forensics.cifras.al_peso_grupos=173 -->`173` grupos equivalentes (<!-- cifra:duckdb_forensics.cifras.al_peso_fichas_true=1276 -->`1,276` marcados `al_peso=True` en `fichas`). De ellos, <!-- cifra:duckdb_forensics.cifras.al_peso_factor_1=1369 -->`1,369` tienen `factor_base = 1` y <!-- cifra:duckdb_forensics.cifras.al_peso_factor_match_multiplier=6 -->`6` muestran `factor_base == unit_multiplier`. No se observa distorsión sistemática del precio absoluto por `unit_multiplier`.
- **Saltos temporales (`≥ 2x`):** en la ventana `2026-11-26`–`2026-12-01` ocurrieron <!-- cifra:duckdb_forensics.cifras.dinamica_saltos_2x_ventana=168 -->`168` saltos bruscos (`≥ 2x`), de los cuales <!-- cifra:duckdb_forensics.cifras.dinamica_saltos_2x_activos_hoy=163 -->`163` siguen activos en `2026-12-01`.
- **Brechas `mismo_producto` (`> 2x`):** existen <!-- cifra:duckdb_forensics.cifras.brechas_mismo_producto_gt_2x=18 -->`18` grupos `mismo_producto` con brecha superior a `2x` entre cadenas en `2026-12-01`.
- **Ofertas 30d:** sobre <!-- cifra:duckdb_forensics.cifras.ofertas_30d_target_total=49484 -->`49,484` SKUs propios (`<!-- cifra:duckdb_forensics.cifras.ofertas_30d_target_n_obs_ge_10=47195 -->47,195` con `≥ 10` observaciones), se detectan <!-- cifra:duckdb_forensics.cifras.ofertas_30d_target_ficticias=8537 -->`8,537` ofertas clasificadas como ficticias.

![Productos al peso y saltos temporales](assets/fig_aud03_al_peso_y_saltos.png)

---

## 4. Guía de verificación manual de hoy (`2026-12-01`)

Para validar en vivo contra la web sin contaminar con SKUs históricos inactivos, se generó la lista exclusiva de `2026-12-01` con <!-- cifra:review_list_summary.total_links=167 -->`167` enlaces activos:
- **Documento Markdown:** [lista-revision-links-2026-12-01.md](lista-revision-links-2026-12-01.md)
- **CSV editable:** [assets/lista-revision-links-2026-12-01.csv](assets/lista-revision-links-2026-12-01.csv)

La lista se divide en tres prioridades:
- **`P0` (<!-- cifra:review_list_summary.por_prioridad.P0=71 -->`71` SKUs):** extremos de `ABSOLUTO_PROPIO`, `MARKETPLACE_EXTREMO` y `UNITARIO_EXTREMO` (incluye los `58` errores de parseo/origen y el caso absurdo de marketplace).
- **`P1` (<!-- cifra:review_list_summary.por_prioridad.P1=56 -->`56` SKUs):** saltos temporales `≥ 2x` y brechas `mismo_producto > 2x`.
- **`CONTROL` (<!-- cifra:review_list_summary.por_prioridad.CONTROL=40 -->`40` SKUs):** muestra aleatoria estratificada (`n = 40`, `10` por cadena) para estimar la tasa real de coincidencia con la web mediante **intervalo de confianza de Wilson al 95 %** (si `40/40` coinciden, el límite inferior del IC 95 % es `91.2 %`).

**Procedimiento:** abrir cada enlace, registrar `precio_web_observado`, marcar `coincide_web` (`SI`/`NO`) y añadir `comentario` en el CSV.

---

## 5. Recomendaciones priorizadas

1. **Filtros de consulta (inmediato, sin riesgo):**
   - Excluir `canal = 'marketplace'` por defecto en análisis de canasta básica y comparativas de supermercados.
   - Filtrar `precio_por_unidad_base` usando exclusión de casos `bug_parser_multipack`, `bug_parser_dosis_mg` y `typo_unidad_retailer` mientras se corrige el parser.
2. **Reglas en `fichas.py` (corto plazo, tras validar muestra):**
   - Corregir la extracción de dosis en `mg` para suplementos/vitaminas (no tratar `30Mg`/`200Mg` como peso neto en `kg`).
   - Corregir el cálculo de `factor_base` en multipacks (`200 Sobres de 1 gr`, `Twopack`, etc.) y añadir guardas de plausibilidad para typos evidentes (`1.75ml` en licores, `1 g` en abarrotes).
3. **Verificación web pendiente antes de tocar `rust-ingestor`:**
   - Completar la revisión manual de los `40` SKUs `CONTROL` y los `56` `P1` en [lista-revision-links-2026-12-01.md](lista-revision-links-2026-12-01.md). Dado que `Bronze → precios` tiene `0` discrepancias, **no se debe modificar `rust-ingestor`** salvo que la verificación web demuestre diferencias sistemáticas entre el HTML/API en vivo y el payload capturado.
