# Análisis de precios de supermercados en Perú (v0.1.8 · E1.7 + E1.8 + Black Friday)

**Cadenas analizadas:** Plaza Vea (SPSA / Intercorp), Metro y Wong (Cencosud), Tottus (Falabella)  
**Ventana observada:** 15 al 27 de noviembre de 2026 (<!-- cifra:n_capturas=10 -->10 capturas: 15–18, 21–22 y 24–27 nov; sin captura el 19, 20 y 23)  
**Fuente reproducible:** [`analisis/reporte_precios_retail_pe.ipynb`](../../analisis/reporte_precios_retail_pe.ipynb) (código fuente en [`analisis/reporte_precios_retail_pe.py`](../../analisis/reporte_precios_retail_pe.py), cifras verificadas en [`assets/cifras.json`](assets/cifras.json))

---

## Resumen ejecutivo

1. **Separar marketplace del canal propio sigue siendo indispensable.** De <!-- cifra:filas_precios=891169 -->891,169 filas en `precios`, <!-- cifra:filas_marketplace=396610 -->396,610 pertenecen a marketplace y se concentran en **Plaza Vea** (<!-- cifra:pct_marketplace_plazavea=0.779 -->77.9 % de sus filas; frente a 0.06 % en Metro y 0 % en Wong y Tottus). Todo el estudio analiza exclusivamente **canal propio** (`NOT COALESCE(es_marketplace, false)`, <!-- cifra:filas_propio=494559 -->494,559 filas).
2. **Empate técnico en la cima entre Plaza Vea y Tottus; Cencosud cobra ~4.0–4.5 % más.** En la canasta común de 4 tiendas (`mismo_producto`, `n =` <!-- cifra:n_ti_b4_mediana=280 -->280 productos con ≥4 días observados, Friedman $\chi^2(3) = 201.83$, $p = 1.70 \times 10^{-43}$, $W = 0.2403$), Plaza Vea es prácticamente indistinguible de Tottus (`+0.11 %` en media geométrica, IC 95 % `[-0.63 %, +0.88 %]`), `4.65 %` más barata que **Metro** (`-4.65 %`) y `6.05 %` más barata que **Wong** (`-6.05 %`, $p_{\text{Holm}} < 0.001$). Al ampliar a <!-- cifra:cpd_n_items=10648 -->10,648 productos compartidos en ≥2 tiendas mediante el modelo *Country-Product-Dummy* (CPD, SE clusterizados por producto, referencia = Plaza Vea), **Tottus** (`+0.20 %`, IC 95 % `[-0.87 %, +1.27 %]`) permanece en empate estadístico, mientras **Metro** (`+3.95 %`) y **Wong** (`+4.50 %`) mantienen un sobreprecio significativo.
3. **Metro y Wong operan prácticamente con un precio único Cencosud.** Sobre <!-- cifra:mw_n=9149 -->9,149 productos idénticos compartidos, el **<!-- cifra:mw_ident_pct=72.3 -->72.3 %** tiene exactamente el mismo `selling_price` y el **<!-- cifra:mw_1pct_pct=73.7 -->73.7 %** cae dentro de $\pm 1\ \%$ (brecha geométrica Metro vs. Wong: <!-- cifra:mw_jevons_pct=-0.51 -->`-0.51 %`, TOST $\pm 1\ \%: p = 3.61 \times 10^{-13}$).
4. **Black Friday (27 nov) disparó las ofertas de Plaza Vea (`51.4 %`) y la deflación en Tottus (`-1.99 %`).** Frente al periodo Pre-Black Friday (`15–26 nov`), **Plaza Vea** pasó de <!-- cifra:bf_pre_desc_pct_plazavea=34.08 -->`34.08 %` a <!-- cifra:bf_day_desc_pct_plazavea=51.44 -->`51.44 %` de SKUs propios con descuento abierto (`-3.24 %` Jevons vs. mediana Pre-BF; acumulado `15→27 nov` de **<!-- cifra:din_jevons_plazavea=-3.39 -->-3.39 %**). **Tottus** aceleró sus recortes el 27 nov (`-1.99 %` Jevons vs. Pre-BF; acumulado `15→27 nov` de **<!-- cifra:din_jevons_tottus=-1.98 -->-1.98 %**), frente a movimientos más moderados en Metro (`-1.14 %` el 27 nov) y Wong (`-0.98 %`).
5. **Canasta equivalente ampliada (45 tipos, 209 grupos) y Canasta Básica INEI:** El ahorro mediano al elegir la opción más barata por unidad base en `equivalentes` sube a **<!-- cifra:eq_ahorro_global_med_pct=35.3 -->35.3 %** (`n = 209` grupos observados, `5,866` *trade items*), y la marca propia ahorra una mediana del **<!-- cifra:mp_ahorro_pool_med=18.0 -->18.0 %** (`n =` <!-- cifra:mp_n_pares_total=289 -->289 pares). Al ponderar con pesos oficiales INEI el `2026-11-27`, la canasta mensual marca propia ahorra **<!-- cifra:inei_ahorro_plazavea=36.65 -->36.65 %** en Plaza Vea (`S/ 560.76` vs. `S/ 885.15`), **<!-- cifra:inei_ahorro_metro=22.94 -->22.94 %** en Metro (`S/ 729.58` vs. `S/ 946.71`), **<!-- cifra:inei_ahorro_wong=20.0 -->20.00 %** en Wong (`S/ 910.07` vs. `S/ 1,137.64`) y **<!-- cifra:inei_ahorro_tottus=2.38 -->2.38 %** en Tottus (`S/ 714.08` vs. `S/ 731.50`).
6. **Promociones multicombo y auditoría de precios inflados:** El 27 nov se identificaron <!-- cifra:promo_mc_total_skus=1002 -->1,002 SKUs propios con promociones multicombo determinísticas (`2.89 %` en Metro, `2.62 %` en Tottus, `2.38 %` en Wong; `0 %` parseable en Plaza Vea por usar tags de tarjeta), con ahorros efectivos medianos de `25.0–33.3 %`. La auditoría de 7 días detectó <!-- cifra:aud_saltos_7d_total=507 -->507 casos con salto de `list_price > 15 %` acompañados de descuento aparente (`94` el 27 nov, liderados por Wong con `48` y Metro con `35`); la regla de mediana móvil 30d aún muestra `0` casos por requerir `>= 10` capturas previas (máximo observado: `9`).

