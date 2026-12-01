# Predicción de Caídas de Precio a 7 Días ("Buy Now vs. Wait") — Evaluación

> [!WARNING] **PROVISIONAL_SHORT_HISTORY** — Historia corta (13 días). `production_ready = false`. Resultados provisionales hasta alcanzar >= 30 días y >= 3 folds walk-forward.

## Resumen Ejecutivo

- **Régimen temporal:** `BOOTSTRAP` (`production_ready=false`)
- **Mejor modelo (selección interna):** `xgboost` | **Mejor GBDT:** `xgboost`
- **Target:** caída >= `10%` en `H=7` días calendario (`price_basis=selling_price`)
- **Holdout:** `2026-11-24` | **Filas etiquetadas totales:** `345,912` (tasa positiva `7.59%`, stockouts `1,199`)

## Comparativa de Modelos en Holdout

| Modelo | PR-AUC | P@Top1% | P@Top5% | P@Top10% | Brier | ECE | Umbral | Wait Rate | Ahorro Neto % | Ahorro Neto (S/) | Capture Ratio |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `heuristic_baseline` | 0.1221 | 0.3651 | 0.1638 | 0.1283 | 0.0627 | 0.0497 | 0.05 | 100.00% | -0.758% | -19020.62 | -44.6% |
| `catboost` | 0.1616 | 0.4503 | 0.2498 | 0.1749 | 0.1659 | 0.2617 | 0.15 | 73.06% | -0.040% | -7888.89 | -2.4% |
| `xgboost` | 0.1596 | 0.4604 | 0.2421 | 0.1713 | 0.1600 | 0.2552 | 0.05 | 88.68% | -0.141% | -7777.00 | -8.3% |
| `conv1d_causal` | 0.1086 | 0.2454 | 0.1784 | 0.1332 | 0.7079 | 0.7984 | 0.20 | 99.83% | -0.721% | -18729.12 | -42.5% |

## Sensibilidad a Costo de Espera (`c_wait`)

| `c_wait` | Wait Rate | Ahorro Neto % | Ahorro Neto (S/) | Capture Ratio |
|---:|---:|---:|---:|---:|
| 0.0% | 88.68% | -0.141% | -7777.00 | -8.3% |
| 0.5% | 88.68% | -0.584% | -14185.48 | -36.1% |
| 1.0% | 88.68% | -1.028% | -20593.96 | -66.6% |

## Desagregación por Retailer

| Segmento | Filas | Tasa Positiva | PR-AUC | Wait Rate | Ahorro Neto % | Ahorro Neto (S/) |
|---|---:|---:|---:|---:|---:|---:|
| `metro` | 13,971 | 4.88% | 0.1613 | 88.36% | -0.910% | -3828.48 |
| `plazavea` | 11,209 | 8.66% | 0.2210 | 92.49% | 0.798% | 2482.32 |
| `tottus` | 6,290 | 14.18% | 0.2617 | 88.93% | 2.810% | 3234.81 |
| `wong` | 17,860 | 3.92% | 0.1236 | 86.44% | -1.168% | -9665.65 |

## Desagregación por Departamento (Top-10)

| Segmento | Filas | Tasa Positiva | PR-AUC | Wait Rate | Ahorro Neto % | Ahorro Neto (S/) |
|---|---:|---:|---:|---:|---:|---:|
| `abarrotes` | 9,089 | 4.31% | 0.1063 | 96.84% | -0.064% | 63.12 |
| `higiene, salud y belleza` | 5,099 | 5.18% | 0.0934 | 95.45% | -3.067% | -8634.67 |
| `cervezas, vinos y licores` | 4,241 | 3.14% | 0.0483 | 75.90% | -0.540% | -1955.55 |
| `limpieza` | 3,581 | 4.58% | 0.2775 | 96.59% | -1.510% | -406.66 |
| `alimentos y bebidas` | 3,540 | 14.12% | 0.2535 | 88.42% | 3.674% | 1636.16 |
| `desayuno` | 2,746 | 1.60% | 0.0255 | 87.22% | -1.050% | -981.90 |
| `mascotas` | 2,631 | 4.22% | 0.1363 | 33.30% | 0.385% | 297.95 |
| `lácteos` | 1,879 | 5.64% | 0.2928 | 94.09% | -0.724% | -743.80 |
| `belleza, higiene y salud` | 1,766 | 15.52% | 0.3095 | 91.90% | 1.454% | 1077.81 |
| `cuidado personal y salud` | 1,757 | 13.49% | 0.2686 | 88.22% | 1.304% | 634.69 |

## Desagregación por Match Cross-Retailer

| Segmento | Filas | Tasa Positiva | PR-AUC | Wait Rate | Ahorro Neto % | Ahorro Neto (S/) |
|---|---:|---:|---:|---:|---:|---:|
| `mismo_producto` | 22,841 | 5.52% | 0.1865 | 85.70% | -0.719% | -5725.84 |
| `equivalentes_only` | 3,971 | 10.10% | 0.2486 | 83.28% | 0.961% | 648.93 |
| `no_cross_match` | 22,518 | 7.03% | 0.1229 | 92.65% | 0.251% | -2700.09 |

## Cabeza Cuantílica (`p10 / p50 / p90` sobre `xgboost`)

- **Pinball p10:** `0.00243` | **Pinball p50:** `0.00911` | **Pinball p90:** `0.01385` | **Cobertura 80%:** `90.98%`

## Top Features (SHAP)

| Feature | mean(\|SHAP\|) |
|---|---:|
| `departamento_norm` | 0.656392 |
| `dom` | 0.329304 |
| `list_discount_pct` | 0.300490 |
| `selling_price_log` | 0.280181 |
| `price_ratio_vs_min_7d` | 0.217963 |
| `dept_drop_rate_past_3d` | 0.144696 |
| `unidades_pack` | 0.102579 |
| `mp_brecha_vs_min_pct` | 0.102567 |
| `retailer` | 0.099009 |
| `price_pct_change_1d_cal` | 0.089233 |
| `retailer_drop_rate_past_3d` | 0.082043 |
| `n_obs_30d` | 0.080536 |
| `mp_brecha_mercado_pct` | 0.077733 |
| `dow` | 0.058037 |
| `eq_rank_barato_en_grupo` | 0.056670 |

## Gráficos de Diagnóstico

![Curvas Precision-Recall](assets/pr_curves.png)
![Curvas de Calibración](assets/calibration_curves.png)
![Ahorro Económico del Simulador](assets/simulator_savings.png)
![Top Features SHAP](assets/shap_top_features.png)
