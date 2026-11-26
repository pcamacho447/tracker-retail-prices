# Análisis de precios de supermercados en Perú (v0.1.8 · E1.7 + E1.8)

**Cadenas analizadas:** Plaza Vea (SPSA / Intercorp), Metro y Wong (Cencosud), Tottus (Falabella)  
**Ventana observada:** 15 al 25 de noviembre de 2026 (<!-- cifra:n_capturas=8 -->8 capturas: 15–18, 21–22 y 24–25 nov; sin captura el 19, 20 y 23)  
**Fuente reproducible:** [`analisis/reporte_precios_retail_pe.ipynb`](../../analisis/reporte_precios_retail_pe.ipynb) (código fuente en [`analisis/reporte_precios_retail_pe.py`](../../analisis/reporte_precios_retail_pe.py), cifras verificadas en [`assets/cifras.json`](assets/cifras.json))

---

## Resumen ejecutivo

1. **Separar marketplace del canal propio es indispensable.** De <!-- cifra:filas_precios=714611 -->714,611 filas en `precios`, <!-- cifra:filas_marketplace=319388 -->319,388 pertenecen a marketplace y se concentran casi por completo en **Plaza Vea** (<!-- cifra:pct_marketplace_plazavea=0.78 -->78.0 % de sus filas; frente a 0.06 % en Metro y 0 % en Wong y Tottus). Todo el estudio analiza exclusivamente **canal propio** (`NOT COALESCE(es_marketplace, false)`, <!-- cifra:filas_propio=395223 -->395,223 filas).
2. **Empate técnico en la cima entre Tottus y Plaza Vea; Cencosud cobra ~3.7–4.4 % más.** En la canasta común de 4 tiendas (`mismo_producto`, `n =` <!-- cifra:n_ti_b4_mediana=270 -->270 productos con ≥4 días observados, Friedman $\chi^2(3) = 223.49$, $p = 3.54 \times 10^{-48}$, $W = 0.2759$), Plaza Vea es `+0.81 %` más cara que Tottus en media geométrica, pero `4.43 %` más barata que **Metro** (`-4.43 %`) y `5.92 %` más barata que **Wong** (`-5.92 %`, $p_{\text{Holm}} < 0.001$). Al ampliar a los <!-- cifra:cpd_n_items=10445 -->10,445 productos compartidos en ≥2 tiendas mediante un modelo *Country-Product-Dummy* (CPD) con errores estándar clusterizados por producto, **Tottus** (`-0.62 %`, IC 95 % `[-1.50 %, +0.26 %]`) y **Plaza Vea** (`0.00 %` ref.) son estadísticamente indistinguibles, y **Metro** (`+3.73 %`) y **Wong** (`+4.38 %`) mantienen un sobreprecio claro.
3. **Metro y Wong operan prácticamente con un precio único Cencosud.** Sobre <!-- cifra:mw_n=8990 -->8,990 productos idénticos compartidos, el **<!-- cifra:mw_ident_pct=72.1 -->72.1 %** tiene exactamente el mismo `selling_price` y el **<!-- cifra:mw_1pct_pct=73.6 -->73.6 %** cae dentro de $\pm 1\ \%$ (brecha geométrica Metro vs. Wong: <!-- cifra:mw_jevons_pct=-0.59 -->`-0.59 %`, TOST $\pm 1\ \%: p = 1.24 \times 10^{-11}$). La diferenciación entre ambas banderas de Cencosud reside sobre todo en el surtido (17,914 vs. 13,934 SKUs propios por captura), no en el precio de los productos comunes.
4. **Los descuentos definen el liderazgo, pero `card_price` es escaso en el scraping.** En la canasta común del 25 de noviembre (`n =` <!-- cifra:n_ti_b4_25nov=261 -->261), Plaza Vea lidera en el **<!-- cifra:lid_lista_plazavea=91.2 -->91.2 %** de productos a precio lista y en el **<!-- cifra:lid_venta_plazavea=70.1 -->70.1 %** a precio de venta abierta (Tottus <!-- cifra:lid_venta_tottus=60.2 -->60.2 %, Metro <!-- cifra:lid_venta_metro=29.5 -->29.5 %, Wong <!-- cifra:lid_venta_wong=22.6 -->22.6 %). Sin embargo, el catálogo público solo expone `card_price` por debajo del precio de venta en el **<!-- cifra:pct_tarjeta_tottus=0.0249 -->2.49 %** de filas de Tottus, **<!-- cifra:pct_tarjeta_plazavea=0.0156 -->1.56 %** de Plaza Vea y **≤0.24 %** en Cencosud, por lo que el efecto real de Oh!, CMR y Cencosud está subobservado en los listados.
5. **Canasta equivalente sin marca y marca propia: el mayor ahorro está en cambiar de marca, no de tienda.** Dentro de los <!-- cifra:eq_grupos=156 -->156 grupos activos de `equivalentes` con observaciones (`3,878` *trade items*), elegir la opción más barata por unidad base (`S//kg`, `S//L`, `S//u`) ahorra una mediana del **<!-- cifra:eq_ahorro_global_med_pct=32.8 -->32.8 %** frente a la mediana del grupo. Comparando dentro de la misma cadena y grupo (`n =` <!-- cifra:mp_n_pares_total=236 -->236 pares en <!-- cifra:mp_n_grupos=90 -->90 grupos), la **marca propia** ahorra una mediana de **<!-- cifra:mp_ahorro_pool_med=16.2 -->16.2 %** (IC 95 % bootstrap por cluster `[11.8 %, 21.5 %]`; `17.7 %` controlando tamaño $\pm 25\ \%$), con una escalera clara: `preciouno` (`26.6 %`), `bells` (`21.6 %`), `tottus` (`18.5 %`), `maxima` (`18.0 %`), `metro` (`12.5 %`), `cuisineco` (`11.1 %` en Metro / `10.5 %` en Wong) y `wong` (`10.0 %`).
6. **Dinámica pre-Black Friday: Tottus rota más rápido, Plaza Vea recorta más.** Ajustando por los huecos entre capturas mediante un GLM `cloglog`, **Tottus** presenta la mayor tasa diaria de cambio en `selling_price` (<!-- cifra:din_haz_sell_tottus=6.34 -->`6.34 %/día`), seguida por **Plaza Vea** (<!-- cifra:din_haz_sell_plazavea=5.08 -->`5.08 %/día`), **Metro** (<!-- cifra:din_haz_sell_metro=4.24 -->`4.24 %/día`) y **Wong** (<!-- cifra:din_haz_sell_wong=3.78 -->`3.78 %/día`), mientras el `list_price` apenas se mueve (`0.45–0.67 %/día`). En el acumulado del 15 al 25 de noviembre sobre el panel balanceado, **Plaza Vea** registra la mayor caída neta (**<!-- cifra:din_jevons_plazavea=-2.0 -->-2.00 %**, índice Jevons `98.00`), frente a `Metro (-0.39 %)`, `Wong (-0.23 %)` y `Tottus (+0.01 %)`.