---

## 1. Auditoría del dataset y cobertura de las capas E1.7 / E1.8

### 1.1 Cobertura del catálogo y separación de marketplace

El archivo `historial.duckdb` contiene <!-- cifra:n_capturas=10 -->10 capturas entre el <!-- cifra:fecha_ini=2026-11-15 -->`2026-11-15` y el <!-- cifra:fecha_fin=2026-11-27 -->`2026-11-27` (con dos huecos operativos: 19–20 nov y 23 nov). El catálogo bimestral acumula <!-- cifra:skus_catalogo_productos=106986 -->106,986 SKUs únicos (`bridge_sku_trade_item` vigente cubre el 100 %), de los cuales <!-- cifra:skus_en_precios=93894 -->93,894 tuvieron precio en stock en al menos una captura.

| Cadena | Grupo | SKUs propios distintos | SKUs propios / captura | Filas propias | % Marketplace | % Desc. abierto (10 días)* | % Tarjeta visible (10 días)* |
|---|---|---:|---:|---:|---:|---:|---:|
| **Plaza Vea** | SPSA | <!-- cifra:skus_propio_plazavea=11686 -->11,686 | <!-- cifra:skus_propio_por_captura_plazavea=11248 -->11,248 | 112,485 | **<!-- cifra:pct_marketplace_plazavea=0.779 -->77.9 %** | 35.8 % | 1.86 % |
| **Metro** | Cencosud | <!-- cifra:skus_propio_metro=14248 -->14,248 | <!-- cifra:skus_propio_por_captura_metro=13938 -->13,938 | 139,376 | 0.06 % | 29.2 % | 0.20 % |
| **Wong** | Cencosud | <!-- cifra:skus_propio_wong=18640 -->18,640 | <!-- cifra:skus_propio_por_captura_wong=17963 -->17,963 | 179,631 | 0.0 % | 29.2 % | 0.15 % |
| **Tottus** | Falabella | <!-- cifra:skus_propio_tottus=7025 -->7,025 | <!-- cifra:skus_propio_por_captura_tottus=6307 -->6,307 | 63,067 | 0.0 % | 47.1 % | 2.06 % |

*\* Sobre filas de canal propio con `selling_price > 0`; descuento abierto = `list_price > selling_price + 0.005`; tarjeta visible = `card_price > 0` y `card_price < selling_price - 0.005`.*

![Cobertura del tracker](assets/fig01_cobertura.png)

> [!TIP]
> **Visualización interactiva:** [Treemap de catálogo propio por cadena y departamento homologado (27 nov 2026)](assets/plotly01_treemap_catalogo.html) ([vista estática PNG](assets/plotly01_treemap_catalogo.png)).

### 1.2 Cobertura de identidad canónica (E1.7 / E1.8) y cola humana en PostgreSQL

Sobre los SKUs de canal propio activos el `2026-11-27`, la tasa de identidad **confirmada** (`N1`, `N1b`, `N2` o `H`) alcanzó el **<!-- cifra:pct_confirmado_total=0.8856 -->88.6 %** en el agregado (impulsada por la resolución de Tottus y Plaza Vea):

- **Metro:** <!-- cifra:pct_confirmado_metro=0.9981 -->**99.8 %** confirmado.
- **Wong:** <!-- cifra:pct_confirmado_wong=0.9662 -->**96.6 %** confirmado.
- **Tottus:** <!-- cifra:pct_confirmado_tottus=0.7142 -->**71.4 %** confirmado (sube desde 14.8 % tras la sincronización `N2` y la resolución humana `H`).
- **Plaza Vea:** <!-- cifra:pct_confirmado_plazavea=0.7126 -->**71.3 %** confirmado.

En PostgreSQL (`retail_intel`, solo lectura) permanecen **<!-- cifra:cola_pendiente_total=3974 -->3,974 ítems pendientes** en `match_review_queue`:
- <!-- cifra:cola_abstencion_n3_pendiente=400 -->**400** candidatos `abstencion_n3` (todos en **Tottus**, tras <!-- cifra:revision_humana_MATCH=98 -->98 `MATCH` y <!-- cifra:revision_humana_NON_MATCH=2 -->2 `NON_MATCH` ya resueltos manualmente).
- `3,223` casos `codigo_con_conflicto` (`2,634` en Plaza Vea, `589` en Wong), `300` `multiples_trade_items` (`203` en Tottus, `96` en Plaza Vea, `1` en Metro), `49` `cambio_sku_humano` en Tottus y `2` `colision_gtin_distinto` en Wong.

**Verificación de `mismo_producto` Gold:** Tras el parche del Plan 2 en `scripts/historial.py`, la vista Gold `mismo_producto` coincide exactamente con la agregación estricta de canal propio en todas las fechas (`269` productos en 4 tiendas, `1,607` en 3 tiendas y `8,558` en ≥2 tiendas el `2026-11-27`). Existen <!-- cifra:dup_sku_por_trade_item_total=269 -->269 combinaciones `(día, trade_item_id, retailer)` con >1 SKU propio activo en las 10 capturas (`24` el `2026-11-27`), resueltas con `min(selling_price)`.

