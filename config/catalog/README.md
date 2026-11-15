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

## Alcance Departamental (`config/catalog/scope.json`)

Para evitar saturación con información fuera del rubro de consumo masivo (e.g. electrónica o vestuario de marketplace), el archivo versionado `config/catalog/scope.json` define el alcance estricto de recolección para los retailers VTEX.

### Criterio
- **Alcance supermercado:** Alimentos, bebidas (incluyendo alcohólicas), limpieza, higiene y cuidado personal, y mascotas (ampliado por el propietario el 15-nov-2026).
- **Exclusiones deliberadas:** Bebé. En Plaza Vea también Belleza (`C:/1138/`), departamento aparte de Cuidado Personal y Salud.

### Formato de `scope.json`
```json
{
  "version": 1,
  "criterion": "supermercado: alimentos, bebidas (incluye alcohol), limpieza, higiene/cuidado personal y mascotas; sin bebé (y en Plaza Vea sin Belleza)",
  "retailers": {
    "plazavea": [
      {"query": "C:/431/", "label": "Abarrotes"},
      {"query": "C:/399/", "label": "Limpieza"}
    ],
    "metro": [...],
    "wong": [...]
  }
}
```

- Cada entrada debe ser un departamento de primer nivel válido con formato `C:/<id>/` (exactamente un segmento).
- En el descubrimiento (`--scope-file config/catalog/scope.json`), el ingestor:
  1. Filtra las consultas hoja y chequeos conservando únicamente aquellos que descienden de los departamentos del alcance.
  2. Verifica que todo departamento declarado en el alcance exista en el árbol de categorías; si alguno desaparece o cambia de ID, el descubrimiento falla ruidosamente en lugar de omitirlo silenciosamente.
  3. Consulta únicamente los totales (`resources`) de los departamentos en alcance, ahorrando peticiones HTTP.
  4. Marca el plan resultante con `source = "vtex-category-tree-v<levels>+scope"`.

### Cómo agregar un nuevo departamento
1. Identificar el ID del departamento de primer nivel en el árbol de categorías VTEX (e.g. `C:/1234/`).
2. Editar `config/catalog/scope.json` agregando el objeto `{"query": "C:/1234/", "label": "<Nombre>"}` bajo la clave del retailer correspondiente.
3. Ejecutar `make verify` para confirmar que el archivo cumple las validaciones de esquema y unicidad.