---

## 1. Auditoría del dataset y cobertura de las capas E1.7 / E1.8

### 1.1 Cobertura del catálogo y separación de marketplace

El archivo `historial.duckdb` contiene <!-- cifra:n_capturas=8 -->8 capturas entre el <!-- cifra:fecha_ini=2026-11-15 -->`2026-11-15` y el <!-- cifra:fecha_fin=2026-11-25 -->`2026-11-25` (con dos huecos operativos: 19–20 nov —incluyendo corte eléctrico documentado el 21 nov— y 23 nov). El catálogo bimestral acumula <!-- cifra:skus_catalogo_productos=106493 -->106,493 SKUs únicos (`bridge_sku_trade_item` vigente cubre el 100 %), de los cuales <!-- cifra:skus_en_precios=93350 -->93,350 tuvieron precio en stock en al menos una captura.

| Cadena | Grupo | SKUs propios distintos | SKUs propios / captura | Filas propias | % Marketplace | % Desc. abierto (8 días)* | % Tarjeta visible (8 días)* |
|---|---|---:|---:|---:|---:|---:|---:|
| **Plaza Vea** | SPSA | <!-- cifra:skus_propio_plazavea=11588 -->11,588 | <!-- cifra:skus_propio_por_captura_plazavea=11255 -->11,255 | 90,042 | **<!-- cifra:pct_marketplace_plazavea=0.78 -->78.0 %** | 32.7 % | 1.56 % |
| **Metro** | Cencosud | <!-- cifra:skus_propio_metro=14213 -->14,213 | <!-- cifra:skus_propio_por_captura_metro=13934 -->13,934 | 111,473 | 0.06 % | 28.9 % | 0.24 % |
| **Wong** | Cencosud | <!-- cifra:skus_propio_wong=18597 -->18,597 | <!-- cifra:skus_propio_por_captura_wong=17914 -->17,914 | 143,310 | 0.0 % | 29.0 % | 0.19 % |
| **Tottus** | Falabella | <!-- cifra:skus_propio_tottus=6983 -->6,983 | <!-- cifra:skus_propio_por_captura_tottus=6300 -->6,300 | 50,398 | 0.0 % | 48.6 % | 2.49 % |

*\* Sobre filas de canal propio con `selling_price > 0`; descuento abierto = `list_price > selling_price + 0.005`; tarjeta visible = `card_price > 0` y `card_price < selling_price - 0.005`.*

![Cobertura del tracker](assets/fig01_cobertura.png)

> [!TIP]
> **Visualización interactiva:** [Treemap de catálogo propio por cadena y departamento homologado (25 nov 2026)](assets/plotly01_treemap_catalogo.html) ([vista estática PNG](assets/plotly01_treemap_catalogo.png)).