### 1.3 Cobertura ampliada de `equivalentes` (E1.8.5 — 45 tipos)

La capa `equivalentes` define <!-- cifra:eq_grupos_dim=216 -->216 grupos de comparación en <!-- cifra:eq_tipos=45 -->45 tipos y <!-- cifra:eq_macros=7 -->7 macro-categorías (`7,890` *trade items* asignados). En las 10 capturas se observan precios en **<!-- cifra:eq_grupos=209 -->209 grupos** (<!-- cifra:eq_grupos_unidad_kg=121 -->121 en `kg`, <!-- cifra:eq_grupos_unidad_L=64 -->64 en `L`, <!-- cifra:eq_grupos_unidad_u=24 -->24 en `u`), cubriendo <!-- cifra:eq_trade_items=5866 -->5,866 *trade items* y <!-- cifra:eq_filas=78781 -->78,781 filas. El `2026-11-27`, **<!-- cifra:eq_grupos_4tiendas_ult=161 -->161 grupos** tienen presencia simultánea de las 4 cadenas (`24` de 3, `10` de 2 y `13` de 1 tienda).

---

## 2. Competitividad en productos idénticos (`mismo_producto`)

### 2.1 Canasta balanceada de 4 tiendas (`n = 280`)

Sobre los <!-- cifra:n_ti_b4_mediana=280 -->280 *trade items* presentes en las 4 cadenas durante al menos 4 capturas (mediana de `selling_price` por producto y cadena):

- **Costo total de la canasta (Dutot):** Plaza Vea **S/ <!-- cifra:costo_b4_plazavea=4124.0 -->4,124.00** (`100.00`), Tottus **S/ <!-- cifra:costo_b4_tottus=4129.04 -->4,129.04** (<!-- cifra:indice_b4_dutot_tottus=100.12 -->`100.12`), Metro **S/ <!-- cifra:costo_b4_metro=4290.65 -->4,290.65** (<!-- cifra:indice_b4_dutot_metro=104.04 -->`104.04`) y Wong **S/ <!-- cifra:costo_b4_wong=4348.62 -->4,348.62** (<!-- cifra:indice_b4_dutot_wong=105.45 -->`105.45`).
- **Prueba ómnibus (Friedman):** $\chi^2(3) =$ <!-- cifra:friedman_chi2=201.83 -->`201.83`, $p = 1.70 \times 10^{-43}$, concordancia de Kendall $W =$ <!-- cifra:kendall_w=0.2403 -->`0.2403`.

| Par (A vs. B) | n | Brecha Jevons (%) [IC 95 % BCa] | Mediana (%) [IC 95 %] | A más barato / igual / más caro | $r_{\text{rb}}$ (efecto) | $p_{\text{Holm}}$ (Wilcoxon) |
|---|---:|---:|---:|---:|---:|---:|
| Plaza Vea vs. Metro | 280 | **<!-- cifra:b4_jevons_plazavea_metro=-4.65 -->-4.65 %** [-5.85, -3.51] | -2.05 % [-3.78, -0.72] | 58.2 % / 21.4 % / 20.4 % | <!-- cifra:b4_rrb_plazavea_metro=-0.57 -->-0.570 | < 0.001 |
| Plaza Vea vs. Wong | 280 | **<!-- cifra:b4_jevons_plazavea_wong=-6.05 -->-6.05 %** [-7.33, -4.89] | -3.28 % [-4.73, -1.81] | 62.5 % / 21.8 % / 15.7 % | <!-- cifra:b4_rrb_plazavea_wong=-0.698 -->-0.698 | < 0.001 |
| Plaza Vea vs. Tottus | 280 | **<!-- cifra:b4_jevons_plazavea_tottus=0.11 -->+0.11 %** [-0.63, +0.88] | 0.00 % [0.00, +0.27] | 17.5 % / 35.0 % / 47.5 % | <!-- cifra:b4_rrb_plazavea_tottus=0.224 -->+0.224 | < 0.001 |
| Metro vs. Wong | 280 | **<!-- cifra:b4_jevons_metro_wong=-1.46 -->-1.46 %** [-2.10, -0.92] | 0.00 % [0.00, 0.00] | 27.9 % / 64.3 % / 7.9 % | <!-- cifra:b4_rrb_metro_wong=-0.521 -->-0.521 | < 0.001 |
| Metro vs. Tottus | 280 | **<!-- cifra:b4_jevons_metro_tottus=5.0 -->+5.00 %** [+3.62, +6.51] | +2.05 % [+1.21, +4.44] | 20.7 % / 14.6 % / 64.6 % | <!-- cifra:b4_rrb_metro_tottus=0.528 -->+0.528 | < 0.001 |
| Wong vs. Tottus | 280 | **<!-- cifra:b4_jevons_wong_tottus=6.56 -->+6.56 %** [+5.05, +8.14] | +3.97 % [+2.27, +5.62] | 16.8 % / 12.5 % / 70.7 % | <!-- cifra:b4_rrb_wong_tottus=0.619 -->+0.619 | < 0.001 |

### 2.2 Modelo CPD sobre todos los productos compartidos (`n = 10,648`) y paridad Metro–Wong

Sobre el universo completo de <!-- cifra:cpd_n_items=10648 -->10,648 *trade items* en ≥2 tiendas (<!-- cifra:cpd_n_obs=23517 -->23,517 observaciones), mediante regresión *Country-Product-Dummy* ($\ln p_{ij} = \alpha_i + \beta_j + \varepsilon_{ij}$, SE clusterizados por producto, referencia = Plaza Vea):

