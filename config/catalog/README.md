# Planes de Catálogo (`config/catalog`)

Este directorio contiene la especificación y planes versionados de consulta para la recolección de catálogos en Retail Pricing Intelligence Perú.

## Formato del Plan de Catálogo (`CatalogPlan`)

Cada archivo de plan es un JSON que cumple la estructura `CatalogPlan` (`rust-ingestor/crates/ingestor/src/catalog.rs`):

```json
{
  "retailer": "tottus",
  "generated_at": "2026-11-15T00:00:00Z",
  "source": "manual-placeholder",
  "queries": [
    {
      "query": "leche",
      "label": "placeholder: reemplazar en la Tarea 10"
    }
  ],
  "checks": [
    {
      "query": "C:/1/",
      "label": "Lácteos",
      "total": 1234
    }
  ]
}
```

### Campos
- `retailer`: Identificador canónico del retailer (`plazavea`, `metro`, `wong`, `tottus`).
- `generated_at`: Marca temporal ISO 8601 UTC en que se generó o actualizó el plan.
- `source`: Origen del plan (e.g. `vtex-category-tree-v3`, `manual-exploration`).
- `queries`: Lista ordenada de consultas hoja a ejecutar:
  - `query`: Término de búsqueda o ruta de filtro. Para VTEX debe seguir el formato `C:/<id>/.../`. Para Tottus, ruta de categoría `/tottus-pe/category/...` o término de búsqueda.
  - `label`: Ruta jerárquica legible (e.g. `Supermercado > Lácteos > Leche`).
- `checks`: Chequeos de agregación por departamento (nivel superior) para control de cobertura diaria.

## Descubrimiento VTEX vs. Configuración Manual de Tottus

1. **Retailers VTEX (`plazavea`, `metro`, `wong`):**
   - El ingestor genera los planes automáticamente en cada corrida diaria (`scripts/daily_run.py`) consultando el endpoint del árbol de categorías (`/api/catalog_system/pub/category/tree/3`).
   - Estos planes se guardan con partición por fecha en `data/catalog/dt=<YYYY-MM-DD>/<retailer>.json`.
   - Las consultas hoja usan filtros de categoría VTEX (`?fq=C:/.../`).

2. **Tottus (`tottus.falabella.com.pe`):**
   - Tottus opera sobre la plataforma Next.js de Falabella y no expone un endpoint estandarizado de árbol de categorías como VTEX.
   - Su catálogo se mantiene versionado manualmente en `config/catalog/tottus.json`.
   - Cada consulta corresponde a una categoría o departamento (`/tottus-pe/category/...`), enumerado a partir de la navegación del sitio y validado contra `__NEXT_DATA__`.