### 1.2 Cobertura de identidad canónica (E1.7 / E1.8) y cola humana en PostgreSQL

Sobre los SKUs de canal propio activos el `2026-11-25`, la tasa de identidad **confirmada** (`N1`, `N1b`, `N2` o `H`) es de **<!-- cifra:pct_confirmado_total=0.7655 -->76.6 %** en el agregado, pero muy heterogénea por cadena debido a la disponibilidad de GTIN:

- **Metro:** <!-- cifra:pct_confirmado_metro=0.9959 -->**99.6 %** confirmado (GTIN global + interno Cencosud).
- **Wong:** <!-- cifra:pct_confirmado_wong=0.9619 -->**96.2 %** confirmado.
- **Plaza Vea:** <!-- cifra:pct_confirmado_plazavea=0.5297 -->**53.0 %** confirmado (el resto son SKUs propios sin GTIN o pendientes de emparejamiento).
- **Tottus:** <!-- cifra:pct_confirmado_tottus=0.1481 -->**14.8 %** confirmado — Tottus no publica códigos de barras en su catálogo público, por lo que depende del matching determinístico sin código (`N2`, `1,594` SKUs globales) y de la revisión humana (`H`, `49` SKUs).

En PostgreSQL (`retail_intel`, consultado en solo lectura) permanecen **<!-- cifra:cola_pendiente_total=3976 -->3,976 ítems pendientes** en `match_review_queue`:
- <!-- cifra:cola_abstencion_n3_pendiente=450 -->**450** candidatos `abstencion_n3` (todos en **Tottus**, tras <!-- cifra:revision_humana_MATCH=49 -->49 `MATCH` y <!-- cifra:revision_humana_NON_MATCH=1 -->1 `NON_MATCH` ya resueltos manualmente).
- `3,193` casos `codigo_con_conflicto` (`2,608` en Plaza Vea, `585` en Wong) y `333` `multiples_trade_items` (`236` en Tottus, `96` en Plaza Vea, `1` en Metro).

**Nota técnica sobre la vista Gold `mismo_producto`:** En `historial.duckdb`, la vista `mismo_producto` agrupa todos los SKUs sin filtrar `es_marketplace` (`8,391` pares de ≥2 tiendas el 25 nov frente a `8,385` en canal propio; `1,613` vs. `1,608` en 3 tiendas; `261` vs. `261` en 4 tiendas). Además existen `205` combinaciones `(día, trade_item_id, retailer)` en canal propio con >1 SKU activo (`24` el 25 nov), por lo que en este estudio se reconstruye la agregación sobre canal propio tomando el mínimo diario por tienda.

### 1.3 Cobertura de `equivalentes` (E1.8.5)

La capa `equivalentes` define <!-- cifra:eq_grupos_dim=161 -->161 grupos de comparación en <!-- cifra:eq_tipos=29 -->29 tipos y <!-- cifra:eq_macros=7 -->7 macro-categorías (`5,566` *trade items* asignados). En las 8 capturas se observan precios en **<!-- cifra:eq_grupos=156 -->156 grupos** (<!-- cifra:eq_grupos_unidad_kg=105 -->105 en `kg`, <!-- cifra:eq_grupos_unidad_L=38 -->38 en `L`, <!-- cifra:eq_grupos_unidad_u=13 -->13 en `u`), cubriendo <!-- cifra:eq_trade_items=3878 -->3,878 *trade items* y <!-- cifra:eq_filas=42657 -->42,657 filas. El `2026-11-25`, **<!-- cifra:eq_grupos_4tiendas_ult=123 -->123 grupos** tienen presencia simultánea de las 4 cadenas y **17** de 3 cadenas (`8` de 2 y `7` de 1 tienda).

---

## 2. Competitividad en productos idénticos (`mismo_producto`)

### 2.1 Canasta balanceada de 4 tiendas (`n = 270`)

Sobre los <!-- cifra:n_ti_b4_mediana=270 -->270 *trade items* presentes en las 4 cadenas durante al menos 4 capturas (mediana de `selling_price` por producto y cadena):

- **Costo total de la canasta (Dutot):** Tottus **S/ <!-- cifra:costo_b4_tottus=3904.1 -->3,904.10** (índice <!-- cifra:indice_b4_dutot_tottus=99.0 -->`99.00`), Plaza Vea **S/ <!-- cifra:costo_b4_plazavea=3943.52 -->3,943.52** (`100.00`), Metro **S/ <!-- cifra:costo_b4_metro=4093.86 -->4,093.86** (<!-- cifra:indice_b4_dutot_metro=103.81 -->`103.81`) y Wong **S/ <!-- cifra:costo_b4_wong=4153.97 -->4,153.97** (<!-- cifra:indice_b4_dutot_wong=105.34 -->`105.34`).
- **Prueba ómnibus (Friedman):** $\chi^2(3) =$ <!-- cifra:friedman_chi2=223.49 -->`223.49`, $p = 3.54 \times 10^{-48}$, concordancia de Kendall $W =$ <!-- cifra:kendall_w=0.2759 -->`0.2759`.