- **Tottus:** <!-- cifra:cpd_diff_tottus_pct=0.2 -->**+0.20 %** (IC 95 % `[`<!-- cifra:cpd_lo_tottus_pct=-0.87 -->`-0.87 %`, <!-- cifra:cpd_hi_tottus_pct=1.27 -->`+1.27 %` `]`) → sin diferencia estadísticamente distinguible frente a Plaza Vea.
- **Metro:** <!-- cifra:cpd_diff_metro_pct=3.95 -->**+3.95 %** (IC 95 % `[`<!-- cifra:cpd_lo_metro_pct=3.36 -->`+3.36 %`, <!-- cifra:cpd_hi_metro_pct=4.55 -->`+4.55 %` `]`).
- **Wong:** <!-- cifra:cpd_diff_wong_pct=4.5 -->**+4.50 %** (IC 95 % `[`<!-- cifra:cpd_lo_wong_pct=3.89 -->`+3.89 %`, <!-- cifra:cpd_hi_wong_pct=5.11 -->`+5.11 %` `]`).

En la comparación directa **Metro vs. Wong** (`n =` <!-- cifra:mw_n=9149 -->9,149 productos), el **<!-- cifra:mw_ident_pct=72.3 -->72.3 %** tiene precio exactamente idéntico y el **<!-- cifra:mw_1pct_pct=73.7 -->73.7 %** difiere como máximo $\pm 1\ \%$. El test de equivalencia TOST confirma equivalencia media dentro de $\pm 1\ \%$ ($p = 3.61 \times 10^{-13}$).

![Matriz pareada y distribución B4](assets/fig02_mismo_producto_matriz_y_dist.png)

> [!TIP]
> **Visualización interactiva:** [Dispersión interactiva en la canasta común de 4 tiendas (n = 280)](assets/plotly02_scatter_b4.html) ([vista estática PNG](assets/plotly02_scatter_b4.png)).

### 2.3 Inspección de outliers extremos (`max/min > 2.0`)

En los `10,648` *trade items* compartidos aparecen **<!-- cifra:outliers_ratio2_n=11 -->11 casos** con razón `max/min > 2.0`:

| Producto | Marca | Mín (S/) | Máx (S/) | Razón | Detalle por cadena y método | Diagnóstico |
|---|---|---:|---:|---:|---|---|
| Chocolate Milky La Ibérica Sin Azúcar 50 g | `laiberica` | 7.30 | 74.80 | 10.25× | `plazavea:7.3(N1), tottus:74.8(N2)` | Posible error de unidad/pack en `N2` de Tottus; revisar |
| Cava Brut Nature Gran Reserva Juvé & Camps 750 ml | `juvecamps` | 104.90 | 299.90 | 2.86× | `plazavea:104.9(N2), wong:299.9(N1)` | Posible diferencia de añada/edición en `N2` o liquidación; revisar |
| Body Mist Beauty Care Love Summer 250 ml | `beautycare` | 11.90 | 29.90 | 2.51× | `metro:11.9(N1b), wong:29.9(N1b)` | Match interno Cencosud (`N1b`); liquidación en Metro |
| Body Mist Beauty Care Coconut 250 ml | `beautycare` | 11.90 | 29.90 | 2.51× | `metro:11.9(N1b), wong:29.9(N1b)` | Match interno Cencosud (`N1b`); liquidación en Metro |
| Body Lotion Beauty Care Love Summer 250 ml | `beautycare` | 11.90 | 29.50 | 2.48× | `metro:11.9(N1b), wong:29.5(N1b)` | Match interno Cencosud (`N1b`); liquidación en Metro |
| Lasagna Barilla Caja 500 g | `barilla` | 10.00 | 24.50 | 2.45× | `plazavea:10.0(N1), metro:23.5(N1), wong:24.5(N1)` | Match GTIN exacto (`N1`); promo agresiva de Plaza Vea |
| Vinagre Balsámico Carbonell 250 ml | `carbonell` | 6.50 | 13.90 | 2.14× | `plazavea:6.5(N1), wong:13.9(N1), metro:13.9(N1)` | Match GTIN exacto (`N1`); promo agresiva de Plaza Vea |
| Espumante Rosé Chandon 750 ml | `chandon` | 52.90 | 109.90 | 2.08× | `plazavea:52.9(N2), wong:109.9(N1), metro:109.9(N1)` | Coherente con Chandon Cuvée (`N1`) |
| Espumante Cuvée Brut Nature Chandon 750 ml | `chandon` | 52.90 | 109.90 | 2.08× | `plazavea:52.9(N1), metro:109.9(N1)` | Match GTIN exacto (`N1`); promo agresiva de Plaza Vea |
| Aceite Gourmet Provenzal Oleico 355 ml | `oleico` | 12.50 | 25.90 | 2.07× | `plazavea:12.5(N1), wong:25.9(N1)` | Match GTIN exacto (`N1`) |
| Mantequilla sin Lactosa Soresina 125 g | `soresina` | 13.79 | 27.90 | 2.02× | `plazavea:13.79(N1), wong:27.9(N1)` | Match GTIN exacto (`N1`) |

La tasa mínima de anomalías (`11 / 10,648 = 0.10 %`, con solo 2 casos `N2` que ameritan verificación) confirma la precisión del motor de identidad `N1/N1b/N2`.

---

## 3. Impacto de promociones y tarjetas de fidelización (`27 nov`)

En la fotografía de Black Friday (`2026-11-27`, canal propio):

