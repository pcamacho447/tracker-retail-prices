# Bitácora de Operación e Incidentes

Este documento registra los eventos operativos, interrupciones de servicio, contingencias de infraestructura y decisiones asociadas a la ejecución del orquestador diario de `retail-intel-pe`.

---

## Registro de Incidentes

### INC-2026-11-21: Interrupción por Corte de Suministro Eléctrico (Apagón de 2 días)

- **Periodo del Incidente:** Del 2026-11-19 00:00 al 2026-11-21 08:45 (aprox. 48 horas).
- **Fechas Afectadas sin Captura:** `2026-11-19` y `2026-11-20`.
- **Diagnósticos Asociados:** `D0_MISSING_DAYS` (2 días sin reporte entre el último reporte del 2026-11-18 y el 2026-11-21).
- **Severidad:** Media (pérdida de observaciones de precios de 2 días; sin impacto en integridad de datos ni catálogo histórico).

#### Descripción y Causa Raíz
El equipo anfitrión local donde se ejecutan los servicios systemd del proyecto estuvo apagado durante aproximadamente dos días debido a un corte prolongado del suministro de energía eléctrica en la zona de residencia del operador.

#### Análisis de Infraestructura y Trade-offs
1. **Operación en Local vs. Nube:**
   - Actualmente el proyecto opera en un host local autocontenido, lo que permite un **costo de operación $0 / mes**.
   - Al ser un producto en etapa de **experimentación, investigación y desarrollo (Fases E1 / E1.8)**, las contingencias derivadas de infraestructura residencial (cortes de luz, intermitencia de red doméstica) representan un riesgo conocido y aceptado.
   - Migrar a infraestructura en la nube con alta disponibilidad (VPS, instancias dedicadas, respaldo UPS comercial) implicaría costos recurrentes que no se justifican en la fase actual de validación de algoritmos de matching e identidad de productos.
2. **Naturaleza Efímera de los Datos:**
   - Según la **Regla Operativa 7.2** ([operacion-diaria.md](operacion-diaria.md)), los precios y promociones minoristas son efímeros y no se pueden reconstruir retroactivamente para los días perdidos.
   - Las tablas analíticas, el catálogo bimestral (`productos`) y el histórico en DuckDB continúan operando con total consistencia lógica; simplemente existirá un salto temporal de dos días en la serie temporal de precios observados (`dt=2026-11-19` y `dt=2026-11-20`).

#### Acciones Ejecutadas
1. **Reanudación del Pipeline:** Al retornar el servicio eléctrico el 2026-11-21, se inició la ejecución manual de recolección diaria con `make daily` para capturar la foto de precios del día en curso.
2. **Registro de Bitácora:** Documentación explícita del incidente y de la justificación arquitectónica en esta bitácora y en [operacion-diaria.md](operacion-diaria.md).
3. **Flujo de Trabajo:** Priorización del cierre del etiquetado de pares de la fase E1.8.1f (`make tercera-revision` / `make adjudicar-pares`) para avanzar a la fase E1.8.2.