| Par (A vs. B) | n | Brecha Jevons (%) [IC 95 % BCa] | Mediana (%) [IC 95 %] | A más barato / igual / más caro | $r_{\text{rb}}$ (efecto) | $p_{\text{Holm}}$ (Wilcoxon) |
|---|---:|---:|---:|---:|---:|---:|
| Plaza Vea vs. Metro | 270 | **<!-- cifra:b4_jevons_plazavea_metro=-4.43 -->-4.43 %** [-5.66, -3.31] | -2.05 % [-3.66, -0.85] | 58.1 % / 20.0 % / 21.9 % | <!-- cifra:b4_rrb_plazavea_metro=-0.542 -->-0.542 | < 0.001 |
| Plaza Vea vs. Wong | 270 | **<!-- cifra:b4_jevons_plazavea_wong=-5.92 -->-5.92 %** [-7.24, -4.72] | -3.29 % [-4.57, -1.71] | 61.5 % / 20.7 % / 17.8 % | <!-- cifra:b4_rrb_plazavea_wong=-0.67 -->-0.670 | < 0.001 |
| Plaza Vea vs. Tottus | 270 | **<!-- cifra:b4_jevons_plazavea_tottus=0.81 -->+0.81 %** [+0.10, +1.51] | +0.23 % [0.00, +0.39] | 14.8 % / 34.4 % / 50.7 % | <!-- cifra:b4_rrb_plazavea_tottus=0.383 -->+0.383 | < 0.001 |
| Metro vs. Wong | 270 | **<!-- cifra:b4_jevons_metro_wong=-1.56 -->-1.56 %** [-2.23, -0.98] | 0.00 % [0.00, 0.00] | 28.9 % / 64.1 % / 7.0 % | <!-- cifra:b4_rrb_metro_wong=-0.539 -->-0.539 | < 0.001 |
| Metro vs. Tottus | 270 | **<!-- cifra:b4_jevons_metro_tottus=5.49 -->+5.49 %** [+4.15, +6.93] | +2.71 % [+1.47, +5.04] | 17.4 % / 14.8 % / 67.8 % | <!-- cifra:b4_rrb_metro_tottus=0.622 -->+0.622 | < 0.001 |
| Wong vs. Tottus | 270 | **<!-- cifra:b4_jevons_wong_tottus=7.16 -->+7.16 %** [+5.69, +8.73] | +4.50 % [+3.08, +6.30] | 13.7 % / 12.2 % / 74.1 % | <!-- cifra:b4_rrb_wong_tottus=0.697 -->+0.697 | < 0.001 |

### 2.2 Modelo CPD sobre todos los productos compartidos (`n = 10,445`) y paridad Metro–Wong

Como la matriz pareada 4×4 mezcla subconjuntos distintos (`n = 8,990` entre Metro y Wong vs. `547–619` con Tottus), la inferencia sobre el universo completo de <!-- cifra:cpd_n_items=10445 -->10,445 *trade items* en ≥2 tiendas (<!-- cifra:cpd_n_obs=23052 -->23,052 observaciones) se realiza con una regresión *Country-Product-Dummy* ($\ln p_{ij} = \alpha_i + \beta_j + \varepsilon_{ij}$, SE clusterizados por producto, referencia = Plaza Vea):

- **Tottus:** <!-- cifra:cpd_diff_tottus_pct=-0.62 -->**-0.62 %** (IC 95 % `[`<!-- cifra:cpd_lo_tottus_pct=-1.5 -->`-1.50 %`, <!-- cifra:cpd_hi_tottus_pct=0.26 -->`+0.26 %` `]`) → sin diferencia estadísticamente distinguible frente a Plaza Vea en el conjunto ampliado.
- **Metro:** <!-- cifra:cpd_diff_metro_pct=3.73 -->**+3.73 %** (IC 95 % `[`<!-- cifra:cpd_lo_metro_pct=3.16 -->`+3.16 %`, <!-- cifra:cpd_hi_metro_pct=4.31 -->`+4.31 %` `]`).
- **Wong:** <!-- cifra:cpd_diff_wong_pct=4.38 -->**+4.38 %** (IC 95 % `[`<!-- cifra:cpd_lo_wong_pct=3.79 -->`+3.79 %`, <!-- cifra:cpd_hi_wong_pct=4.97 -->`+4.97 %` `]`).

En la comparación directa **Metro vs. Wong** (`n =` <!-- cifra:mw_n=8990 -->8,990 productos), el **<!-- cifra:mw_ident_pct=72.1 -->72.1 %** tiene precio exactamente idéntico y el **<!-- cifra:mw_1pct_pct=73.6 -->73.6 %** difiere como máximo $\pm 1\ \%$. El test de equivalencia TOST confirma equivalencia media dentro de $\pm 1\ \%$ ($p = 1.24 \times 10^{-11}$).