- **Frecuencia y profundidad de descuento (`list_price > selling_price + 0.005`):** Plaza Vea (<!-- cifra:ult_pct_desc_plazavea=0.5144 -->`51.4 %`, mediana de rebaja <!-- cifra:ult_desc_med_plazavea=13.1 -->`13.1 %`) y Tottus (<!-- cifra:ult_pct_desc_tottus=0.4454 -->`44.5 %`, mediana <!-- cifra:ult_desc_med_tottus=10.0 -->`10.0 %`) superan ampliamente a Metro (<!-- cifra:ult_pct_desc_metro=0.3055 -->`30.6 %`, mediana <!-- cifra:ult_desc_med_metro=18.0 -->`18.0 %`) y Wong (<!-- cifra:ult_pct_desc_wong=0.3051 -->`30.5 %`, mediana <!-- cifra:ult_desc_med_wong=18.6 -->`18.6 %`). La asociación es significativa (Cramér $V =$ <!-- cifra:desc_cramer_v=0.187 -->`0.187`; Kruskal-Wallis $H =$ <!-- cifra:desc_kw_h=1646.5 -->`1,646.5`, $\varepsilon^2 =$ <!-- cifra:desc_kw_eps2=0.0895 -->`0.0895`; en B4 `n = 269`, Cochran $Q =$ <!-- cifra:b4_cochran_q=122.47 -->`122.47`, $p = 2.27 \times 10^{-26}$).
- **Liderazgo en B4 según régimen de precio (`2026-11-27`, `n =` <!-- cifra:n_ti_b4_25nov=269 -->269):**
  - *Precio lista:* Plaza Vea líder/empatado en **<!-- cifra:lid_lista_plazavea=90.7 -->90.7 %** (`S/ 4,065.85`), Tottus <!-- cifra:lid_lista_tottus=66.9 -->`66.9 %` (`S/ 4,152.39`), Metro <!-- cifra:lid_lista_metro=35.3 -->`35.3 %` (`S/ 4,310.29`), Wong <!-- cifra:lid_lista_wong=32.7 -->`32.7 %` (`S/ 4,332.53`).
  - *Venta abierta (`selling_price`):* Plaza Vea <!-- cifra:lid_venta_plazavea=69.1 -->`69.1 %` (`S/ 3,686.77`), Tottus <!-- cifra:lid_venta_tottus=52.0 -->`52.0 %` (`S/ 3,857.12`), Metro <!-- cifra:lid_venta_metro=21.6 -->`21.6 %` (`S/ 3,992.04`), Wong <!-- cifra:lid_venta_wong=16.4 -->`16.4 %` (`S/ 4,013.20`).
  - *Con tarjeta (`min(selling_price, card_price)`):* Plaza Vea <!-- cifra:lid_efectivo_plazavea=69.1 -->`69.1 %` (`S/ 3,686.37`), Tottus <!-- cifra:lid_efectivo_tottus=52.0 -->`52.0 %` (`S/ 3,857.12`).
- **Ahorro adicional cuando `card_price` sí está publicado (`2026-11-27`):** Plaza Vea (`n =` <!-- cifra:ult_n_tarj_plazavea=341 -->341 SKUs) ofrece una mediana extra de **<!-- cifra:ult_tarj_extra_med_plazavea=10.0 -->10.0 %** con Tarjeta Oh!; Tottus (`n =` <!-- cifra:ult_n_tarj_tottus=23 -->23 SKUs) ofrece **<!-- cifra:ult_tarj_extra_med_tottus=6.0 -->6.0 %** con CMR; Metro (`n =` <!-- cifra:ult_n_tarj_metro=5 -->5) `5.1 %`; Wong (`n =` <!-- cifra:ult_n_tarj_wong=0 -->0).

![Descuentos y liderazgo por régimen](assets/fig03_descuentos_y_tarjetas.png)

---

## 4. Canasta básica sin marca (`equivalentes`) y Marca Propia vs. Marca Líder

### 4.1 Ahorro dentro de grupos equivalentes y liderazgo por cadena (`2026-11-27`)

En los grupos con $\ge 3$ *trade items*, la opción más barata por unidad base (`S//kg`, `S//L`, `S//u`) ahorra una mediana del **<!-- cifra:eq_ahorro_global_med_pct=35.3 -->35.3 %** respecto a la mediana del grupo.

En los grupos con presencia de al menos 3 cadenas el `2026-11-27` (condicional a los grupos donde cada cadena tiene surtido):
- **Plaza Vea** tiene la opción más barata en el **<!-- cifra:eq_pct_barato_plazavea=50.8 -->50.8 %** de sus grupos (`n = 181`, brecha mediana frente al mínimo del grupo: <!-- cifra:eq_brecha_med_plazavea=0.0 -->`0.0 %`).
- **Metro** en el **<!-- cifra:eq_pct_barato_metro=35.1 -->35.1 %** (`n = 185`, brecha mediana <!-- cifra:eq_brecha_med_metro=5.5 -->`5.5 %`).
- **Tottus** en el **<!-- cifra:eq_pct_barato_tottus=29.5 -->29.5 %** (`n = 166`, brecha mediana <!-- cifra:eq_brecha_med_tottus=9.2 -->`9.2 %`).
- **Wong** en el **<!-- cifra:eq_pct_barato_wong=17.9 -->17.9 %** (`n = 184`, brecha mediana <!-- cifra:eq_brecha_med_wong=12.8 -->`12.8 %`).

> [!TIP]
> **Visualización interactiva:** [Brecha frente a la opción más barata por macro-categoría en `equivalentes` (27 nov 2026)](assets/plotly03_equivalentes_brecha.html) ([vista estática PNG](assets/plotly03_equivalentes_brecha.png)).

