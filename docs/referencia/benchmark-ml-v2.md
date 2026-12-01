# Benchmark Entity Resolution v2 (ML CPU vs Fellegi-Sunter v1)

- **Fecha:** 2026-12-01T14:15:43.040180-05:00
- **Seed:** `42`
- **Splits (sin leakage):** `entrenamiento=388`, `calibracion=239`, `test=568`
- **Mejor modelo (por ROC-AUC en Z3-Z6 test):** `catboost_base` (`AUC=0.9811`)
- **Referencia FS v1 (`metricas-v1-test-2026-11-25.json`):** `AUC Z3-Z6=0.9833`

## Resultados en Test — Vista Z3-Z6 (Comparación 1:1 vs FS v1)

| Modelo | ROC-AUC | PR-AUC | Brier | ECE |
|---|---:|---:|---:|---:|
| `xgboost_base` | 0.9708 | 0.9690 | 0.0550 | 0.0506 |
| `xgboost_siamese` | 0.9705 | 0.9689 | 0.0556 | 0.0509 |
| `catboost_base` | 0.9811 | 0.9814 | 0.0507 | 0.0542 |
| `catboost_siamese` | 0.9790 | 0.9796 | 0.0534 | 0.0478 |
| `fs_v1_prod` | 0.9823 | 0.9881 | 0.0754 | 0.0800 |
| `siamese_only` | 0.9066 | 0.8962 | 0.4172 | 0.4173 |

## Resultados en Test — Vista Global (Z1-Z6)

| Modelo | ROC-AUC | PR-AUC | Brier | ECE |
|---|---:|---:|---:|---:|
| `xgboost_base` | 0.9355 | 0.9660 | 0.0949 | 0.0613 |
| `xgboost_siamese` | 0.9318 | 0.9629 | 0.0955 | 0.0608 |
| `catboost_base` | 0.9360 | 0.9676 | 0.0969 | 0.0628 |
| `catboost_siamese` | 0.9321 | 0.9650 | 0.1050 | 0.0699 |
| `fs_v1_prod` | 0.9183 | 0.9678 | 0.1190 | 0.0888 |
| `siamese_only` | 0.8371 | 0.9078 | 0.2903 | 0.2904 |

## Ablation Formal (Sin vs Con `cosine_sim_siamese` OOF)

- **XGBoost Δ ROC-AUC (Z3-Z6):** -0.0003 | **Global:** -0.0036
- **CatBoost Δ ROC-AUC (Z3-Z6):** -0.0022 | **Global:** -0.0039

## Calibración de Probabilidades (Split `calibracion`)

| Modelo | Método | Brier Raw | Brier Cal | ECE Raw | ECE Cal |
|---|---|---:|---:|---:|---:|
| `xgboost_base` | `isotonic` | 0.0956 | 0.0806 | 0.0571 | 0.0000 |
| `xgboost_siamese` | `isotonic` | 0.0985 | 0.0827 | 0.0566 | 0.0000 |
| `catboost_base` | `isotonic` | 0.0961 | 0.0782 | 0.0696 | 0.0000 |
| `catboost_siamese` | `isotonic` | 0.1036 | 0.0822 | 0.0705 | 0.0000 |

## Umbral N3 (Sin conflicto crítico A3 — `n3_auto_enabled = false`)

- **Calibración:** umbral=`0.6667`, n=71, k=69, precisión=`0.9718`, Wilson 95%=`[0.902985, 0.992241]`, veredicto 97%=`EVIDENCIA INSUFICIENTE`
- **Test:** umbral=`0.6667`, n=334, k=327, precisión=`0.9790`, Wilson 95%=`[0.957378, 0.989812]`, veredicto 97%=`EVIDENCIA INSUFICIENTE`

## Top-10 Features por Importancia SHAP (Split `calibracion`)

| Feature | mean(|SHAP|) |
|---|---:|
| `g_contenido` | 1.002087 |
| `g_pack` | 0.589089 |
| `jaro_winkler` | 0.522102 |
| `tfidf` | 0.508022 |
| `g_nucleo` | 0.431965 |
| `g_residuo` | 0.334941 |
| `g_envase` | 0.193586 |
| `jaccard` | 0.190679 |
| `categoria` | 0.178651 |
| `pareja_tiendas` | 0.161632 |

## Gráficos

- [Curvas Precision-Recall (Test Z3-Z6)](assets/ml_v2_pr_curves.png)
- [Diagrama de Calibración (Calibración)](assets/ml_v2_calibration.png)
- [Top Features SHAP (Calibración)](assets/ml_v2_shap_top_features.png)

## Latencia CPU (`ms/par`)

- `fs_v1_prod`: `0.0018 ms/par`
- `xgboost_v2`: `0.0391 ms/par`
- `catboost_v2`: `0.0149 ms/par`

## Error Analysis Top-15 (Exclusivo en `calibracion`)

| item_id | zona | y | p_cal | abs_err |
|---|---|---:|---:|---:|
| `R0340` | Z2 | 1 | 0.0492 | 0.9508 |
| `R0613` | Z1 | 1 | 0.0492 | 0.9508 |
| `R1096` | Z5 | 1 | 0.0492 | 0.9508 |
| `R0438` | Z4 | 0 | 0.8571 | 0.8571 |
| `R0491` | Z2 | 1 | 0.2000 | 0.8000 |
| `R0737` | Z4 | 0 | 0.8000 | 0.8000 |
| `R0993` | Z4 | 1 | 0.2000 | 0.8000 |
| `R1025` | Z4 | 1 | 0.2000 | 0.8000 |
| `R1225` | Z4 | 1 | 0.2000 | 0.8000 |
| `R0050` | Z4 | 0 | 0.6667 | 0.6667 |
| `R0156` | Z4 | 1 | 0.3333 | 0.6667 |
| `R0503` | Z1 | 1 | 0.3333 | 0.6667 |
| `R0840` | Z4 | 1 | 0.3333 | 0.6667 |
| `R0516` | Z1 | 1 | 0.3529 | 0.6471 |
| `R0813` | Z2 | 1 | 0.3529 | 0.6471 |