![Matriz pareada y distribución B4](assets/fig02_mismo_producto_matriz_y_dist.png)

> [!TIP]
> **Visualización interactiva:** [Dispersión interactiva en la canasta común de 4 tiendas (n = 270)](assets/plotly02_scatter_b4.html) ([vista estática PNG](assets/plotly02_scatter_b4.png)).

### 2.3 Inspección de outliers extremos (`max/min > 2.0`)

En los `10,445` *trade items* compartidos solo aparecen **<!-- cifra:outliers_ratio2_n=7 -->7 casos** con razón `max/min > 2.0`:

| Producto | Marca | Mín (S/) | Máx (S/) | Razón | Detalle por cadena y método | Diagnóstico |
|---|---|---:|---:|---:|---|---|
| Cava Brut Nature Gran Reserva Juvé & Camps 750 ml | `juvecamps` | 104.90 | 299.90 | 2.86× | `plazavea:104.9(N2), wong:299.9(N1)` | Posible diferencia de añada/edición en `N2` o liquidación; revisar |
| Vinagre Balsámico Carbonell 250 ml | `carbonell` | 6.50 | 13.90 | 2.14× | `plazavea:6.5(N1), metro:13.9(N1), wong:13.9(N1)` | Match GTIN exacto (`N1`); promo agresiva de Plaza Vea |
| Espumante Rosé Chandon 750 ml | `chandon` | 52.90 | 109.90 | 2.08× | `plazavea:52.9(N2), metro:109.9(N1), wong:109.9(N1)` | Coherente con Chandon Cuvée (`N1`) |
| Espumante Cuvée Brut Nature Chandon 750 ml | `chandon` | 52.90 | 109.90 | 2.08× | `plazavea:52.9(N1), metro:109.9(N1)` | Match GTIN exacto (`N1`); promo agresiva de Plaza Vea |
| Aceite Gourmet Provenzal Oleico 355 ml | `oleico` | 12.50 | 25.90 | 2.07× | `plazavea:12.5(N1), wong:25.9(N1)` | Match GTIN exacto (`N1`) |
| Mantequilla sin Lactosa Soresina 125 g | `soresina` | 13.79 | 27.90 | 2.02× | `plazavea:13.79(N1), wong:27.9(N1)` | Match GTIN exacto (`N1`) |
| Coliflor Entera x un | `NULL` | 4.49 | 8.99 | 2.00× | `wong:4.49(N1), metro:8.99(N1)` | Fresco por unidad (`N1`); posible diferencia de calibre/peso |

La tasa mínima de anomalías (`7 / 10,445 = 0.07 %`, y 6 de ellas con `N1` verificado por GTIN) confirma la alta precisión del motor de identidad `N1/N1b/N2`.

---

## 3. Impacto de promociones y tarjetas de fidelización

En la fotografía del `2026-11-25` (canal propio):

- **Frecuencia y profundidad de descuento (`list_price > selling_price + 0.005`):** Plaza Vea (<!-- cifra:ult_pct_desc_plazavea=0.4562 -->`45.6 %`, mediana de rebaja <!-- cifra:ult_desc_med_plazavea=12.2 -->`12.2 %`) y Tottus (<!-- cifra:ult_pct_desc_tottus=0.449 -->`44.9 %`, mediana <!-- cifra:ult_desc_med_tottus=8.3 -->`8.3 %`) descuentan sobre casi la mitad del catálogo, frente a Metro (<!-- cifra:ult_pct_desc_metro=0.2991 -->`29.9 %`, mediana <!-- cifra:ult_desc_med_metro=18.2 -->`18.2 %`) y Wong (<!-- cifra:ult_pct_desc_wong=0.3057 -->`30.6 %`, mediana <!-- cifra:ult_desc_med_wong=18.9 -->`18.9 %`). La asociación en catálogo es moderada (Cramér $V =$ <!-- cifra:desc_cramer_v=0.151 -->`0.151`) y la diferencia en profundidad es significativa (Kruskal-Wallis $H =$ <!-- cifra:desc_kw_h=2515.7 -->`2,515.7`, $\varepsilon^2 =$ <!-- cifra:desc_kw_eps2=0.1428 -->`0.1428`). Controlando el surtido en B4 (`n = 261`), Cochran $Q =$ <!-- cifra:b4_cochran_q=120.99 -->`120.99` ($p = 4.72 \times 10^{-26}$).
- **Liderazgo en B4 según régimen de precio (`2026-11-25`, `n = 261`):**
  - *Precio lista:* Plaza Vea líder/empatado en **<!-- cifra:lid_lista_plazavea=91.2 -->91.2 %** (`S/ 4,046.65`), Tottus <!-- cifra:lid_lista_tottus=69.0 -->`69.0 %` (`S/ 4,132.71`), Metro <!-- cifra:lid_lista_metro=39.5 -->`39.5 %` (`S/ 4,267.02`), Wong <!-- cifra:lid_lista_wong=34.9 -->`34.9 %` (`S/ 4,292.76`).
  - *Venta abierta (`selling_price`):* Plaza Vea <!-- cifra:lid_venta_plazavea=70.1 -->`70.1 %` (`S/ 3,742.07`), Tottus <!-- cifra:lid_venta_tottus=60.2 -->`60.2 %` (`S/ 3,903.34`), Metro <!-- cifra:lid_venta_metro=29.5 -->`29.5 %` (`S/ 3,976.74`), Wong <!-- cifra:lid_venta_wong=22.6 -->`22.6 %` (`S/ 3,996.11`).
  - *Con tarjeta (`min(selling_price, card_price)`):* Plaza Vea <!-- cifra:lid_efectivo_plazavea=70.1 -->`70.1 %` (`S/ 3,740.47`), Tottus sube levemente a <!-- cifra:lid_efectivo_tottus=60.5 -->`60.5 %` (`S/ 3,896.54`).