### 4.2 Marca propia vs. marca líder nacional (dentro de la misma cadena)

Comparando la marca propia más barata vs. la marca líder comercial dentro de la **misma tienda y mismo grupo** el `2026-11-27` (<!-- cifra:mp_n_pares_total=289 -->289 pares en <!-- cifra:mp_n_grupos=111 -->111 grupos):

| Cadena | Pares | Ahorro mediano MP vs. líder [IC 95 %] | % pares donde MP es más barata | $p_{\text{Holm}}$ (Wilcoxon) |
|---|---:|---:|---:|---:|
| **Tottus** (`tottus`, `preciouno`, `tottusxplend`) | <!-- cifra:mp_n_tottus=78 -->78 | **<!-- cifra:mp_ahorro_tottus=22.9 -->22.9 %** [18.8 %, 27.3 %] | 85.9 % | < 0.001 |
| **Plaza Vea** (`bells`, `bellsfrescos`, `bellsseleccion`) | <!-- cifra:mp_n_plazavea=61 -->61 | **<!-- cifra:mp_ahorro_plazavea=21.6 -->21.6 %** [13.9 %, 29.5 %] | 90.2 % | < 0.001 |
| **Metro** (`cuisineco`, `metro`, `maxima`) | <!-- cifra:mp_n_metro=78 -->78 | **<!-- cifra:mp_ahorro_metro=15.3 -->15.3 %** [11.4 %, 20.6 %] | 82.1 % | < 0.001 |
| **Wong** (`cuisineco`, `wong`) | <!-- cifra:mp_n_wong=72 -->72 | **<!-- cifra:mp_ahorro_wong=12.5 -->12.5 %** [8.6 %, 17.8 %] | 80.6 % | < 0.001 |
| **Total agrupado (bootstrap cluster por grupo)** | **289** | **<!-- cifra:mp_ahorro_pool_med=18.0 -->18.0 %** [<!-- cifra:mp_ahorro_pool_lo=13.4 -->13.4 %, <!-- cifra:mp_ahorro_pool_hi=22.2 -->22.2 %] | — | — |

Al restringir a envases de tamaño similar ($\pm 25\ \%$, `n =` <!-- cifra:mp_n_pares_tam25=239 -->239 pares), el ahorro mediano se mantiene en **<!-- cifra:mp_ahorro_tam25_med=17.9 -->17.9 %**. Por submarca (`n ≥ 5`), la escalera va desde `preciouno` (`26.3 %`), `bells` (`22.2 %`), `tottus` (`21.3 %`), `maxima` (`21.1 %`), `metro` (`15.2 %`), `wong` (`14.3 %`) hasta `cuisineco` (`14.1 %` en Metro / `10.9 %` en Wong).

![Ahorro marca propia y equivalentes](assets/fig04_marca_propia_y_equivalentes.png)

---

## 5. Dinámica temporal (`15 al 27 de noviembre`)

Sobre el panel balanceado de SKUs presentes en las 10 capturas (Plaza Vea <!-- cifra:bal_skus_plazavea=10430 -->10,430; Metro <!-- cifra:bal_skus_metro=13491 -->13,491; Wong <!-- cifra:bal_skus_wong=16366 -->16,366; Tottus <!-- cifra:bal_skus_tottus=4862 -->4,862):

| Cadena | SKUs balanceados | Tasa diaria venta (`cloglog`) | Tasa diaria lista (`cloglog`) | Suben neto (%) | Bajan neto (%) | Sin cambio (%) | Jevons acum. 15→27 nov [IC 95 %] | $p_{\text{Holm}}$ (signo neto) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Plaza Vea** | 10,430 | <!-- cifra:din_haz_sell_plazavea=5.91 -->5.91 % | <!-- cifra:din_haz_list_plazavea=0.68 -->0.68 % | 4.0 % | **35.9 %** | 60.1 % | **<!-- cifra:din_jevons_plazavea=-3.39 -->-3.39 %** [-3.56, -3.23] | < 0.001 |
| **Metro** | 13,491 | <!-- cifra:din_haz_sell_metro=3.99 -->3.99 % | <!-- cifra:din_haz_list_metro=0.65 -->0.65 % | 10.8 % | 14.0 % | 75.2 % | **<!-- cifra:din_jevons_metro=-0.43 -->-0.43 %** [-0.60, -0.26] | < 0.001 |
| **Wong** | 16,366 | <!-- cifra:din_haz_sell_wong=3.55 -->3.55 % | <!-- cifra:din_haz_list_wong=0.46 -->0.46 % | 10.2 % | 13.8 % | 76.0 % | **<!-- cifra:din_jevons_wong=-0.35 -->-0.35 %** [-0.51, -0.19] | < 0.001 |
| **Tottus** | 4,862 | **<!-- cifra:din_haz_sell_tottus=9.2 -->9.20 %** | <!-- cifra:din_haz_list_tottus=0.54 -->0.54 % | 20.1 % | 25.4 % | 54.6 % | **<!-- cifra:din_jevons_tottus=-1.98 -->-1.98 %** [-2.38, -1.59] | < 0.001 |

**Lectura competitiva:** Con el cierre de Black Friday el 27 de noviembre, tanto Plaza Vea como Tottus profundizaron sus bajas netas respecto al corte del 25 nov (`-2.00 %` → `-3.39 %` en Plaza Vea con 35.9 % de SKUs bajando; `+0.01 %` → `-1.98 %` en Tottus con un salto en su tasa diaria de rotación de `6.34 %` a `9.20 %/día`).

![Dinámica temporal](assets/fig05_dinamica_temporal.png)

