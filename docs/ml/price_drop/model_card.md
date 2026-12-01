# Model Card — Predicción de Caídas de Precio a 7 Días ("Buy Now vs. Wait")

- **Estado actual:** `BOOTSTRAP` (`production_ready=false`)
- **Mejor modelo:** `xgboost`
- **Uso previsto:** Apoyo a decisión de compra (*Buy Now vs. Wait*) sobre canal propio de supermercados peruanos (`metro`, `plazavea`, `tottus`, `wong`).
- **Garantías causales:** Features estrictamente `<= t` (ventanas `RANGE` calendario), target `DATE`-based (`t < d <= t+7d`), embargo estricto `H=7d`, exclusión de censura derecha y prohibición explícita de `campana_bf_resumen` y `productos.last_seen`.
- **Criterio de promoción a producción (`WALK_FORWARD_READY`):** `>= 30` días de captura, `>= 3` folds walk-forward con embargo `H=7d` y superar al `heuristic_baseline` en ahorro neto (> 0) y `pr_auc` sobre holdout intacto.