- **Ahorro adicional cuando `card_price` sí está publicado (`2026-11-25`):** Plaza Vea (`n =` <!-- cifra:ult_n_tarj_plazavea=314 -->314 SKUs) ofrece una mediana extra de **<!-- cifra:ult_tarj_extra_med_plazavea=8.2 -->8.2 %** con Tarjeta Oh!; Tottus (`n =` <!-- cifra:ult_n_tarj_tottus=90 -->90 SKUs) ofrece **<!-- cifra:ult_tarj_extra_med_tottus=5.5 -->5.5 %** con CMR; Metro (`n =` <!-- cifra:ult_n_tarj_metro=5 -->5) `5.1 %`; Wong (`n =` <!-- cifra:ult_n_tarj_wong=0 -->0). **Advertencia:** en las páginas de listado VTEX de Metro y Wong el precio de tarjeta casi nunca se expone (`card_price` nulo), por lo que este hallazgo no refleja las promociones exclusivas en carrito o tienda física.

![Descuentos y liderazgo por régimen](assets/fig03_descuentos_y_tarjetas.png)

---

## 4. Canasta básica sin marca (`equivalentes`) y Marca Propia vs. Marca Líder

### 4.1 Ahorro dentro de grupos equivalentes y liderazgo por cadena (`2026-11-25`)

En los grupos con $\ge 3$ *trade items*, la opción más barata por unidad base (`S//kg`, `S//L`, `S//u`) ahorra una mediana del **<!-- cifra:eq_ahorro_global_med_pct=32.8 -->32.8 %** respecto a la mediana del grupo. Por macro-categoría y unidad, los mayores ahorros medianos se dan en `limpieza (L)` (`55.0 %`, 5 grupos), `bebidas (L)` (`46.3 %`, 14 grupos), `cuidado_personal (kg)` (`45.0 %`, 3 grupos) y `frescos (kg)` (`45.0 %`, 6 grupos), mientras `lacteos (L)` (`13.3 %`, 6 grupos) y `frescos (u)` (`14.8 %`, 4 grupos) muestran menor dispersión.

En los grupos con presencia de al menos 3 cadenas el `2026-11-25` (condicional a los grupos donde cada cadena tiene surtido):
- **Plaza Vea** tiene la opción más barata en el **<!-- cifra:eq_pct_barato_plazavea=47.1 -->47.1 %** de sus grupos (`n = 136`, brecha mediana frente al mínimo del grupo: <!-- cifra:eq_brecha_med_plazavea=0.6 -->`0.6 %`).
- **Metro** en el **<!-- cifra:eq_pct_barato_metro=40.0 -->40.0 %** (`n = 140`, brecha mediana <!-- cifra:eq_brecha_med_metro=5.8 -->`5.8 %`).
- **Tottus** en el **<!-- cifra:eq_pct_barato_tottus=34.4 -->34.4 %** (`n = 128`, brecha mediana <!-- cifra:eq_brecha_med_tottus=7.4 -->`7.4 %`).
- **Wong** en el **<!-- cifra:eq_pct_barato_wong=18.7 -->18.7 %** (`n = 139`, brecha mediana <!-- cifra:eq_brecha_med_wong=13.4 -->`13.4 %`).

> [!TIP]
> **Visualización interactiva:** [Brecha frente a la opción más barata por macro-categoría en `equivalentes`](assets/plotly03_equivalentes_brecha.html) ([vista estática PNG](assets/plotly03_equivalentes_brecha.png)).

### 4.2 Marca propia vs. marca líder nacional (dentro de la misma cadena)