> [!TIP]
> **Visualización interactiva:** [Dinamismo diario (`cloglog`) vs. intensidad promocional por departamento homologado](assets/plotly04_volatilidad_vs_descuento.html) ([vista estática PNG](assets/plotly04_volatilidad_vs_descuento.png)).

---

## 6. Nuevas capas post-v0.1.8: Canasta INEI, multicombo y corte Black Friday (`27 nov`)

### 6.1 Canasta Básica Ponderada INEI (`2026-11-27`)

Aplicando `comparar_canasta_lider_vs_propia()` con la canasta de 25 tipos básicos ponderados según el IPC de Lima Metropolitana (INEI base 2021) sobre `equivalentes` el `2026-11-27`:

| Cadena | Tipos comparados | Canasta Líder (S/ mes) | Canasta Marca Propia (S/ mes) | Ahorro mensual (%) |
|---|---:|---:|---:|---:|
| **Plaza Vea** | <!-- cifra:inei_tipos_plazavea=22 -->22 | S/ <!-- cifra:inei_lider_plazavea=885.15 -->885.15 | S/ <!-- cifra:inei_propia_plazavea=560.76 -->560.76 | **<!-- cifra:inei_ahorro_plazavea=36.65 -->36.65 %** |
| **Metro** | <!-- cifra:inei_tipos_metro=21 -->21 | S/ <!-- cifra:inei_lider_metro=946.71 -->946.71 | S/ <!-- cifra:inei_propia_metro=729.58 -->729.58 | **<!-- cifra:inei_ahorro_metro=22.94 -->22.94 %** |
| **Wong** | <!-- cifra:inei_tipos_wong=19 -->19 | S/ <!-- cifra:inei_lider_wong=1137.64 -->1,137.64 | S/ <!-- cifra:inei_propia_wong=910.07 -->910.07 | **<!-- cifra:inei_ahorro_wong=20.0 -->20.00 %** |
| **Tottus** | <!-- cifra:inei_tipos_tottus=21 -->21 | S/ <!-- cifra:inei_lider_tottus=731.5 -->731.50 | S/ <!-- cifra:inei_propia_tottus=714.08 -->714.08 | **<!-- cifra:inei_ahorro_tottus=2.38 -->2.38 %** |

*Nota:* El ahorro menor en Tottus (`2.38 %`) en la canasta agregada ponderada refleja que su canasta de marcas líderes observada el 27 nov ya es la más baja (`S/ 731.50`), mientras que por pares individuales dentro de los 78 grupos compartidos su marca propia mantiene una mediana de ahorro de `22.9 %`.

### 6.2 Promociones multicombo (`2026-11-27`)

Al aplicar `parse_promocion_texto()` (`scripts/matching/promociones.py`) sobre los listados de canal propio del `2026-11-27` (`2x1`, `3x2`, `2do al X%` incluyendo `Tag-p2con40`, y combos de precio fijo incluyendo `Tag-p2x23.90`):

| Cadena | SKUs propios con multicombo | % sobre catálogo propio | Reducción efectiva mediana (%) |
|---|---:|---:|---:|
| **Metro** | <!-- cifra:promo_mc_skus_metro=402 -->402 | <!-- cifra:promo_mc_pct_metro=2.89 -->2.89 % | <!-- cifra:promo_mc_ahorro_med_metro=25.0 -->25.00 % |
| **Wong** | <!-- cifra:promo_mc_skus_wong=432 -->432 | <!-- cifra:promo_mc_pct_wong=2.38 -->2.38 % | <!-- cifra:promo_mc_ahorro_med_wong=25.0 -->25.00 % |
| **Tottus** | <!-- cifra:promo_mc_skus_tottus=168 -->168 | <!-- cifra:promo_mc_pct_tottus=2.62 -->2.62 % | <!-- cifra:promo_mc_ahorro_med_tottus=33.33 -->33.33 % |
| **Plaza Vea** | <!-- cifra:promo_mc_skus_plazavea=0 -->0 | <!-- cifra:promo_mc_pct_plazavea=0.0 -->0.00 % | <!-- cifra:promo_mc_ahorro_med_plazavea=0.0 -->0.00 % |

- **Total de SKUs únicos con multicombo parseado:** <!-- cifra:promo_mc_total_skus=1002 -->1,002 SKUs:
  - Precio fijo `NxS/Y` / `Tag-p2x23.90`: <!-- cifra:promo_fam_skus_nx_precio_fijo=463 -->463 SKUs (ahorro mediano efectivo <!-- cifra:promo_fam_ahorro_nx_precio_fijo=25.06 -->`25.06 %`).
  - `3x2`: <!-- cifra:promo_fam_skus_3x2=259 -->259 SKUs (`33.33 %` efectivo).
  - `2do al X%` / `Tag-p2con40`: <!-- cifra:promo_fam_skus_2do_al_x=258 -->258 SKUs (mediana `20.00 %` efectivo).
  - `2x1`: <!-- cifra:promo_fam_skus_2x1=22 -->22 SKUs (`50.00 %` efectivo).
- *Hallazgo operativo del parser:* En Plaza Vea los tags publicados corresponden a medios de pago (`Promo Oh-Pay`, `TARJETA OH - PVEA`) y no a multicombo; en Tottus existen además etiquetas del tipo `"2do a 50%"` (sin la `"l"` de `"al"`) que conviene incorporar en una futura actualización de `_RE_SECOND_PCT`.

### 6.3 Corte Black Friday (`15–26 nov` vs. `27 nov`) y auditoría 30d/7d

