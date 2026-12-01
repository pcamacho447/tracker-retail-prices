# Model Card — Entity Resolution v2 (`matching-v2`)

## 1. Resumen del Modelo
- **Modelo principal seleccionado:** `catboost_base`
- **Fecha de generación:** 2026-12-01T14:15:43.040180-05:00
- **Entorno:** 100% CPU local (`seed=42`)
- **Auto-aprobación N3 en producción:** **APAGADA (`n3_auto_enabled = false`)**. Los scorers ML solo priorizan la cola humana `H` respetando el veto crítico A3.

## 2. Métricas en Test (Evaluación única)
- **ROC-AUC (Z3-Z6):** `0.9811` (vs FS v1 ref `0.9833`)
- **PR-AUC (Z3-Z6):** `0.9814`
- **ROC-AUC (Global Z1-Z6):** `0.9360`
- **Brier Score (Z3-Z6):** `0.0507` | **ECE:** `0.0542`

## 3. Análisis de Umbral N3 (Sin conflicto A3)
- **Umbral fijado en calibración:** `0.6667`
- **Precisión en test (sin A3):** `0.9790` (Wilson 95%: `[0.957378, 0.989812]`, veredicto 97%: `EVIDENCIA INSUFICIENTE`)

## 4. Limitaciones y Riesgos
- Entrenado sobre 388 pares de fixtures; requiere monitoreo continuo si cambian categorías o retailers.
- No reemplaza los candados deterministas A3 ni la revisión humana.
