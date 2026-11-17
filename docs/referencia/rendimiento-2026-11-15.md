.venv/bin/python -m scripts.referencia.evaluar --rendimiento --dt 2026-11-15
# Rendimiento - Medición 2026-11-15

Población base: 88794 productos.

## Muestra 60,000
- extract_v0 (mediana de 5): 0.054 s
- build_universe: 1.90 s
- conteo de zonas: {'Z3': 116, 'Z2': 426, 'Z6': 581249, 'Z5': 12523, 'Z4': 10763, 'Z1': 2199}
- Memoria máxima (ru_maxrss): 1141.8 MB

## Día completo (88794)
- extract_v0 (mediana de 5): 0.074 s
- build_universe: 12.28 s
- conteo de zonas: {'Z3': 3065, 'Z4': 112542, 'Z6': 6515567, 'Z5': 102873, 'Z2': 1212, 'Z1': 15042}
- Memoria máxima (ru_maxrss): 3357.0 MB

## Copia x5 (443970)
- extract_v0 (mediana de 5): 0.461 s
- build_universe: omitido (universo x5 no representativo)
- Memoria máxima (ru_maxrss): 3793.1 MB