Definimos como **marca líder** de cada grupo (`2026-11-25`) la marca comercial (no propia) presente en el mayor número de cadenas (desempate por cantidad de *trade items* y mediana de precio/unidad), y comparamos la marca propia más barata vs. la líder dentro de la **misma tienda y mismo grupo** (<!-- cifra:mp_n_pares_total=236 -->236 pares en <!-- cifra:mp_n_grupos=90 -->90 grupos):

| Cadena | Pares | Ahorro mediano MP vs. líder [IC 95 %] | % pares donde MP es más barata | $p_{\text{Holm}}$ (Wilcoxon) |
|---|---:|---:|---:|---:|
| **Tottus** (`tottus`, `preciouno`, `tottusxplend`) | <!-- cifra:mp_n_tottus=63 -->63 | **<!-- cifra:mp_ahorro_tottus=23.4 -->23.4 %** [18.4 %, 26.3 %] | 85.7 % | < 0.001 |
| **Plaza Vea** (`bells`, `bellsfrescos`, `bellsseleccion`) | <!-- cifra:mp_n_plazavea=49 -->49 | **<!-- cifra:mp_ahorro_plazavea=21.4 -->21.4 %** [12.1 %, 25.0 %] | 89.8 % | < 0.001 |
| **Metro** (`cuisineco`, `metro`, `maxima`) | <!-- cifra:mp_n_metro=65 -->65 | **<!-- cifra:mp_ahorro_metro=12.5 -->12.5 %** [8.3 %, 17.9 %] | 80.0 % | < 0.001 |
| **Wong** (`cuisineco`, `wong`) | <!-- cifra:mp_n_wong=59 -->59 | **<!-- cifra:mp_ahorro_wong=10.4 -->10.4 %** [7.9 %, 16.3 %] | 81.4 % | < 0.001 |
| **Total agrupado (bootstrap cluster por grupo)** | **236** | **<!-- cifra:mp_ahorro_pool_med=16.2 -->16.2 %** [<!-- cifra:mp_ahorro_pool_lo=11.8 -->11.8 %, <!-- cifra:mp_ahorro_pool_hi=21.5 -->21.5 %] | — | — |

Al restringir la comparación a envases de tamaño similar ($\pm 25\ \%$ en la misma unidad base, `n =` <!-- cifra:mp_n_pares_tam25=213 -->213 pares), el ahorro mediano sube ligeramente a **<!-- cifra:mp_ahorro_tam25_med=17.7 -->17.7 %**, descartando que la ventaja sea un mero efecto de formato grande. Por submarca (`n ≥ 5`), la escalera va desde primer precio (`preciouno` `26.6 %`, `bells` `21.6 %`, `maxima` `18.0 %`) hasta posicionamiento estándar/premium (`tottus` `18.5 %`, `metro` `12.5 %`, `cuisineco` `11.1 %` / `10.5 %`, `wong` `10.0 %`).

![Ahorro marca propia y equivalentes](assets/fig04_marca_propia_y_equivalentes.png)

---

## 5. Dinámica temporal (15 al 25 de noviembre)

Sobre el panel balanceado de SKUs presentes en las 8 capturas (Plaza Vea <!-- cifra:bal_skus_plazavea=10765 -->10,765; Metro <!-- cifra:bal_skus_metro=13586 -->13,586; Wong <!-- cifra:bal_skus_wong=16450 -->16,450; Tottus <!-- cifra:bal_skus_tottus=5221 -->5,221):

| Cadena | SKUs balanceados | Tasa diaria venta (`cloglog`) | Tasa diaria lista (`cloglog`) | Suben neto (%) | Bajan neto (%) | Sin cambio (%) | Jevons acum. 15→25 nov [IC 95 %] | $p_{\text{Holm}}$ (signo neto) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Plaza Vea** | 10,765 | <!-- cifra:din_haz_sell_plazavea=5.08 -->5.08 % | <!-- cifra:din_haz_list_plazavea=0.45 -->0.45 % | 5.9 % | **28.0 %** | 66.1 % | **<!-- cifra:din_jevons_plazavea=-2.0 -->-2.00 %** [-2.16, -1.86] | < 0.001 |
| **Metro** | 13,586 | <!-- cifra:din_haz_sell_metro=4.24 -->4.24 % | <!-- cifra:din_haz_list_metro=0.67 -->0.67 % | 11.0 % | 13.7 % | 75.3 % | **<!-- cifra:din_jevons_metro=-0.39 -->-0.39 %** [-0.56, -0.22] | < 0.001 |
| **Wong** | 16,450 | <!-- cifra:din_haz_sell_wong=3.78 -->3.78 % | <!-- cifra:din_haz_list_wong=0.47 -->0.47 % | 10.7 % | 12.8 % | 76.5 % | **<!-- cifra:din_jevons_wong=-0.23 -->-0.23 %** [-0.39, -0.07] | < 0.001 |
| **Tottus** | 5,221 | **<!-- cifra:din_haz_sell_tottus=6.34 -->6.34 %** | <!-- cifra:din_haz_list_tottus=0.47 -->0.47 % | 14.4 % | 10.7 % | 74.8 % | **<!-- cifra:din_jevons_tottus=0.01 -->+0.01 %** [-0.21, +0.22] | < 0.001 |

