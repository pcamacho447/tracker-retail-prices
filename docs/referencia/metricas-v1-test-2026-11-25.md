# Métricas de Referencia — División: `test`

- **Fecha:** 2026-11-25
- **Línea base:** `v1.0.0+9fee9d8a84a8`

## Resumen de Criterios

| Criterio | Subcriterio | Casos / Efectivo | Errores | Estimación | Wilson 95% | Dictamen |
|---|---|---:|---:|---:|---|---|
| **A1** | Cero NON_MATCH en N1/N2 | — | 5 | — | — | **NO CUMPLE** |
| **A2** | Nivel `N1` (ponderada estricta) | 144 / 100.7 | 4 | 97.92% | [92.9%, 99.4%] | **NO CUMPLE** |
| **A2** | Nivel `N2` (ponderada estricta) | 179 / 11.7 | 1 | 99.58% | [74.7%, 100.0%] | **EVIDENCIA INSUFICIENTE** |
| **B1** | F1 `marca` | 160 | 0 | 100.00% | [97.7%, 100.0%] | **CUMPLE** |
| **B1** | F1 `unidades` | 140 | 11 | 92.14% | [86.5%, 95.6%] | **NO CUMPLE** |
| **B1** | F1 `contenido_total` | 140 | 9 | 93.57% | [88.2%, 96.6%] | **NO CUMPLE** |
| **B1** | F1 `unidad_medida` | 140 | 3 | 97.86% | [93.9%, 99.3%] | **NO CUMPLE** |
| **B1** | F1 `presentacion` | 0 | — | no medido: la etiqueta no la pone el propietario | — | **EVIDENCIA INSUFICIENTE** |
| **B2** | Falsos conflictos en MATCH (Z1/Z2 ponderado) | 202 | 18 | 3.97% | [1.7%, 8.8%] | **NO CUMPLE** |
| **B3** | Recall del blocking (Z1/Z2 ponderado) | 180 | 0 | 100.00% | [97.1%, 100.0%] | **CUMPLE** |

## Precisión por Nivel Automático (A2)

| Nivel | Variante | Modo | Casos / n_eff | Aciertos | Errores | Precisión | Wilson 95% |
|---|---|---|---:|---:|---:|---:|---|
| `N1` | Estricta (UNC=error) | Sin pesos | 144 | 140 | 4 | 97.22% | [93.1%, 98.9%] |
| `N1` | Estricta (UNC=error) | Ponderada | 100.7 | — | — | 97.92% | [92.9%, 99.4%] |
| `N1` | Sin UNCERTAIN | Sin pesos | 144 | 140 | 4 | 97.22% | [93.1%, 98.9%] |
| `N1` | Sin UNCERTAIN | Ponderada | 100.7 | — | — | 97.92% | [92.9%, 99.4%] |
| `N2` | Estricta (UNC=error) | Sin pesos | 179 | 178 | 1 | 99.44% | [96.9%, 99.9%] |
| `N2` | Estricta (UNC=error) | Ponderada | 11.7 | — | — | 99.58% | [74.7%, 100.0%] |
| `N2` | Sin UNCERTAIN | Sin pesos | 179 | 178 | 1 | 99.44% | [96.9%, 99.9%] |
| `N2` | Sin UNCERTAIN | Ponderada | 11.7 | — | — | 99.58% | [74.7%, 100.0%] |

## Extracción de Nombres (F1 / B1)

| Atributo | Casos | Aciertos | Errores | Acierto (Wilson 95%) | Cobertura | Afirmado Incorrecto | Dictamen |
|---|---:|---:|---:|---|---:|---:|---|
| `marca` | 160 | 160 | 0 | 100.00% [97.7%, 100.0%] | 100.0% | 0.00% | **CUMPLE** |
| `unidades` | 140 | 129 | 11 | 92.14% [86.5%, 95.6%] | 96.4% | 4.29% | **NO CUMPLE** |
| `contenido_total` | 140 | 131 | 9 | 93.57% [88.2%, 96.6%] | 96.3% | 4.29% | **NO CUMPLE** |
| `unidad_medida` | 140 | 137 | 3 | 97.86% [93.9%, 99.3%] | 96.3% | 0.00% | **NO CUMPLE** |

## Falsos Conflictos en Pares MATCH (B2) y Cobertura de Vetos

| Candado | MATCH Totales | En Conflicto (`c`) | Fracción | Wilson 95% |
|---|---:|---:|---:|---|
| `g_marca` | 403 | 3 | 0.74% | [0.3%, 2.2%] |
| `g_contenido` | 403 | 9 | 2.23% | [1.2%, 4.2%] |
| `g_pack` | 403 | 9 | 2.23% | [1.2%, 4.2%] |
| `g_envase` | 403 | 7 | 1.74% | [0.8%, 3.5%] |
| `g_cabeza` | 403 | 63 | 15.63% | [12.4%, 19.5%] |

| Atributo NON_MATCH | Candado | Casos NON_MATCH | Vetados (`c`) | Cobertura | Wilson 95% |
|---|---|---:|---:|---:|---|
| `contenido` | `g_contenido` | 71 | 50 | 70.42% | [59.0%, 79.8%] |
| `pack` | `g_pack` | 33 | 20 | 60.61% | [43.7%, 75.3%] |
| `presentacion` | `g_envase` | 20 | 7 | 35.00% | [18.1%, 56.7%] |

## Ordenadores (AUC en Z3–Z6), Fellegi-Sunter y Consistencia

- **AUC Z3–Z6** (MATCH=201, NON_MATCH=144): `tfidf`=0.9150 · `jw`=0.9253 · `jac`=0.9266 · `fs`=0.9833
- **Umbral Fellegi-Sunter (calibración):** `sin umbral`
- **Regla de la ausencia (algún candado `u`):** total=381 → {'MATCH': 257, 'NON_MATCH': 122, 'UNCERTAIN': 2}
- **Consistencia a ciegas (primera pasada pares):** repeticiones=60 · kappa=0.8630