| Cadena | % Desc. Pre-BF (15–26 nov) | % Desc. Black Friday (27 nov) | Profundidad med. Pre-BF → BF | Jevons Pre-BF | Jevons Black Friday (27 nov) | Saltos `list_price` > 15 % (7d total / 27 nov) |
|---|---:|---:|---|---:|---:|---:|
| **Plaza Vea** | <!-- cifra:bf_pre_desc_pct_plazavea=34.08 -->34.08 % | **<!-- cifra:bf_day_desc_pct_plazavea=51.44 -->51.44 %** | <!-- cifra:bf_pre_prof_med_plazavea=12.74 -->12.7 % → <!-- cifra:bf_day_prof_med_plazavea=13.06 -->13.1 % | <!-- cifra:bf_pre_jevons_plazavea=-0.52 -->-0.52 % | **<!-- cifra:bf_day_jevons_plazavea=-3.24 -->-3.24 %** | <!-- cifra:aud_saltos_7d_plazavea=42 -->42 / <!-- cifra:aud_saltos_7d_bf_plazavea=10 -->10 |
| **Tottus** | <!-- cifra:bf_pre_desc_pct_tottus=47.36 -->47.36 % | <!-- cifra:bf_day_desc_pct_tottus=44.54 -->44.54 % | <!-- cifra:bf_pre_prof_med_tottus=8.0 -->8.0 % → <!-- cifra:bf_day_prof_med_tottus=10.04 -->10.0 % | <!-- cifra:bf_pre_jevons_tottus=0.1 -->+0.10 % | **<!-- cifra:bf_day_jevons_tottus=-1.99 -->-1.99 %** | <!-- cifra:aud_saltos_7d_tottus=45 -->45 / <!-- cifra:aud_saltos_7d_bf_tottus=1 -->1 |
| **Metro** | <!-- cifra:bf_pre_desc_pct_metro=29.06 -->29.06 % | <!-- cifra:bf_day_desc_pct_metro=30.55 -->30.55 % | <!-- cifra:bf_pre_prof_med_metro=16.67 -->16.7 % → <!-- cifra:bf_day_prof_med_metro=17.96 -->18.0 % | <!-- cifra:bf_pre_jevons_metro=-0.51 -->-0.51 % | <!-- cifra:bf_day_jevons_metro=-1.14 -->-1.14 % | <!-- cifra:aud_saltos_7d_metro=184 -->184 / <!-- cifra:aud_saltos_7d_bf_metro=35 -->35 |
| **Wong** | <!-- cifra:bf_pre_desc_pct_wong=29.06 -->29.06 % | <!-- cifra:bf_day_desc_pct_wong=30.51 -->30.51 % | <!-- cifra:bf_pre_prof_med_wong=16.83 -->16.8 % → <!-- cifra:bf_day_prof_med_wong=18.65 -->18.7 % | <!-- cifra:bf_pre_jevons_wong=-0.43 -->-0.43 % | <!-- cifra:bf_day_jevons_wong=-0.98 -->-0.98 % | <!-- cifra:aud_saltos_7d_wong=236 -->236 / <!-- cifra:aud_saltos_7d_bf_wong=48 -->48 |

**Aclaración metodológica sobre `auditoria_ofertas_30d`:** La vista combina dos reglas: (a) precio de venta igual o superior a la mediana móvil de 30 días (exige `n_obs_30d >= 10` observaciones previas al día evaluado), y (b) incremento repentino de `list_price > 15 %` respecto al mínimo de los 7 días anteriores acompañado de descuento aparente (`list_price > selling_price`). Con <!-- cifra:n_capturas=10 -->10 capturas acumuladas hasta el `2026-11-27`, el máximo de observaciones previas alcanzado es `n_obs_30d =` <!-- cifra:aud_max_obs_30d=9 -->9 (`0` filas activadas por la regla 30d: <!-- cifra:aud_filas_regla_30d=0 -->`aud_filas_regla_30d = 0`), por lo que la evaluación de mediana móvil de 30 días aún requiere al menos una captura adicional para entrar en régimen. Por su parte, la regla de saltos de 7 días detectó <!-- cifra:aud_saltos_7d_total=507 -->507 casos en todo el período y <!-- cifra:aud_saltos_7d_bf=94 -->94 el día de Black Friday (`48` en Wong y `35` en Metro).

![Canasta INEI, promociones multicombo y corte Black Friday](assets/fig06_black_friday_inei_multicombo.png)

> [!TIP]
> **Visualización interactiva:** [Choque Black Friday: incidencia de descuentos vs. deflación Jevons por cadena](assets/plotly05_black_friday_campana.html) ([vista estática PNG](assets/plotly05_black_friday_campana.png)).

---

## 7. Limitaciones metodológicas y recomendaciones

1. **Sesgo de selección por GTIN y cobertura asimétrica:** aunque la identidad confirmada de Tottus subió a `71.4 %`, persisten `400` candidatos `abstencion_n3` en Tottus (`make revisar-cola RETAILER=tottus REASON=abstencion_n3`) y `3,223` `codigo_con_conflicto` (donde `912` son conflictos físicos reales de pack/contenido/envase/combo/al_peso y las nuevas reglas de `config/matching/marcas.json` ya resuelven `59` de `256` divergencias de marca, incluidas `52` de `135` que bloqueaban solo por marca).
2. **Ventana histórica de 10 capturas:** los saltos de `list_price` en 7 días ya son observables (`507` alertas), mientras que la regla de mediana móvil 30d (`n_obs_30d >= 10`) quedará operativa a partir de la captura 11+.
3. **Expansión sugerida del parser multicombo:** agregar el patrón `"2do a X%"` (sin `"l"`) en `scripts/matching/promociones.py` permitirá capturar las etiquetas adicionales detectadas en Tottus.
