# Diseño — Análisis de precios retail PE sobre identidad canónica (E1.7 + E1.8)

- **Fecha:** 2026-11-26 · **Rama:** `worktree/clear-field-6512` · **Tipo:** estudio analítico (no cambia código productivo)
- **Origen:** solicitud detallada del propietario (actúa como spec aprobado; diseño "conciso" según lo pedido).

## Intención
Responder con evidencia cuantitativa verificable: ¿qué cadena es más barata en productos idénticos y en canasta sin marca,
cuánto pesan descuentos/tarjetas, cuánto ahorra la marca propia y qué tan dinámicos son los precios en 8 días? Y devolver
hallazgos accionables al motor de identidad/equivalentes (E1.8).

## Objetivos / no-objetivos / anti-objetivos
- **Objetivos:** notebook ejecutado y reproducible + reporte Markdown sincronizado (100 % de cifras trazables a salidas).
- **No-objetivos:** modificar datos, reglas (`comparacion.json`) o código productivo; inferencia causal; pronóstico.
- **Anti-objetivos:** mezclar marketplace con canal propio; tratar filas SKU-día como observaciones independientes;
  presentar falsos matches como "brechas reales"; ocultar la escasez de `card_price`.

## Restricciones
- Solo lectura: `historial.duckdb` (`read_only=True`) y PostgreSQL `retail_intel` con `default_transaction_read_only=on`.
- Entorno aislado `/tmp/venv-analisis-retail` (uv); no tocar `requirements.lock.txt`, `.venv`, fixtures ni `scripts/referencia`.
- Sin push/merge. `make verify` (o equivalente con el `.venv` del repo principal) debe seguir verde.

## Hechos del dataset que condicionan el diseño (perfilado previo)
- 8 capturas: 15–18, 21–22, 24–25 nov (huecos 19–20 y 23 → cambios "entre capturas consecutivas", no diarios).
- Plaza Vea ≈ 78 % marketplace → filtro estricto `NOT COALESCE(es_marketplace,false)` en todo el estudio.
- La vista `mismo_producto` **no** filtra marketplace → se reconstruye una versión canal-propio desde `precios` + `bridge`.
- `card_price` publicado en ≤ 2.5 % de filas (Metro/Wong ≈ 0.2 %) → análisis de tarjeta sobre subconjunto, con advertencia.
- Departamentos no homologados entre cadenas → mapa de homologación declarado en el notebook (Tottus "Alimentos y bebidas" no desagregable).

## Enfoques considerados
1. **Notebook monolítico autocontenido (elegido).** Una sola fuente de verdad ejecutable; cifras exportadas a `cifras.json`
   para auditar el Markdown. Trade-off: notebook largo.
2. Paquete de módulos + notebook delgado. Más testeable, pero dispersa la lógica y agrega superficie al repo sin beneficio para un estudio puntual.
3. Secciones escritas en paralelo por subagentes y ensambladas. Rápido, pero alto riesgo de inconsistencia numérica/estilo. Se usa paralelismo solo para encuadre y revisión.

## Decisiones analíticas (mi criterio, revisable por los subagentes)
- **Unidad de análisis:** producto canónico (`trade_item_id`) × tienda; precio = mediana de `selling_price` por tienda sobre los días observados
  (si una tienda tiene >1 SKU para el mismo trade item en un día, se toma el mínimo). Corte transversal de control: 2026-11-25.
- **Mismo producto:** Friedman (bloques = productos, 4 tiendas) + Wilcoxon pareado con corrección Holm; tamaño de efecto rank-biserial;
  mediana de brecha en % con IC 95 % bootstrap (10 000 remuestreos, semilla fija). Paridad Metro–Wong: % precios idénticos + TOST ±1 %.
- **Outliers / falsos matches:** z robusto (MAD) del log-ratio vs. media geométrica del producto; |z| > 3.5 o ratio > 2× se inspecciona y clasifica.
- **Promos y tarjeta:** frecuencia (χ² + V de Cramér) y profundidad (Kruskal-Wallis + ε²) por cadena/departamento homologado;
  liderazgo en canasta bajo 3 regímenes de precio (lista, oferta, efectivo = min(oferta, tarjeta)).
- **Equivalentes:** ahorro de la opción más barata vs. mediana del grupo por macro-categoría; marca propia vs. marca líder nacional
  (líder = marca no propia con mayor presencia en tiendas/productos del grupo) con Wilcoxon pareado por grupo.
- **Dinámica:** % SKU con cambio entre capturas, asimetría subidas/bajadas (binomial), índice Jevons encadenado por cadena en panel balanceado.
- **Visual:** paleta fija por cadena (Plaza Vea rojo, Metro amarillo-ocre, Wong verde, Tottus azul), 300 DPI, etiquetas directas; Plotly HTML + PNG.

## Lo que queda al constructor
Elección exacta de gráficos dentro del mínimo pedido, redacción, y umbrales menores de visualización.