## JSON Completo

```json
{
  "A1": {
    "dictamen": "NO CUMPLE",
    "errores_por_atributo": {
      "contenido": 1,
      "marca": 1,
      "pack": 1,
      "variante": 4
    },
    "pares_non_match_aprobados": 5,
    "uncertain_aprobados": {
      "por_atributo": {},
      "total": 0
    }
  },
  "A2": {
    "dictamen": "NO CUMPLE",
    "niveles": {
      "N1": {
        "estricta": {
          "ponderada": {
            "n_efectivo": 100.7447243085279,
            "n_evaluados": 144,
            "p": 0.9792490485931836,
            "veredicto": "NO CUMPLE",
            "wilson_95": [
              0.9291465219403386,
              0.9941458634030119
            ]
          },
          "sin_pesos": {
            "aciertos": 140,
            "errores": 4,
            "n": 144,
            "p": 0.9722222222222222,
            "wilson_95": [
              0.9307584602021989,
              0.989145882118965
            ]
          }
        },
        "n_efectivo": 100.7447243085279,
        "n_evaluados": 144,
        "p_ponderada": 0.9792490485931836,
        "por_categoria": {
          "alimentos": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 58.94383118798165,
                "n_evaluados": 77,
                "p": 0.9690699221425922,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8888187743286915,
                  0.991921866532403
                ]
              },
              "sin_pesos": {
                "aciertos": 73,
                "errores": 4,
                "n": 77,
                "p": 0.948051948051948,
                "wilson_95": [
                  0.8739071677937843,
                  0.9796152816379674
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 58.94383118798165,
                "n_evaluados": 77,
                "p": 0.9690699221425922,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8888187743286915,
                  0.991921866532403
                ]
              },
              "sin_pesos": {
                "aciertos": 73,
                "errores": 4,
                "n": 77,
                "p": 0.948051948051948,
                "wilson_95": [
                  0.8739071677937843,
                  0.9796152816379674
                ]
              }
            }
          },
          "higiene": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 19.224884216174257,
                "n_evaluados": 26,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.833460429116859,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 26,
                "errores": 0,
                "n": 26,
                "p": 1.0,
                "wilson_95": [
                  0.871271076371412,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 19.224884216174257,
                "n_evaluados": 26,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.833460429116859,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 26,
                "errores": 0,
                "n": 26,
                "p": 1.0,
                "wilson_95": [
                  0.871271076371412,
                  1.0
                ]
              }
            }
          },
          "limpieza": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 14.006994576293664,
                "n_evaluados": 24,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.7847735720955418,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 24,
                "errores": 0,
                "n": 24,
                "p": 1.0,
                "wilson_95": [
                  0.862023793448672,
                  0.9999999999999999
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 14.006994576293664,
                "n_evaluados": 24,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.7847735720955418,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 24,
                "errores": 0,
                "n": 24,
                "p": 1.0,
                "wilson_95": [
                  0.862023793448672,
                  0.9999999999999999
                ]
              }
            }
          },
          "mascotas": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 14.790181080274802,
                "n_evaluados": 17,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.7938206787368527,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 17,
                "errores": 0,
                "n": 17,
                "p": 1.0,
                "wilson_95": [
                  0.8156818626193445,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 14.790181080274802,
                "n_evaluados": 17,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.7938206787368527,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 17,
                "errores": 0,
                "n": 17,
                "p": 1.0,
                "wilson_95": [
                  0.8156818626193445,
                  1.0
                ]
              }
            }
          }
        },
        "por_pareja": {
          "marketplace": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 4.2228768108028305,
                "n_evaluados": 12,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.5236484407438874,
                  0.9999999999999999
                ]
              },
              "sin_pesos": {
                "aciertos": 12,
                "errores": 0,
                "n": 12,
                "p": 1.0,
                "wilson_95": [
                  0.7575059904469021,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 4.2228768108028305,
                "n_evaluados": 12,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.5236484407438874,
                  0.9999999999999999
                ]
              },
              "sin_pesos": {
                "aciertos": 12,
                "errores": 0,
                "n": 12,
                "p": 1.0,
                "wilson_95": [
                  0.7575059904469021,
                  1.0
                ]
              }
            }
          },
          "metro-wong": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 53.99874605203618,
                "n_evaluados": 59,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.9335849711161337,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 59,
                "errores": 0,
                "n": 59,
                "p": 1.0,
                "wilson_95": [
                  0.9388706285678009,
                  0.9999999999999999
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 53.99874605203618,
                "n_evaluados": 59,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.9335849711161337,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 59,
                "errores": 0,
                "n": 59,
                "p": 1.0,
                "wilson_95": [
                  0.9388706285678009,
                  0.9999999999999999
                ]
              }
            }
          },
          "plazavea-cencosud": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 69.30360969759666,
                "n_evaluados": 73,
                "p": 0.9357153749740468,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8521468645094068,
                  0.9735177735344791
                ]
              },
              "sin_pesos": {
                "aciertos": 69,
                "errores": 4,
                "n": 73,
                "p": 0.9452054794520548,
                "wilson_95": [
                  0.8674100237618209,
                  0.9784875027337577
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 69.30360969759666,
                "n_evaluados": 73,
                "p": 0.9357153749740468,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8521468645094068,
                  0.9735177735344791
                ]
              },
              "sin_pesos": {
                "aciertos": 69,
                "errores": 4,
                "n": 73,
                "p": 0.9452054794520548,
                "wilson_95": [
                  0.8674100237618209,
                  0.9784875027337577
                ]
              }
            }
          }
        },
        "sin_uncertain": {
          "ponderada": {
            "n_efectivo": 100.7447243085279,
            "n_evaluados": 144,
            "p": 0.9792490485931836,
            "veredicto": "NO CUMPLE",
            "wilson_95": [
              0.9291465219403386,
              0.9941458634030119
            ]
          },
          "sin_pesos": {
            "aciertos": 140,
            "errores": 4,
            "n": 144,
            "p": 0.9722222222222222,
            "wilson_95": [
              0.9307584602021989,
              0.989145882118965
            ]
          }
        },
        "veredicto": "NO CUMPLE"
      },
      "N2": {
        "estricta": {
          "ponderada": {
            "n_efectivo": 11.735084526805796,
            "n_evaluados": 179,
            "p": 0.9957995044666842,
            "veredicto": "EVIDENCIA INSUFICIENTE",
            "wilson_95": [
              0.7471052225315826,
              0.9999474374621273
            ]
          },
          "sin_pesos": {
            "aciertos": 178,
            "errores": 1,
            "n": 179,
            "p": 0.994413407821229,
            "wilson_95": [
              0.9690386338290956,
              0.9990131476594323
            ]
          }
        },
        "n_efectivo": 11.735084526805796,
        "n_evaluados": 179,
        "p_ponderada": 0.9957995044666842,
        "por_categoria": {
          "alimentos": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 7.460454061926573,
                "n_evaluados": 114,
                "p": 0.9947032430578957,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6531659867154423,
                  0.9999466036328556
                ]
              },
              "sin_pesos": {
                "aciertos": 113,
                "errores": 1,
                "n": 114,
                "p": 0.9912280701754386,
                "wilson_95": [
                  0.9519796527339619,
                  0.9984498570773499
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 7.460454061926573,
                "n_evaluados": 114,
                "p": 0.9947032430578957,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6531659867154423,
                  0.9999466036328556
                ]
              },
              "sin_pesos": {
                "aciertos": 113,
                "errores": 1,
                "n": 114,
                "p": 0.9912280701754386,
                "wilson_95": [
                  0.9519796527339619,
                  0.9984498570773499
                ]
              }
            }
          },
          "higiene": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 24.512842112809846,
                "n_evaluados": 30,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8645193587352218,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 30,
                "errores": 0,
                "n": 30,
                "p": 1.0,
                "wilson_95": [
                  0.886486605238548,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 24.512842112809846,
                "n_evaluados": 30,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8645193587352218,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 30,
                "errores": 0,
                "n": 30,
                "p": 1.0,
                "wilson_95": [
                  0.886486605238548,
                  1.0
                ]
              }
            }
          },
          "limpieza": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 19.010371359202136,
                "n_evaluados": 22,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8318971022947586,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 22,
                "errores": 0,
                "n": 22,
                "p": 1.0,
                "wilson_95": [
                  0.8513451233948545,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 19.010371359202136,
                "n_evaluados": 22,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8318971022947586,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 22,
                "errores": 0,
                "n": 22,
                "p": 1.0,
                "wilson_95": [
                  0.8513451233948545,
                  1.0
                ]
              }
            }
          },
          "mascotas": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 9.706422018348624,
                "n_evaluados": 10,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.7164531553125209,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 10,
                "errores": 0,
                "n": 10,
                "p": 1.0,
                "wilson_95": [
                  0.7224671969739421,
                  0.9999999999999999
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 9.706422018348624,
                "n_evaluados": 10,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.7164531553125209,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 10,
                "errores": 0,
                "n": 10,
                "p": 1.0,
                "wilson_95": [
                  0.7224671969739421,
                  0.9999999999999999
                ]
              }
            }
          },
          "otros": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 3.0,
                "n_evaluados": 3,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.4385029643606804,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 3,
                "errores": 0,
                "n": 3,
                "p": 1.0,
                "wilson_95": [
                  0.4385029643606804,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 3.0,
                "n_evaluados": 3,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.4385029643606804,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 3,
                "errores": 0,
                "n": 3,
                "p": 1.0,
                "wilson_95": [
                  0.4385029643606804,
                  1.0
                ]
              }
            }
          }
        },
        "por_pareja": {
          "metro-wong": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 38.659793814433,
                "n_evaluados": 39,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.9096153963084943,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 39,
                "errores": 0,
                "n": 39,
                "p": 1.0,
                "wilson_95": [
                  0.9103331450047065,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 38.659793814433,
                "n_evaluados": 39,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.9096153963084943,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 39,
                "errores": 0,
                "n": 39,
                "p": 1.0,
                "wilson_95": [
                  0.9103331450047065,
                  1.0
                ]
              }
            }
          },
          "plazavea-cencosud": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 44.853762983100054,
                "n_evaluados": 51,
                "p": 0.9757657875635132,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8810138076995816,
                  0.9954535356577591
                ]
              },
              "sin_pesos": {
                "aciertos": 50,
                "errores": 1,
                "n": 51,
                "p": 0.9803921568627451,
                "wilson_95": [
                  0.8969543117128449,
                  0.9965303073973102
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 44.853762983100054,
                "n_evaluados": 51,
                "p": 0.9757657875635132,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8810138076995816,
                  0.9954535356577591
                ]
              },
              "sin_pesos": {
                "aciertos": 50,
                "errores": 1,
                "n": 51,
                "p": 0.9803921568627451,
                "wilson_95": [
                  0.8969543117128449,
                  0.9965303073973102
                ]
              }
            }
          },
          "tottus-otras": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 7.676100021588512,
                "n_evaluados": 89,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6664693522571066,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 89,
                "errores": 0,
                "n": 89,
                "p": 1.0,
                "wilson_95": [
                  0.9586234541380101,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 7.676100021588512,
                "n_evaluados": 89,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6664693522571066,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 89,
                "errores": 0,
                "n": 89,
                "p": 1.0,
                "wilson_95": [
                  0.9586234541380101,
                  1.0
                ]
              }
            }
          }
        },
        "sin_uncertain": {
          "ponderada": {
            "n_efectivo": 11.735084526805796,
            "n_evaluados": 179,
            "p": 0.9957995044666842,
            "veredicto": "EVIDENCIA INSUFICIENTE",
            "wilson_95": [
              0.7471052225315826,
              0.9999474374621273
            ]
          },
          "sin_pesos": {
            "aciertos": 178,
            "errores": 1,
            "n": 179,
            "p": 0.994413407821229,
            "wilson_95": [
              0.9690386338290956,
              0.9990131476594323
            ]
          }
        },
        "veredicto": "EVIDENCIA INSUFICIENTE"
      }
    }
  },
  "F1": {
    "distribucion_al_peso": {
      "false": 140,
      "null": 14,
      "true": 6
    },
    "distribucion_combo": {
      "false": 146,
      "true": 14
    },
    "n_etiquetados": 160,
    "n_total": 160,
    "por_atributo": {
      "contenido_total": {
        "acierto": {
          "p": 0.9357142857142857,
          "wilson_95": [
            0.882342385237326,
            0.965813639797706
          ]
        },
        "aciertos": 131,
        "afirmado_incorrecto": {
          "incorrectos": 6,
          "n": 140,
          "n_afirmados": 78,
          "p": 0.04285714285714286,
          "p_sobre_afirmados": 0.07692307692307693,
          "wilson_95": [
            0.0357304637934129,
            0.15783229886790126
          ]
        },
        "cobertura": {
          "afirmados": 78,
          "n_conocidos": 81,
          "p": 0.9629629629629629,
          "wilson_95": [
            0.8966768862010106,
            0.9873248859153141
          ]
        },
        "errores": 9,
        "n": 140,
        "umbral_b1": 0.98,
        "veredicto": "NO CUMPLE"
      },
      "marca": {
        "acierto": {
          "p": 1.0,
          "wilson_95": [
            0.976553804467286,
            1.0
          ]
        },
        "aciertos": 160,
        "afirmado_incorrecto": {
          "incorrectos": 0,
          "n": 160,
          "n_afirmados": 160,
          "p": 0.0,
          "p_sobre_afirmados": 0.0,
          "wilson_95": [
            0.0,
            0.02344619553271408
          ]
        },
        "cobertura": {
          "afirmados": 160,
          "n_conocidos": 160,
          "p": 1.0,
          "wilson_95": [
            0.976553804467286,
            1.0
          ]
        },
        "errores": 0,
        "n": 160,
        "umbral_b1": 0.98,
        "veredicto": "CUMPLE"
      },
      "presentacion": {
        "estado": "no medido: la etiqueta no la pone el propietario",
        "umbral_b1": 0.95,
        "veredicto": "EVIDENCIA INSUFICIENTE"
      },
      "unidad_medida": {
        "acierto": {
          "p": 0.9785714285714285,
          "wilson_95": [
            0.9388952110252744,
            0.9926859968000885
          ]
        },
        "aciertos": 137,
        "afirmado_incorrecto": {
          "incorrectos": 0,
          "n": 140,
          "n_afirmados": 78,
          "p": 0.0,
          "p_sobre_afirmados": 0.0,
          "wilson_95": [
            0.0,
            0.04693781041791674
          ]
        },
        "cobertura": {
          "afirmados": 78,
          "n_conocidos": 81,
          "p": 0.9629629629629629,
          "wilson_95": [
            0.8966768862010106,
            0.9873248859153141
          ]
        },
        "errores": 3,
        "n": 140,
        "umbral_b1": 0.98,
        "veredicto": "NO CUMPLE"
      },
      "unidades": {
        "acierto": {
          "p": 0.9214285714285714,
          "wilson_95": [
            0.8647850065496326,
            0.9555626242219556
          ]
        },
        "aciertos": 129,
        "afirmado_incorrecto": {
          "incorrectos": 6,
          "n": 140,
          "n_afirmados": 135,
          "p": 0.04285714285714286,
          "p_sobre_afirmados": 0.044444444444444446,
          "wilson_95": [
            0.020526108819370475,
            0.09357135896105545
          ]
        },
        "cobertura": {
          "afirmados": 135,
          "n_conocidos": 140,
          "p": 0.9642857142857143,
          "wilson_95": [
            0.9191225291109993,
            0.9846502844509201
          ]
        },
        "errores": 11,
        "n": 140,
        "umbral_b1": 0.97,
        "veredicto": "NO CUMPLE"
      }
    },
    "por_tienda": {
      "marketplace": {
        "contenido_total": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8568833796149266,
              1.0
            ]
          },
          "aciertos": 23,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 23,
            "n_afirmados": 8,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.3244075683414076
            ]
          },
          "cobertura": {
            "afirmados": 8,
            "n_conocidos": 8,
            "p": 1.0,
            "wilson_95": [
              0.6755924316585924,
              1.0
            ]
          },
          "errores": 0,
          "n": 23,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "marca": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.862023793448672,
              0.9999999999999999
            ]
          },
          "aciertos": 24,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 24,
            "n_afirmados": 24,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.13797620655132792
            ]
          },
          "cobertura": {
            "afirmados": 24,
            "n_conocidos": 24,
            "p": 1.0,
            "wilson_95": [
              0.862023793448672,
              0.9999999999999999
            ]
          },
          "errores": 0,
          "n": 24,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8568833796149266,
              1.0
            ]
          },
          "aciertos": 23,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 23,
            "n_afirmados": 8,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.3244075683414076
            ]
          },
          "cobertura": {
            "afirmados": 8,
            "n_conocidos": 8,
            "p": 1.0,
            "wilson_95": [
              0.6755924316585924,
              1.0
            ]
          },
          "errores": 0,
          "n": 23,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidades": {
          "acierto": {
            "p": 0.9130434782608695,
            "wilson_95": [
              0.7320401874258483,
              0.9758199957343082
            ]
          },
          "aciertos": 21,
          "afirmado_incorrecto": {
            "incorrectos": 1,
            "n": 23,
            "n_afirmados": 22,
            "p": 0.043478260869565216,
            "p_sobre_afirmados": 0.045454545454545456,
            "wilson_95": [
              0.008069427531839063,
              0.21798046029102053
            ]
          },
          "cobertura": {
            "afirmados": 22,
            "n_conocidos": 23,
            "p": 0.9565217391304348,
            "wilson_95": [
              0.7900884474454931,
              0.9922833339420488
            ]
          },
          "errores": 2,
          "n": 23,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      },
      "metro": {
        "contenido_total": {
          "acierto": {
            "p": 0.8695652173913043,
            "wilson_95": [
              0.6787251755146014,
              0.9546234094181704
            ]
          },
          "aciertos": 20,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 23,
            "n_afirmados": 13,
            "p": 0.08695652173913043,
            "p_sobre_afirmados": 0.15384615384615385,
            "wilson_95": [
              0.04325817796522907,
              0.4223463125106327
            ]
          },
          "cobertura": {
            "afirmados": 13,
            "n_conocidos": 14,
            "p": 0.9285714285714286,
            "wilson_95": [
              0.6853129533326209,
              0.9872777848933957
            ]
          },
          "errores": 3,
          "n": 23,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "marca": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8793566935605293,
              1.0
            ]
          },
          "aciertos": 28,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 28,
            "n_afirmados": 28,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.12064330643947074
            ]
          },
          "cobertura": {
            "afirmados": 28,
            "n_conocidos": 28,
            "p": 1.0,
            "wilson_95": [
              0.8793566935605293,
              1.0
            ]
          },
          "errores": 0,
          "n": 28,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 0.9565217391304348,
            "wilson_95": [
              0.7900884474454931,
              0.9922833339420488
            ]
          },
          "aciertos": 22,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 23,
            "n_afirmados": 13,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.22809537513180025
            ]
          },
          "cobertura": {
            "afirmados": 13,
            "n_conocidos": 14,
            "p": 0.9285714285714286,
            "wilson_95": [
              0.6853129533326209,
              0.9872777848933957
            ]
          },
          "errores": 1,
          "n": 23,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidades": {
          "acierto": {
            "p": 0.9130434782608695,
            "wilson_95": [
              0.7320401874258483,
              0.9758199957343082
            ]
          },
          "aciertos": 21,
          "afirmado_incorrecto": {
            "incorrectos": 1,
            "n": 23,
            "n_afirmados": 22,
            "p": 0.043478260869565216,
            "p_sobre_afirmados": 0.045454545454545456,
            "wilson_95": [
              0.008069427531839063,
              0.21798046029102053
            ]
          },
          "cobertura": {
            "afirmados": 22,
            "n_conocidos": 23,
            "p": 0.9565217391304348,
            "wilson_95": [
              0.7900884474454931,
              0.9922833339420488
            ]
          },
          "errores": 2,
          "n": 23,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      },
      "plazavea": {
        "contenido_total": {
          "acierto": {
            "p": 0.8823529411764706,
            "wilson_95": [
              0.7337915708710346,
              0.9532855336760918
            ]
          },
          "aciertos": 30,
          "afirmado_incorrecto": {
            "incorrectos": 3,
            "n": 34,
            "n_afirmados": 19,
            "p": 0.08823529411764706,
            "p_sobre_afirmados": 0.15789473684210525,
            "wilson_95": [
              0.055204715953508426,
              0.3756547546451403
            ]
          },
          "cobertura": {
            "afirmados": 19,
            "n_conocidos": 20,
            "p": 0.95,
            "wilson_95": [
              0.7638688045357189,
              0.9911185512976646
            ]
          },
          "errores": 4,
          "n": 34,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "marca": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.9123783975415363,
              1.0
            ]
          },
          "aciertos": 40,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 40,
            "n_afirmados": 40,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.08762160245846368
            ]
          },
          "cobertura": {
            "afirmados": 40,
            "n_conocidos": 40,
            "p": 1.0,
            "wilson_95": [
              0.9123783975415363,
              1.0
            ]
          },
          "errores": 0,
          "n": 40,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 0.9705882352941176,
            "wilson_95": [
              0.8508442656612141,
              0.9947890937814032
            ]
          },
          "aciertos": 33,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 34,
            "n_afirmados": 19,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.16817922625956366
            ]
          },
          "cobertura": {
            "afirmados": 19,
            "n_conocidos": 20,
            "p": 0.95,
            "wilson_95": [
              0.7638688045357189,
              0.9911185512976646
            ]
          },
          "errores": 1,
          "n": 34,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidades": {
          "acierto": {
            "p": 0.8823529411764706,
            "wilson_95": [
              0.7337915708710346,
              0.9532855336760918
            ]
          },
          "aciertos": 30,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 34,
            "n_afirmados": 32,
            "p": 0.058823529411764705,
            "p_sobre_afirmados": 0.0625,
            "wilson_95": [
              0.017310566875458927,
              0.20147123291863636
            ]
          },
          "cobertura": {
            "afirmados": 32,
            "n_conocidos": 34,
            "p": 0.9411764705882353,
            "wilson_95": [
              0.8090639295407052,
              0.9837173449367485
            ]
          },
          "errores": 4,
          "n": 34,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      },
      "tottus": {
        "contenido_total": {
          "acierto": {
            "p": 0.9736842105263158,
            "wilson_95": [
              0.8650512375427468,
              0.9953394123657999
            ]
          },
          "aciertos": 37,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 38,
            "n_afirmados": 25,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.13319225276039096
            ]
          },
          "cobertura": {
            "afirmados": 25,
            "n_conocidos": 26,
            "p": 0.9615384615384616,
            "wilson_95": [
              0.8110722092608275,
              0.9931780150820143
            ]
          },
          "errores": 1,
          "n": 38,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "marca": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.9123783975415363,
              1.0
            ]
          },
          "aciertos": 40,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 40,
            "n_afirmados": 40,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.08762160245846368
            ]
          },
          "cobertura": {
            "afirmados": 40,
            "n_conocidos": 40,
            "p": 1.0,
            "wilson_95": [
              0.9123783975415363,
              1.0
            ]
          },
          "errores": 0,
          "n": 40,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 0.9736842105263158,
            "wilson_95": [
              0.8650512375427468,
              0.9953394123657999
            ]
          },
          "aciertos": 37,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 38,
            "n_afirmados": 25,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.13319225276039096
            ]
          },
          "cobertura": {
            "afirmados": 25,
            "n_conocidos": 26,
            "p": 0.9615384615384616,
            "wilson_95": [
              0.8110722092608275,
              0.9931780150820143
            ]
          },
          "errores": 1,
          "n": 38,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidades": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.9081901304590217,
              1.0
            ]
          },
          "aciertos": 38,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 38,
            "n_afirmados": 38,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.09180986954097846
            ]
          },
          "cobertura": {
            "afirmados": 38,
            "n_conocidos": 38,
            "p": 1.0,
            "wilson_95": [
              0.9081901304590217,
              1.0
            ]
          },
          "errores": 0,
          "n": 38,
          "umbral_b1": 0.97,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        }
      },
      "wong": {
        "contenido_total": {
          "acierto": {
            "p": 0.9545454545454546,
            "wilson_95": [
              0.7820195397089795,
              0.9919305724681611
            ]
          },
          "aciertos": 21,
          "afirmado_incorrecto": {
            "incorrectos": 1,
            "n": 22,
            "n_afirmados": 13,
            "p": 0.045454545454545456,
            "p_sobre_afirmados": 0.07692307692307693,
            "wilson_95": [
              0.013710421090225994,
              0.333139511713605
            ]
          },
          "cobertura": {
            "afirmados": 13,
            "n_conocidos": 13,
            "p": 1.0,
            "wilson_95": [
              0.7719046248681998,
              1.0
            ]
          },
          "errores": 1,
          "n": 22,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "marca": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8793566935605293,
              1.0
            ]
          },
          "aciertos": 28,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 28,
            "n_afirmados": 28,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.12064330643947074
            ]
          },
          "cobertura": {
            "afirmados": 28,
            "n_conocidos": 28,
            "p": 1.0,
            "wilson_95": [
              0.8793566935605293,
              1.0
            ]
          },
          "errores": 0,
          "n": 28,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8513451233948545,
              1.0
            ]
          },
          "aciertos": 22,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 22,
            "n_afirmados": 13,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.22809537513180025
            ]
          },
          "cobertura": {
            "afirmados": 13,
            "n_conocidos": 13,
            "p": 1.0,
            "wilson_95": [
              0.7719046248681998,
              1.0
            ]
          },
          "errores": 0,
          "n": 22,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidades": {
          "acierto": {
            "p": 0.8636363636363636,
            "wilson_95": [
              0.6666501265111675,
              0.9525099632305449
            ]
          },
          "aciertos": 19,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 22,
            "n_afirmados": 21,
            "p": 0.09090909090909091,
            "p_sobre_afirmados": 0.09523809523809523,
            "wilson_95": [
              0.026518767198269788,
              0.2891413926484656
            ]
          },
          "cobertura": {
            "afirmados": 21,
            "n_conocidos": 22,
            "p": 0.9545454545454546,
            "wilson_95": [
              0.7820195397089795,
              0.9919305724681611
            ]
          },
          "errores": 3,
          "n": 22,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      }
    }
  },
  "baseline": "v1.0.0+9fee9d8a84a8",
  "cobertura_vetos": {
    "contenido": {
      "candado": "g_contenido",
      "detectados_en_c": 50,
      "n_non_match": 71,
      "p": 0.704225352112676,
      "wilson_95": [
        0.5898146170747651,
        0.7976711486155603
      ]
    },
    "pack": {
      "candado": "g_pack",
      "detectados_en_c": 20,
      "n_non_match": 33,
      "p": 0.6060606060606061,
      "wilson_95": [
        0.43683440692015163,
        0.753168926621936
      ]
    },
    "presentacion": {
      "candado": "g_envase",
      "detectados_en_c": 7,
      "n_non_match": 20,
      "p": 0.35,
      "wilson_95": [
        0.18119182312398308,
        0.5671457249315559
      ]
    }
  },
  "consistencia": {
    "entre_pasadas": {
      "primera_a_revision": {
        "cambios": 75,
        "n": 676,
        "proporcion": 0.11094674556213018,
        "wilson_95": [
          0.08943462793119729,
          0.13685557086669264
        ]
      },
      "revision_a_tercera": {
        "cambios": 54,
        "n": 313,
        "proporcion": 0.17252396166134185,
        "wilson_95": [
          0.1347018639362188,
          0.21828684933440518
        ]
      }
    },
    "kappa": 0.863013698630137,
    "n_repeticiones": 60,
    "nombres": {
      "n_repeticiones": 20,
      "por_campo": {
        "al_peso": {
          "aciertos": 19,
          "acuerdo": 0.95,
          "n": 20,
          "wilson_95": [
            0.7638688045357189,
            0.9911185512976646
          ]
        },
        "combo": {
          "aciertos": 19,
          "acuerdo": 0.95,
          "n": 20,
          "wilson_95": [
            0.7638688045357189,
            0.9911185512976646
          ]
        },
        "contenido": {
          "aciertos": 19,
          "acuerdo": 0.95,
          "n": 20,
          "wilson_95": [
            0.7638688045357189,
            0.9911185512976646
          ]
        },
        "marca": {
          "aciertos": 19,
          "acuerdo": 0.95,
          "n": 20,
          "wilson_95": [
            0.7638688045357189,
            0.9911185512976646
          ]
        },
        "unidades": {
          "aciertos": 18,
          "acuerdo": 0.9,
          "n": 20,
          "wilson_95": [
            0.6989663528135878,
            0.9721335190383086
          ]
        }
      }
    },
    "pares": {
      "aciertos": 56,
      "acuerdo": 0.9333333333333333,
      "kappa": 0.863013698630137,
      "n_repeticiones": 60,
      "wilson_95": [
        0.8407464259125857,
        0.9737713014577508
      ]
    }
  },
  "decisiones": {
    "N1": 144,
    "N2": 179,
    "abstencion": 146,
    "no_match": 1,
    "veto": 100
  },
  "distribucion_etiquetas": {
    "por_categoria": {
      "alimentos": {
        "MATCH": 221,
        "NON_MATCH": 67,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 28,
          "marca": 4,
          "otro": 3,
          "pack": 17,
          "presentacion": 10,
          "tipo": 8,
          "variante": 45
        },
        "atributos_uncertain": {},
        "total": 288
      },
      "higiene": {
        "MATCH": 71,
        "NON_MATCH": 29,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 12,
          "otro": 5,
          "pack": 3,
          "presentacion": 4,
          "tipo": 5,
          "variante": 21
        },
        "atributos_uncertain": {},
        "total": 100
      },
      "limpieza": {
        "MATCH": 66,
        "NON_MATCH": 29,
        "UNCERTAIN": 1,
        "atributos_non_match": {
          "contenido": 15,
          "otro": 7,
          "pack": 6,
          "presentacion": 3,
          "tipo": 7,
          "variante": 14
        },
        "atributos_uncertain": {
          "contenido": 1,
          "marca": 1,
          "pack": 1,
          "presentacion": 1,
          "tipo": 1,
          "variante": 1
        },
        "total": 96
      },
      "mascotas": {
        "MATCH": 38,
        "NON_MATCH": 34,
        "UNCERTAIN": 1,
        "atributos_non_match": {
          "contenido": 15,
          "otro": 1,
          "pack": 5,
          "presentacion": 3,
          "tipo": 4,
          "variante": 30
        },
        "atributos_uncertain": {
          "contenido": 1,
          "marca": 1,
          "pack": 1,
          "presentacion": 1,
          "tipo": 1,
          "variante": 1
        },
        "total": 73
      },
      "otros": {
        "MATCH": 7,
        "NON_MATCH": 6,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 1,
          "otro": 3,
          "pack": 2,
          "variante": 1
        },
        "atributos_uncertain": {},
        "total": 13
      }
    },
    "por_pareja": {
      "marketplace": {
        "MATCH": 22,
        "NON_MATCH": 7,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 1,
          "pack": 2,
          "presentacion": 1,
          "tipo": 1,
          "variante": 3
        },
        "atributos_uncertain": {},
        "total": 29
      },
      "metro-wong": {
        "MATCH": 103,
        "NON_MATCH": 26,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 8,
          "otro": 4,
          "pack": 4,
          "presentacion": 2,
          "tipo": 3,
          "variante": 16
        },
        "atributos_uncertain": {},
        "total": 129
      },
      "plazavea-cencosud": {
        "MATCH": 178,
        "NON_MATCH": 59,
        "UNCERTAIN": 2,
        "atributos_non_match": {
          "contenido": 20,
          "marca": 3,
          "otro": 10,
          "pack": 11,
          "presentacion": 6,
          "tipo": 6,
          "variante": 33
        },
        "atributos_uncertain": {
          "contenido": 2,
          "marca": 2,
          "pack": 2,
          "presentacion": 2,
          "tipo": 2,
          "variante": 2
        },
        "total": 239
      },
      "tottus-otras": {
        "MATCH": 100,
        "NON_MATCH": 73,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 42,
          "marca": 1,
          "otro": 5,
          "pack": 16,
          "presentacion": 11,
          "tipo": 14,
          "variante": 59
        },
        "atributos_uncertain": {},
        "total": 173
      }
    },
    "por_zona": {
      "Z1": {
        "MATCH": 178,
        "NON_MATCH": 15,
        "UNCERTAIN": 2,
        "atributos_non_match": {
          "contenido": 1,
          "otro": 1,
          "pack": 3,
          "tipo": 1,
          "variante": 9
        },
        "atributos_uncertain": {
          "contenido": 2,
          "marca": 2,
          "pack": 2,
          "presentacion": 2,
          "tipo": 2,
          "variante": 2
        },
        "total": 195
      },
      "Z2": {
        "MATCH": 24,
        "NON_MATCH": 6,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 4,
          "marca": 2,
          "pack": 3,
          "presentacion": 3,
          "tipo": 1,
          "variante": 4
        },
        "atributos_uncertain": {},
        "total": 30
      },
      "Z3": {
        "MATCH": 189,
        "NON_MATCH": 6,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "otro": 4,
          "pack": 1,
          "variante": 1
        },
        "atributos_uncertain": {},
        "total": 195
      },
      "Z4": {
        "MATCH": 12,
        "NON_MATCH": 63,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 13,
          "otro": 8,
          "pack": 7,
          "presentacion": 4,
          "tipo": 8,
          "variante": 50
        },
        "atributos_uncertain": {},
        "total": 75
      },
      "Z5": {
        "MATCH": 0,
        "NON_MATCH": 60,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 46,
          "otro": 4,
          "pack": 16,
          "presentacion": 9,
          "tipo": 7,
          "variante": 34
        },
        "atributos_uncertain": {},
        "total": 60
      },
      "Z6": {
        "MATCH": 0,
        "NON_MATCH": 15,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 7,
          "marca": 2,
          "otro": 2,
          "pack": 3,
          "presentacion": 4,
          "tipo": 7,
          "variante": 13
        },
        "atributos_uncertain": {},
        "total": 15
      }
    },
    "total": {
      "MATCH": 403,
      "NON_MATCH": 165,
      "UNCERTAIN": 2,
      "atributos_uncertain": {
        "contenido": 2,
        "marca": 2,
        "pack": 2,
        "presentacion": 2,
        "tipo": 2,
        "variante": 2
      },
      "n": 570
    }
  },
  "division": "test",
  "falsos_conflictos": {
    "con_algun_conflicto": 21,
    "n_match": 403,
    "ponderada": {
      "n_efectivo": 39.46685336768153,
      "p": 0.019370815141507493,
      "wilson_95": [
        0.002821710735978436,
        0.12118379407395502
      ]
    },
    "por_candado": {
      "g_cabeza": {
        "en_conflicto": 63,
        "n_match": 403,
        "p": 0.15632754342431762,
        "wilson_95": [
          0.12413460034773824,
          0.19501050162472275
        ]
      },
      "g_contenido": {
        "en_conflicto": 9,
        "n_match": 403,
        "p": 0.022332506203473945,
        "wilson_95": [
          0.011792807746336332,
          0.041892622793004736
        ]
      },
      "g_envase": {
        "en_conflicto": 7,
        "n_match": 403,
        "p": 0.017369727047146403,
        "wilson_95": [
          0.008438811614923911,
          0.03541477924170901
        ]
      },
      "g_marca": {
        "en_conflicto": 3,
        "n_match": 403,
        "p": 0.007444168734491315,
        "wilson_95": [
          0.0025348537946972595,
          0.02165505769651937
        ]
      },
      "g_pack": {
        "en_conflicto": 9,
        "n_match": 403,
        "p": 0.022332506203473945,
        "wilson_95": [
          0.011792807746336332,
          0.041892622793004736
        ]
      }
    },
    "por_codigo_z1_z2": {
      "con_algun_conflicto": 18,
      "n_match": 202,
      "ponderada": {
        "n_efectivo": 130.50437848712627,
        "p": 0.03974868092953797,
        "wilson_95": [
          0.017348034372958225,
          0.08847000182785952
        ]
      },
      "sin_pesos": {
        "p": 0.0891089108910891,
        "wilson_95": [
          0.057108611301331075,
          0.1364454914427213
        ]
      }
    },
    "sin_pesos": {
      "p": 0.052109181141439205,
      "wilson_95": [
        0.03433212624747346,
        0.07834434238811645
      ]
    },
    "umbral_b2": 0.03,
    "veredicto": "NO CUMPLE"
  },
  "fellegi_sunter": {
    "desempeno_en_umbral": null,
    "n_entrenamiento_usados": 388,
    "pesos": {
      "g_cabeza": {
        "c": -0.401769,
        "e": 0.215378
      },
      "g_contenido": {
        "c": -3.164562,
        "e": 0.94417,
        "u": -0.066317
      },
      "g_envase": {
        "c": -2.699754,
        "e": -0.595796,
        "u": 0.422211
      },
      "g_marca": {
        "c": -3.175736,
        "e": 0.619258,
        "u": 2.280077
      },
      "g_nucleo": {
        "difiere": -1.439968,
        "igual": 4.323469,
        "subconjunto": 1.965768
      },
      "g_pack": {
        "c": -2.578009,
        "e": 0.406334,
        "u": -0.385435
      },
      "tfidf_bin": {
        "0.4": -0.795834,
        "0.6": 0.000778,
        "0.8": 2.832413,
        "0.9": 4.230604,
        "<0.4": -6.848218
      }
    },
    "umbral_calibracion": "sin umbral",
    "umbral_calibracion_wilson97": "sin umbral"
  },
  "fuentes": {
    "acuerdo": 337,
    "adjudicacion": 44,
    "pendiente": 0,
    "primera": 219
  },
  "motor": "v1",
  "ordenadores_auc": {
    "fs": 0.9833298783858485,
    "jac": 0.9265823659480376,
    "jw": 0.9252522111663902,
    "n_match_z3_z6": 201,
    "n_non_match_z3_z6": 144,
    "tfidf": 0.9150428413488115
  },
  "pendientes": {
    "desacuerdo": 0,
    "falta_respuesta": 0
  },
  "recall_blocking": {
    "en_blocking": 180,
    "n_match_z1_z2": 180,
    "ponderada": {
      "n_efectivo": 128.67971399555017,
      "p": 1.0,
      "wilson_95": [
        0.9710124895674902,
        0.9999999999999999
      ]
    },
    "sin_pesos": {
      "p": 1.0,
      "wilson_95": [
        0.979104501755633,
        1.0
      ]
    },
    "umbral_b3": 0.98,
    "veredicto": "CUMPLE"
  },
  "regla_ausencia": {
    "distribucion": {
      "MATCH": 257,
      "NON_MATCH": 122,
      "UNCERTAIN": 2
    },
    "por_candado": {
      "g_contenido": {
        "MATCH": 77,
        "NON_MATCH": 59,
        "UNCERTAIN": 1,
        "total": 137
      },
      "g_envase": {
        "MATCH": 250,
        "NON_MATCH": 112,
        "UNCERTAIN": 2,
        "total": 364
      },
      "g_marca": {
        "MATCH": 0,
        "NON_MATCH": 0,
        "UNCERTAIN": 0,
        "total": 0
      },
      "g_pack": {
        "MATCH": 19,
        "NON_MATCH": 26,
        "UNCERTAIN": 0,
        "total": 45
      }
    },
    "total_con_algun_u": 381
  }
}
```