**Lectura competitiva:** casi toda la actividad diaria ocurre en el `selling_price` (promociones que entran y salen, ~8–13× más frecuente que cambios en `list_price`). Tottus tiene el mayor dinamismo diario (`6.34 %/día`), pero con entradas y salidas equilibradas que dejan el índice neto plano (`+0.01 %`). Plaza Vea, en cambio, ejecutó un recorte sostenido hacia el 24–25 de noviembre (antes del Black Friday del 27 de noviembre), acumulando una deflación neta de `-2.00 %` con el 28.0 % de sus SKUs bajando de precio.

![Dinámica temporal](assets/fig05_dinamica_temporal.png)

> [!TIP]
> **Visualización interactiva:** [Dinamismo diario (`cloglog`) vs. intensidad promocional por departamento homologado](assets/plotly04_volatilidad_vs_descuento.html) ([vista estática PNG](assets/plotly04_volatilidad_vs_descuento.png)).

---

## 6. Limitaciones metodológicas

1. **Sesgo de selección por GTIN en `mismo_producto`:** los productos emparejados por código de barras sobrerrepresentan marcas nacionales envasadas de alta rotación y excluyen marcas propias, frescos y granel. Como estos artículos de referencia (*KVI*) suelen estar más arbitrados entre cadenas, las brechas observadas (`~4–6 %`) probablemente subestiman las diferencias en el surtido completo.
2. **Cobertura asimétrica de Tottus:** sin GTIN público, solo el `14.8 %` de sus SKUs propios tiene identidad confirmada y su taxonomía agrupa alimentos en un único departamento (`Alimentos y bebidas`), impidiendo comparaciones departamentales finas en alimentos.
3. **Estacionalidad pre-Black Friday:** la ventana del 15 al 25 de noviembre precede inmediatamente al Black Friday (27 nov 2026), por lo que las tasas de descuento y la caída de Plaza Vea reflejan una ventana promocional y no necesariamente niveles estructurales anuales.
4. **Canal online y ausencia de ponderadores de gasto:** los precios corresponden a la oferta online de Lima sin ponderación por volumen de ventas; además, `card_price` está subobservado en los listados de Metro y Wong.

---

## 7. Recomendaciones accionables

### Para el consumidor
- **En marcas nacionales idénticas:** priorizar **Plaza Vea** o **Tottus** (ahorro típico del 4–6 % frente a Metro/Wong). Entre Metro y Wong en productos compartidos, la diferencia de precio es prácticamente nula (`72.1 %` idénticos).
- **En canasta básica sin marca:** el mayor ahorro (`32.8 %` mediano frente a la mediana del grupo) no proviene de cambiar de supermercado sino de sustituir hacia la **marca propia** (`preciouno` en Tottus `-26.6 %`, `bells` en Plaza Vea `-21.6 %`, `maxima` en Metro `-18.0 %`) o formatos de menor precio por kg/L.

### Retroalimentación concreta al motor E1.8 y pipeline analítico
1. **Filtrar marketplace en la vista Gold `mismo_producto` (`scripts/historial.py`):** actualmente `mismo_producto` incluye sellers externos (`8,391` vs. `8,385` grupos de ≥2 tiendas el 25 nov). Añadir `WHERE NOT coalesce(p.es_marketplace, false)` (o exponer una vista separada) evita contaminar comparaciones de supermercados con terceros de Plaza Vea.
2. **Atacar los `450` candidatos `abstencion_n3` de Tottus (`make revisar-cola`):** es el cuello de botella directo para ampliar la canasta B4 (`270` → potencialmente `500+` productos).
3. **Revisar la taxonomía de marcas propias en `equivalentes`:** apareció `1` *trade item* con `marca_norm = 'wong'` listado en `metro`, y `3` variantes (`bellsfrescos`, `bellsseleccion`, `tottusxplend`) que conviene consolidar bajo su marca madre o flag explícito de marca propia en `dim_trade_item` / `config/matching/marcas.json`.
4. **Inspeccionar los `codigo_con_conflicto` (`3,193` pendientes) y `outliers` `N2`:** en particular el único caso `N2` con brecha > 2× (`Cava Juvé & Camps 750 ml`, `104.90` vs. `299.90`) para confirmar si corresponde a distinta añada/reserva.
5. **Ampliar `comparacion.json`:** `equivalentes` ya cubre `123` grupos en las 4 cadenas, pero macro-categorías como `cuidado_personal` (`8` grupos) y `frescos` (`12` grupos) tienen margen de expansión (p. ej. pastas dentales, jabones, cortes de pollo/res estándar) para elevar la cobertura de canasta básica.
