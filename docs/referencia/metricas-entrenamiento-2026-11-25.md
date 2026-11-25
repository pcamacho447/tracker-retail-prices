# Métricas de Referencia — División: `entrenamiento`

- **Fecha:** 2026-11-25
- **Línea base:** `v0-2026-11-16`

## Resumen de Criterios

| Criterio | Subcriterio | Casos / Efectivo | Errores | Estimación | Wilson 95% | Dictamen |
|---|---|---:|---:|---:|---|---|

| **A1** | Cero NON_MATCH en N1/N2 | — | 6 | — | — | **NO CUMPLE** |
| **A2** | Nivel `N1` (ponderada estricta) | 79 / 50.9 | 7 | 94.81% | [85.0%, 98.3%] | **NO CUMPLE** |
| **A2** | Nivel `N2` (ponderada estricta) | 77 / 56.8 | 1 | 97.69% | [89.8%, 99.5%] | **NO CUMPLE** |
| **B1** | F1 `marca` | 167 | 8 | 95.21% | [90.8%, 97.6%] | **NO CUMPLE** |
| **B1** | F1 `unidades` | 121 | 33 | 72.73% | [64.2%, 79.9%] | **NO CUMPLE** |
| **B1** | F1 `contenido_total` | 121 | 10 | 91.74% | [85.5%, 95.4%] | **NO CUMPLE** |
| **B1** | F1 `unidad_medida` | 121 | 3 | 97.52% | [93.0%, 99.2%] | **NO CUMPLE** |
| **B1** | F1 `presentacion` | 0 | — | no medido: la etiqueta no la pone el propietario | — | **EVIDENCIA INSUFICIENTE** |
| **B2** | Falsos conflictos en MATCH | 187 | 24 | 12.83% | [8.8%, 18.4%] | **NO CUMPLE** |
| **B3** | Recall del blocking (Z1/Z2 ponderado) | 94 | 8 | 99.67% | [92.5%, 100.0%] | **CUMPLE** |

## Precisión por Nivel Automático (A2)

| Nivel | Variante | Modo | Casos / n_eff | Aciertos | Errores | Precisión | Wilson 95% |
|---|---|---|---:|---:|---:|---:|---|
| `N1` | Estricta (UNC=error) | Sin pesos | 79 | 72 | 7 | 91.14% | [82.8%, 95.6%] |
| `N1` | Estricta (UNC=error) | Ponderada | 50.9 | — | — | 94.81% | [85.0%, 98.3%] |
| `N1` | Sin UNCERTAIN | Sin pesos | 77 | 72 | 5 | 93.51% | [85.7%, 97.2%] |
| `N1` | Sin UNCERTAIN | Ponderada | 49.8 | — | — | 96.18% | [86.8%, 99.0%] |
| `N2` | Estricta (UNC=error) | Sin pesos | 77 | 76 | 1 | 98.70% | [93.0%, 99.8%] |
| `N2` | Estricta (UNC=error) | Ponderada | 56.8 | — | — | 97.69% | [89.8%, 99.5%] |
| `N2` | Sin UNCERTAIN | Sin pesos | 77 | 76 | 1 | 98.70% | [93.0%, 99.8%] |
| `N2` | Sin UNCERTAIN | Ponderada | 56.8 | — | — | 97.69% | [89.8%, 99.5%] |

## Extracción de Nombres (F1 / B1)

| Atributo | Casos | Aciertos | Errores | Acierto (Wilson 95%) | Cobertura | Afirmado Incorrecto | Dictamen |
|---|---:|---:|---:|---|---:|---:|---|
| `marca` | 167 | 159 | 8 | 95.21% [90.8%, 97.6%] | 100.0% | 4.79% | **NO CUMPLE** |
| `unidades` | 121 | 88 | 33 | 72.73% [64.2%, 79.9%] | 78.5% | 5.79% | **NO CUMPLE** |
| `contenido_total` | 121 | 111 | 10 | 91.74% [85.5%, 95.4%] | 100.0% | 8.26% | **NO CUMPLE** |
| `unidad_medida` | 121 | 118 | 3 | 97.52% [93.0%, 99.2%] | 100.0% | 2.48% | **NO CUMPLE** |

## Falsos Conflictos en Pares MATCH (B2) y Cobertura de Vetos

| Candado | MATCH Totales | En Conflicto (`c`) | Fracción | Wilson 95% |
|---|---:|---:|---:|---|
| `g_marca` | 187 | 16 | 8.56% | [5.3%, 13.4%] |
| `g_contenido` | 187 | 2 | 1.07% | [0.3%, 3.8%] |
| `g_pack` | 187 | 7 | 3.74% | [1.8%, 7.5%] |
| `g_envase` | 187 | 0 | 0.00% | [0.0%, 2.0%] |
| `g_cabeza` | 187 | 30 | 16.04% | [11.5%, 22.0%] |

| Atributo NON_MATCH | Candado | Casos NON_MATCH | Vetados (`c`) | Cobertura | Wilson 95% |
|---|---|---:|---:|---:|---|
| `contenido` | `g_contenido` | 87 | 60 | 68.97% | [58.6%, 77.7%] |
| `pack` | `g_pack` | 57 | 22 | 38.60% | [27.1%, 51.6%] |
| `presentacion` | `g_envase` | 23 | 2 | 8.70% | [2.4%, 26.8%] |

## Ordenadores (AUC en Z3–Z6), Fellegi-Sunter y Consistencia

- **AUC Z3–Z6** (MATCH=93, NON_MATCH=196): `tfidf`=0.9224 · `jw`=0.9214 · `jac`=0.9219 · `fs`=0.8855
- **Umbral Fellegi-Sunter (calibración):** `sin umbral`
- **Regla de la ausencia (algún candado `u`):** total=299 → {'MATCH': 134, 'NON_MATCH': 165, 'UNCERTAIN': 0}
- **Consistencia a ciegas (primera pasada pares):** repeticiones=60 · kappa=0.8630

## JSON Completo

```json
{
  "A1": {
    "dictamen": "NO CUMPLE",
    "errores_por_atributo": {
      "contenido": 2,
      "pack": 2,
      "presentacion": 2,
      "tipo": 1,
      "variante": 6
    },
    "pares_non_match_aprobados": 6,
    "uncertain_aprobados": {
      "por_atributo": {
        "contenido": 2,
        "marca": 2,
        "pack": 2,
        "presentacion": 2,
        "tipo": 2,
        "variante": 2
      },
      "total": 2
    }
  },
  "A2": {
    "dictamen": "NO CUMPLE",
    "niveles": {
      "N1": {
        "estricta": {
          "ponderada": {
            "n_efectivo": 50.894157645947715,
            "n_evaluados": 79,
            "p": 0.9481185572026385,
            "veredicto": "NO CUMPLE",
            "wilson_95": [
              0.8500253307518787,
              0.9833120075786076
            ]
          },
          "sin_pesos": {
            "aciertos": 72,
            "errores": 7,
            "n": 79,
            "p": 0.9113924050632911,
            "wilson_95": [
              0.8282165767260217,
              0.9564147042505586
            ]
          }
        },
        "n_efectivo": 50.894157645947715,
        "n_evaluados": 79,
        "p_ponderada": 0.9481185572026385,
        "por_categoria": {
          "alimentos": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 26.590717748579657,
                "n_evaluados": 33,
                "p": 0.9523903724745677,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8004975831229746,
                  0.990072533037343
                ]
              },
              "sin_pesos": {
                "aciertos": 30,
                "errores": 3,
                "n": 33,
                "p": 0.9090909090909091,
                "wilson_95": [
                  0.7642739420848934,
                  0.9685960587203024
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 25.92706419839944,
                "n_evaluados": 32,
                "p": 0.9677484197419816,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8198037876392278,
                  0.9949724963492835
                ]
              },
              "sin_pesos": {
                "aciertos": 30,
                "errores": 2,
                "n": 32,
                "p": 0.9375,
                "wilson_95": [
                  0.7985287670813637,
                  0.982689433124541
                ]
              }
            }
          },
          "higiene": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 17.829593180015895,
                "n_evaluados": 22,
                "p": 0.9680075122292103,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.7738179740068115,
                  0.996276945670382
                ]
              },
              "sin_pesos": {
                "aciertos": 21,
                "errores": 1,
                "n": 22,
                "p": 0.9545454545454546,
                "wilson_95": [
                  0.7820195397089795,
                  0.9919305724681611
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 17.829593180015895,
                "n_evaluados": 22,
                "p": 0.9680075122292103,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.7738179740068115,
                  0.996276945670382
                ]
              },
              "sin_pesos": {
                "aciertos": 21,
                "errores": 1,
                "n": 22,
                "p": 0.9545454545454546,
                "wilson_95": [
                  0.7820195397089795,
                  0.9919305724681611
                ]
              }
            }
          },
          "limpieza": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 8.594503930050017,
                "n_evaluados": 13,
                "p": 0.9397244546498278,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.6142977080259925,
                  0.9934901425743744
                ]
              },
              "sin_pesos": {
                "aciertos": 12,
                "errores": 1,
                "n": 13,
                "p": 0.9230769230769231,
                "wilson_95": [
                  0.666860488286395,
                  0.986289578909774
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 8.594503930050017,
                "n_evaluados": 13,
                "p": 0.9397244546498278,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.6142977080259925,
                  0.9934901425743744
                ]
              },
              "sin_pesos": {
                "aciertos": 12,
                "errores": 1,
                "n": 13,
                "p": 0.9230769230769231,
                "wilson_95": [
                  0.666860488286395,
                  0.986289578909774
                ]
              }
            }
          },
          "mascotas": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 6.670419418566825,
                "n_evaluados": 11,
                "p": 0.6844628459359337,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.32814203246484047,
                  0.9059635221154878
                ]
              },
              "sin_pesos": {
                "aciertos": 9,
                "errores": 2,
                "n": 11,
                "p": 0.8181818181818182,
                "wilson_95": [
                  0.5230194356457672,
                  0.9486323107214162
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 5.673709637906707,
                "n_evaluados": 10,
                "p": 0.8126778783958603,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.4082454098736255,
                  0.9646420463253034
                ]
              },
              "sin_pesos": {
                "aciertos": 9,
                "errores": 1,
                "n": 10,
                "p": 0.9,
                "wilson_95": [
                  0.5958499704752279,
                  0.982123787103926
                ]
              }
            }
          }
        },
        "por_pareja": {
          "marketplace": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 6.999398061758861,
                "n_evaluados": 7,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6456498871376575,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 7,
                "errores": 0,
                "n": 7,
                "p": 1.0,
                "wilson_95": [
                  0.6456695613241317,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 6.999398061758861,
                "n_evaluados": 7,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6456498871376575,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 7,
                "errores": 0,
                "n": 7,
                "p": 1.0,
                "wilson_95": [
                  0.6456695613241317,
                  1.0
                ]
              }
            }
          },
          "metro-wong": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 24.01603522149875,
                "n_evaluados": 25,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8621032147715464,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 25,
                "errores": 0,
                "n": 25,
                "p": 1.0,
                "wilson_95": [
                  0.866807747239609,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 24.01603522149875,
                "n_evaluados": 25,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8621032147715464,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 25,
                "errores": 0,
                "n": 25,
                "p": 1.0,
                "wilson_95": [
                  0.866807747239609,
                  1.0
                ]
              }
            }
          },
          "plazavea-cencosud": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 43.76204875955117,
                "n_evaluados": 47,
                "p": 0.8587527166857145,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.7267181410220493,
                  0.9328867771142852
                ]
              },
              "sin_pesos": {
                "aciertos": 40,
                "errores": 7,
                "n": 47,
                "p": 0.851063829787234,
                "wilson_95": [
                  0.7231437745872649,
                  0.9259328004387979
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 42.056822599089486,
                "n_evaluados": 45,
                "p": 0.8932880459233109,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.7651789795703645,
                  0.9555645883476529
                ]
              },
              "sin_pesos": {
                "aciertos": 40,
                "errores": 5,
                "n": 45,
                "p": 0.8888888888888888,
                "wilson_95": [
                  0.7650090288468528,
                  0.9515952823606356
                ]
              }
            }
          }
        },
        "sin_uncertain": {
          "ponderada": {
            "n_efectivo": 49.758430102497066,
            "n_evaluados": 77,
            "p": 0.9617762732394638,
            "veredicto": "NO CUMPLE",
            "wilson_95": [
              0.8676071315455857,
              0.9897551820937222
            ]
          },
          "sin_pesos": {
            "aciertos": 72,
            "errores": 5,
            "n": 77,
            "p": 0.935064935064935,
            "wilson_95": [
              0.8568357485589534,
              0.9719469197298488
            ]
          }
        },
        "veredicto": "NO CUMPLE"
      },
      "N2": {
        "estricta": {
          "ponderada": {
            "n_efectivo": 56.781750373664714,
            "n_evaluados": 77,
            "p": 0.9769354813036222,
            "veredicto": "NO CUMPLE",
            "wilson_95": [
              0.8983285572098585,
              0.9950992826074434
            ]
          },
          "sin_pesos": {
            "aciertos": 76,
            "errores": 1,
            "n": 77,
            "p": 0.987012987012987,
            "wilson_95": [
              0.9300380101323432,
              0.9977037827282561
            ]
          }
        },
        "n_efectivo": 56.781750373664714,
        "n_evaluados": 77,
        "p_ponderada": 0.9769354813036222,
        "por_categoria": {
          "alimentos": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 40.35018533767595,
                "n_evaluados": 52,
                "p": 0.9698775239986759,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8641638897765089,
                  0.9939008197151227
                ]
              },
              "sin_pesos": {
                "aciertos": 51,
                "errores": 1,
                "n": 52,
                "p": 0.9807692307692307,
                "wilson_95": [
                  0.8987948877117239,
                  0.9965971919666851
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 40.35018533767595,
                "n_evaluados": 52,
                "p": 0.9698775239986759,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8641638897765089,
                  0.9939008197151227
                ]
              },
              "sin_pesos": {
                "aciertos": 51,
                "errores": 1,
                "n": 52,
                "p": 0.9807692307692307,
                "wilson_95": [
                  0.8987948877117239,
                  0.9965971919666851
                ]
              }
            }
          },
          "higiene": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 8.230003447681431,
                "n_evaluados": 11,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6817735269674317,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 11,
                "errores": 0,
                "n": 11,
                "p": 1.0,
                "wilson_95": [
                  0.7411670300055737,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 8.230003447681431,
                "n_evaluados": 11,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6817735269674317,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 11,
                "errores": 0,
                "n": 11,
                "p": 1.0,
                "wilson_95": [
                  0.7411670300055737,
                  1.0
                ]
              }
            }
          },
          "limpieza": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 8.637686948763099,
                "n_evaluados": 10,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6921697259084112,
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
                "n_efectivo": 8.637686948763099,
                "n_evaluados": 10,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6921697259084112,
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
          "mascotas": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 4.0,
                "n_evaluados": 4,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.5101091596030786,
                  0.9999999999999999
                ]
              },
              "sin_pesos": {
                "aciertos": 4,
                "errores": 0,
                "n": 4,
                "p": 1.0,
                "wilson_95": [
                  0.5101091596030786,
                  0.9999999999999999
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 4.0,
                "n_evaluados": 4,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.5101091596030786,
                  0.9999999999999999
                ]
              },
              "sin_pesos": {
                "aciertos": 4,
                "errores": 0,
                "n": 4,
                "p": 1.0,
                "wilson_95": [
                  0.5101091596030786,
                  0.9999999999999999
                ]
              }
            }
          }
        },
        "por_pareja": {
          "metro-wong": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 12.839572192513366,
                "n_evaluados": 13,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.7697109450669739,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 13,
                "errores": 0,
                "n": 13,
                "p": 1.0,
                "wilson_95": [
                  0.7719046248681998,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 12.839572192513366,
                "n_evaluados": 13,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.7697109450669739,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 13,
                "errores": 0,
                "n": 13,
                "p": 1.0,
                "wilson_95": [
                  0.7719046248681998,
                  1.0
                ]
              }
            }
          },
          "plazavea-cencosud": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 23.55038333249243,
                "n_evaluados": 25,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8597590168885284,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 25,
                "errores": 0,
                "n": 25,
                "p": 1.0,
                "wilson_95": [
                  0.866807747239609,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 23.55038333249243,
                "n_evaluados": 25,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8597590168885284,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 25,
                "errores": 0,
                "n": 25,
                "p": 1.0,
                "wilson_95": [
                  0.866807747239609,
                  1.0
                ]
              }
            }
          },
          "tottus-otras": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 34.147536242300006,
                "n_evaluados": 39,
                "p": 0.9668153519295614,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8456341408267235,
                  0.9935875388525887
                ]
              },
              "sin_pesos": {
                "aciertos": 38,
                "errores": 1,
                "n": 39,
                "p": 0.9743589743589743,
                "wilson_95": [
                  0.8681900970295746,
                  0.9954592969492493
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 34.147536242300006,
                "n_evaluados": 39,
                "p": 0.9668153519295614,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8456341408267235,
                  0.9935875388525887
                ]
              },
              "sin_pesos": {
                "aciertos": 38,
                "errores": 1,
                "n": 39,
                "p": 0.9743589743589743,
                "wilson_95": [
                  0.8681900970295746,
                  0.9954592969492493
                ]
              }
            }
          }
        },
        "sin_uncertain": {
          "ponderada": {
            "n_efectivo": 56.781750373664714,
            "n_evaluados": 77,
            "p": 0.9769354813036222,
            "veredicto": "NO CUMPLE",
            "wilson_95": [
              0.8983285572098585,
              0.9950992826074434
            ]
          },
          "sin_pesos": {
            "aciertos": 76,
            "errores": 1,
            "n": 77,
            "p": 0.987012987012987,
            "wilson_95": [
              0.9300380101323432,
              0.9977037827282561
            ]
          }
        },
        "veredicto": "NO CUMPLE"
      }
    }
  },
  "F1": {
    "distribucion_al_peso": {
      "false": 121,
      "null": 27,
      "true": 19
    },
    "distribucion_combo": {
      "false": 140,
      "true": 27
    },
    "n_etiquetados": 167,
    "n_total": 167,
    "por_atributo": {
      "contenido_total": {
        "acierto": {
          "p": 0.9173553719008265,
          "wilson_95": [
            0.8545351604643434,
            0.954490950773548
          ]
        },
        "aciertos": 111,
        "afirmado_incorrecto": {
          "incorrectos": 10,
          "n": 121,
          "p": 0.08264462809917356,
          "wilson_95": [
            0.04550904922645207,
            0.14546483953565673
          ]
        },
        "cobertura": {
          "afirmados": 65,
          "n_conocidos": 65,
          "p": 1.0,
          "wilson_95": [
            0.944198467845955,
            0.9999999999999998
          ]
        },
        "errores": 10,
        "n": 121,
        "umbral_b1": 0.98,
        "veredicto": "NO CUMPLE"
      },
      "marca": {
        "acierto": {
          "p": 0.9520958083832335,
          "wilson_95": [
            0.9083312383283993,
            0.9755291605980564
          ]
        },
        "aciertos": 159,
        "afirmado_incorrecto": {
          "incorrectos": 8,
          "n": 167,
          "p": 0.04790419161676647,
          "wilson_95": [
            0.024470839401943528,
            0.09166876167160054
          ]
        },
        "cobertura": {
          "afirmados": 165,
          "n_conocidos": 165,
          "p": 1.0,
          "wilson_95": [
            0.9772481302474605,
            1.0
          ]
        },
        "errores": 8,
        "n": 167,
        "umbral_b1": 0.98,
        "veredicto": "NO CUMPLE"
      },
      "presentacion": {
        "estado": "no medido: la etiqueta no la pone el propietario",
        "umbral_b1": 0.95,
        "veredicto": "EVIDENCIA INSUFICIENTE"
      },
      "unidad_medida": {
        "acierto": {
          "p": 0.9752066115702479,
          "wilson_95": [
            0.9296356587182137,
            0.9915326857605731
          ]
        },
        "aciertos": 118,
        "afirmado_incorrecto": {
          "incorrectos": 3,
          "n": 121,
          "p": 0.024793388429752067,
          "wilson_95": [
            0.00846731423942677,
            0.07036434128178619
          ]
        },
        "cobertura": {
          "afirmados": 65,
          "n_conocidos": 65,
          "p": 1.0,
          "wilson_95": [
            0.944198467845955,
            0.9999999999999998
          ]
        },
        "errores": 3,
        "n": 121,
        "umbral_b1": 0.98,
        "veredicto": "NO CUMPLE"
      },
      "unidades": {
        "acierto": {
          "p": 0.7272727272727273,
          "wilson_95": [
            0.6418435158662003,
            0.7987152575801763
          ]
        },
        "aciertos": 88,
        "afirmado_incorrecto": {
          "incorrectos": 7,
          "n": 121,
          "p": 0.05785123966942149,
          "wilson_95": [
            0.02830275332759418,
            0.11461017833127354
          ]
        },
        "cobertura": {
          "afirmados": 95,
          "n_conocidos": 121,
          "p": 0.7851239669421488,
          "wilson_95": [
            0.7037686631700987,
            0.8489323435171735
          ]
        },
        "errores": 33,
        "n": 121,
        "umbral_b1": 0.97,
        "veredicto": "NO CUMPLE"
      }
    },
    "por_tienda": {
      "marketplace": {
        "contenido_total": {
          "acierto": {
            "p": 0.875,
            "wilson_95": [
              0.6397717251782153,
              0.9650225125737311
            ]
          },
          "aciertos": 14,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 16,
            "p": 0.125,
            "wilson_95": [
              0.03497748742626902,
              0.36022827482178466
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
          "errores": 2,
          "n": 16,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "marca": {
          "acierto": {
            "p": 0.7916666666666666,
            "wilson_95": [
              0.5952954657887158,
              0.9075517470563429
            ]
          },
          "aciertos": 19,
          "afirmado_incorrecto": {
            "incorrectos": 5,
            "n": 24,
            "p": 0.20833333333333334,
            "wilson_95": [
              0.09244825294365708,
              0.40470453421128416
            ]
          },
          "cobertura": {
            "afirmados": 23,
            "n_conocidos": 23,
            "p": 1.0,
            "wilson_95": [
              0.8568833796149266,
              1.0
            ]
          },
          "errores": 5,
          "n": 24,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 0.875,
            "wilson_95": [
              0.6397717251782153,
              0.9650225125737311
            ]
          },
          "aciertos": 14,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 16,
            "p": 0.125,
            "wilson_95": [
              0.03497748742626902,
              0.36022827482178466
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
          "errores": 2,
          "n": 16,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidades": {
          "acierto": {
            "p": 0.6875,
            "wilson_95": [
              0.44404355652748206,
              0.858353562348491
            ]
          },
          "aciertos": 11,
          "afirmado_incorrecto": {
            "incorrectos": 1,
            "n": 16,
            "p": 0.0625,
            "wilson_95": [
              0.01111934464124728,
              0.28328737798148207
            ]
          },
          "cobertura": {
            "afirmados": 12,
            "n_conocidos": 16,
            "p": 0.75,
            "wilson_95": [
              0.5050168327029684,
              0.8981793257983292
            ]
          },
          "errores": 5,
          "n": 16,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      },
      "metro": {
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
            "p": 0.045454545454545456,
            "wilson_95": [
              0.008069427531839063,
              0.21798046029102053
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
              0.889744602991977,
              1.0
            ]
          },
          "aciertos": 31,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 31,
            "p": 0.0,
            "wilson_95": [
              6.938893903907228e-18,
              0.11025539700802303
            ]
          },
          "cobertura": {
            "afirmados": 31,
            "n_conocidos": 31,
            "p": 1.0,
            "wilson_95": [
              0.889744602991977,
              1.0
            ]
          },
          "errores": 0,
          "n": 31,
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
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.1486548766051456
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
            "incorrectos": 1,
            "n": 22,
            "p": 0.045454545454545456,
            "wilson_95": [
              0.008069427531839063,
              0.21798046029102053
            ]
          },
          "cobertura": {
            "afirmados": 20,
            "n_conocidos": 22,
            "p": 0.9090909090909091,
            "wilson_95": [
              0.721850529721749,
              0.9747045712376774
            ]
          },
          "errores": 3,
          "n": 22,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      },
      "plazavea": {
        "contenido_total": {
          "acierto": {
            "p": 0.9642857142857143,
            "wilson_95": [
              0.8228780209422653,
              0.9936674802210836
            ]
          },
          "aciertos": 27,
          "afirmado_incorrecto": {
            "incorrectos": 1,
            "n": 28,
            "p": 0.03571428571428571,
            "wilson_95": [
              0.006332519778916482,
              0.1771219790577349
            ]
          },
          "cobertura": {
            "afirmados": 14,
            "n_conocidos": 14,
            "p": 1.0,
            "wilson_95": [
              0.7846891945970195,
              0.9999999999999999
            ]
          },
          "errores": 1,
          "n": 28,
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
            "p": 0.0,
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
            "p": 0.9642857142857143,
            "wilson_95": [
              0.8228780209422653,
              0.9936674802210836
            ]
          },
          "aciertos": 27,
          "afirmado_incorrecto": {
            "incorrectos": 1,
            "n": 28,
            "p": 0.03571428571428571,
            "wilson_95": [
              0.006332519778916482,
              0.1771219790577349
            ]
          },
          "cobertura": {
            "afirmados": 14,
            "n_conocidos": 14,
            "p": 1.0,
            "wilson_95": [
              0.7846891945970195,
              0.9999999999999999
            ]
          },
          "errores": 1,
          "n": 28,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidades": {
          "acierto": {
            "p": 0.7142857142857143,
            "wilson_95": [
              0.5294071141762103,
              0.8474600402068736
            ]
          },
          "aciertos": 20,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 28,
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.12064330643947074
            ]
          },
          "cobertura": {
            "afirmados": 20,
            "n_conocidos": 28,
            "p": 0.7142857142857143,
            "wilson_95": [
              0.5294071141762103,
              0.8474600402068736
            ]
          },
          "errores": 8,
          "n": 28,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      },
      "tottus": {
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
            "incorrectos": 4,
            "n": 34,
            "p": 0.11764705882352941,
            "wilson_95": [
              0.046714466323908174,
              0.2662084291289653
            ]
          },
          "cobertura": {
            "afirmados": 17,
            "n_conocidos": 17,
            "p": 1.0,
            "wilson_95": [
              0.8156818626193445,
              1.0
            ]
          },
          "errores": 4,
          "n": 34,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "marca": {
          "acierto": {
            "p": 0.9523809523809523,
            "wilson_95": [
              0.8421014748159644,
              0.986842475209687
            ]
          },
          "aciertos": 40,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 42,
            "p": 0.047619047619047616,
            "wilson_95": [
              0.01315752479031286,
              0.1578985251840354
            ]
          },
          "cobertura": {
            "afirmados": 41,
            "n_conocidos": 41,
            "p": 1.0,
            "wilson_95": [
              0.9143324285798755,
              1.0
            ]
          },
          "errores": 2,
          "n": 42,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8984854444077807,
              0.9999999999999999
            ]
          },
          "aciertos": 34,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 34,
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.10151455559221921
            ]
          },
          "cobertura": {
            "afirmados": 17,
            "n_conocidos": 17,
            "p": 1.0,
            "wilson_95": [
              0.8156818626193445,
              1.0
            ]
          },
          "errores": 0,
          "n": 34,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidades": {
          "acierto": {
            "p": 0.6176470588235294,
            "wilson_95": [
              0.4504101721679258,
              0.7609981676927285
            ]
          },
          "aciertos": 21,
          "afirmado_incorrecto": {
            "incorrectos": 3,
            "n": 34,
            "p": 0.08823529411764706,
            "wilson_95": [
              0.030465943437106874,
              0.22960486705060304
            ]
          },
          "cobertura": {
            "afirmados": 24,
            "n_conocidos": 34,
            "p": 0.7058823529411765,
            "wilson_95": [
              0.5383109006960254,
              0.8316536940601198
            ]
          },
          "errores": 13,
          "n": 34,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      },
      "wong": {
        "contenido_total": {
          "acierto": {
            "p": 0.9047619047619048,
            "wilson_95": [
              0.7108586073515344,
              0.9734812328017302
            ]
          },
          "aciertos": 19,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 21,
            "p": 0.09523809523809523,
            "wilson_95": [
              0.026518767198269788,
              0.2891413926484656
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
          "errores": 2,
          "n": 21,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "marca": {
          "acierto": {
            "p": 0.9666666666666667,
            "wilson_95": [
              0.8332960885388428,
              0.9940914096838022
            ]
          },
          "aciertos": 29,
          "afirmado_incorrecto": {
            "incorrectos": 1,
            "n": 30,
            "p": 0.03333333333333333,
            "wilson_95": [
              0.005908590316197976,
              0.16670391146115726
            ]
          },
          "cobertura": {
            "afirmados": 30,
            "n_conocidos": 30,
            "p": 1.0,
            "wilson_95": [
              0.886486605238548,
              1.0
            ]
          },
          "errores": 1,
          "n": 30,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8453609790128563,
              1.0
            ]
          },
          "aciertos": 21,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 21,
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.15463902098714374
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
          "n": 21,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidades": {
          "acierto": {
            "p": 0.8095238095238095,
            "wilson_95": [
              0.5999943512871267,
              0.9233243500065463
            ]
          },
          "aciertos": 17,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 21,
            "p": 0.09523809523809523,
            "wilson_95": [
              0.026518767198269788,
              0.2891413926484656
            ]
          },
          "cobertura": {
            "afirmados": 19,
            "n_conocidos": 21,
            "p": 0.9047619047619048,
            "wilson_95": [
              0.7108586073515344,
              0.9734812328017302
            ]
          },
          "errores": 4,
          "n": 21,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      }
    }
  },
  "baseline": "v0-2026-11-16",
  "cobertura_vetos": {
    "contenido": {
      "candado": "g_contenido",
      "detectados_en_c": 60,
      "n_non_match": 87,
      "p": 0.6896551724137931,
      "wilson_95": [
        0.586161806572981,
        0.7771084491713882
      ]
    },
    "pack": {
      "candado": "g_pack",
      "detectados_en_c": 22,
      "n_non_match": 57,
      "p": 0.38596491228070173,
      "wilson_95": [
        0.27062723805916034,
        0.5157026718569793
      ]
    },
    "presentacion": {
      "candado": "g_envase",
      "detectados_en_c": 2,
      "n_non_match": 23,
      "p": 0.08695652173913043,
      "wilson_95": [
        0.024180004265691737,
        0.26795981257415163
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
  "distribucion_etiquetas": {
    "por_categoria": {
      "alimentos": {
        "MATCH": 103,
        "NON_MATCH": 108,
        "UNCERTAIN": 1,
        "atributos_non_match": {
          "contenido": 40,
          "marca": 10,
          "otro": 5,
          "pack": 27,
          "presentacion": 15,
          "tipo": 19,
          "variante": 74
        },
        "atributos_uncertain": {
          "contenido": 1,
          "marca": 1,
          "pack": 1,
          "presentacion": 1,
          "tipo": 1,
          "variante": 1
        },
        "total": 212
      },
      "higiene": {
        "MATCH": 36,
        "NON_MATCH": 54,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 14,
          "marca": 3,
          "otro": 9,
          "pack": 18,
          "presentacion": 6,
          "tipo": 8,
          "variante": 34
        },
        "atributos_uncertain": {},
        "total": 90
      },
      "limpieza": {
        "MATCH": 32,
        "NON_MATCH": 37,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 21,
          "marca": 2,
          "otro": 5,
          "pack": 7,
          "presentacion": 1,
          "tipo": 4,
          "variante": 21
        },
        "atributos_uncertain": {},
        "total": 69
      },
      "mascotas": {
        "MATCH": 16,
        "NON_MATCH": 16,
        "UNCERTAIN": 1,
        "atributos_non_match": {
          "contenido": 12,
          "marca": 2,
          "otro": 2,
          "pack": 3,
          "presentacion": 1,
          "tipo": 3,
          "variante": 13
        },
        "atributos_uncertain": {
          "contenido": 1,
          "marca": 1,
          "pack": 1,
          "presentacion": 1,
          "tipo": 1,
          "variante": 1
        },
        "total": 33
      },
      "otros": {
        "MATCH": 0,
        "NON_MATCH": 7,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "otro": 4,
          "pack": 2,
          "variante": 3
        },
        "atributos_uncertain": {},
        "total": 7
      }
    },
    "por_pareja": {
      "marketplace": {
        "MATCH": 8,
        "NON_MATCH": 3,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 2,
          "marca": 2,
          "pack": 1,
          "tipo": 1,
          "variante": 2
        },
        "atributos_uncertain": {},
        "total": 11
      },
      "metro-wong": {
        "MATCH": 50,
        "NON_MATCH": 46,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 17,
          "marca": 3,
          "otro": 4,
          "pack": 14,
          "presentacion": 4,
          "tipo": 13,
          "variante": 24
        },
        "atributos_uncertain": {},
        "total": 96
      },
      "plazavea-cencosud": {
        "MATCH": 82,
        "NON_MATCH": 83,
        "UNCERTAIN": 2,
        "atributos_non_match": {
          "contenido": 27,
          "marca": 10,
          "otro": 11,
          "pack": 19,
          "presentacion": 10,
          "tipo": 12,
          "variante": 59
        },
        "atributos_uncertain": {
          "contenido": 2,
          "marca": 2,
          "pack": 2,
          "presentacion": 2,
          "tipo": 2,
          "variante": 2
        },
        "total": 167
      },
      "tottus-otras": {
        "MATCH": 47,
        "NON_MATCH": 90,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 41,
          "marca": 2,
          "otro": 10,
          "pack": 23,
          "presentacion": 9,
          "tipo": 8,
          "variante": 60
        },
        "atributos_uncertain": {},
        "total": 137
      }
    },
    "por_zona": {
      "Z1": {
        "MATCH": 72,
        "NON_MATCH": 5,
        "UNCERTAIN": 2,
        "atributos_non_match": {
          "contenido": 2,
          "pack": 2,
          "presentacion": 2,
          "tipo": 1,
          "variante": 5
        },
        "atributos_uncertain": {
          "contenido": 2,
          "marca": 2,
          "pack": 2,
          "presentacion": 2,
          "tipo": 2,
          "variante": 2
        },
        "total": 79
      },
      "Z2": {
        "MATCH": 22,
        "NON_MATCH": 21,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 9,
          "marca": 9,
          "otro": 2,
          "pack": 6,
          "presentacion": 3,
          "tipo": 7,
          "variante": 13
        },
        "atributos_uncertain": {},
        "total": 43
      },
      "Z3": {
        "MATCH": 76,
        "NON_MATCH": 1,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "variante": 1
        },
        "atributos_uncertain": {},
        "total": 77
      },
      "Z4": {
        "MATCH": 15,
        "NON_MATCH": 90,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 18,
          "marca": 1,
          "otro": 9,
          "pack": 21,
          "presentacion": 7,
          "tipo": 14,
          "variante": 69
        },
        "atributos_uncertain": {},
        "total": 105
      },
      "Z5": {
        "MATCH": 1,
        "NON_MATCH": 86,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 51,
          "otro": 13,
          "pack": 23,
          "presentacion": 7,
          "tipo": 7,
          "variante": 39
        },
        "atributos_uncertain": {},
        "total": 87
      },
      "Z6": {
        "MATCH": 1,
        "NON_MATCH": 19,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 7,
          "marca": 7,
          "otro": 1,
          "pack": 5,
          "presentacion": 4,
          "tipo": 5,
          "variante": 18
        },
        "atributos_uncertain": {},
        "total": 20
      }
    },
    "total": {
      "MATCH": 187,
      "NON_MATCH": 222,
      "UNCERTAIN": 2,
      "atributos_uncertain": {
        "contenido": 2,
        "marca": 2,
        "pack": 2,
        "presentacion": 2,
        "tipo": 2,
        "variante": 2
      },
      "n": 411
    }
  },
  "division": "entrenamiento",
  "falsos_conflictos": {
    "con_algun_conflicto": 24,
    "n_match": 187,
    "ponderada": {
      "n_efectivo": 1.4141091574196842,
      "p": 0.8499175037764999,
      "wilson_95": [
        0.19584043356521008,
        0.9924633017443248
      ]
    },
    "por_candado": {
      "g_cabeza": {
        "en_conflicto": 30,
        "n_match": 187,
        "p": 0.16042780748663102,
        "wilson_95": [
          0.11474718893659139,
          0.21977896306167857
        ]
      },
      "g_contenido": {
        "en_conflicto": 2,
        "n_match": 187,
        "p": 0.0106951871657754,
        "wilson_95": [
          0.0029379228938951688,
          0.038150941796525235
        ]
      },
      "g_envase": {
        "en_conflicto": 0,
        "n_match": 187,
        "p": 0.0,
        "wilson_95": [
          0.0,
          0.02012905845414544
        ]
      },
      "g_marca": {
        "en_conflicto": 16,
        "n_match": 187,
        "p": 0.0855614973262032,
        "wilson_95": [
          0.05335125207110972,
          0.13445625627323543
        ]
      },
      "g_pack": {
        "en_conflicto": 7,
        "n_match": 187,
        "p": 0.0374331550802139,
        "wilson_95": [
          0.018248859354050385,
          0.07523952092705743
        ]
      }
    },
    "sin_pesos": {
      "p": 0.12834224598930483,
      "wilson_95": [
        0.08778364058886623,
        0.18386309270057882
      ]
    },
    "umbral_b2": 0.03,
    "veredicto": "NO CUMPLE"
  },
  "fellegi_sunter": {
    "desempeno_en_umbral": null,
    "n_entrenamiento_usados": 409,
    "pesos": {
      "g_cabeza": {
        "c": 1.928025,
        "e": -2.438105
      },
      "g_contenido": {
        "c": -2.204498,
        "e": 0.302269,
        "u": -0.120494
      },
      "g_envase": {
        "c": 4.457282,
        "e": -2.796842,
        "u": 1.063373
      },
      "g_marca": {
        "c": 0.073739,
        "e": -0.280355
      },
      "g_nucleo": {
        "difiere": -0.242982,
        "igual": 4.981317,
        "subconjunto": 3.471195
      },
      "g_pack": {
        "c": -1.538972,
        "e": 0.203917,
        "u": -0.451252
      },
      "tfidf_bin": {
        "0.4": 4.328346,
        "0.6": 1.841151,
        "0.8": 4.264453,
        "0.9": 4.8267,
        "<0.4": -4.535129
      }
    },
    "umbral_calibracion": "sin umbral"
  },
  "fuentes": {
    "acuerdo": 194,
    "adjudicacion": 33,
    "pendiente": 0,
    "primera": 184
  },
  "ordenadores_auc": {
    "fs": 0.885533245556287,
    "jac": 0.9218509984639017,
    "jw": 0.9213572525784507,
    "n_match_z3_z6": 93,
    "n_non_match_z3_z6": 196,
    "tfidf": 0.9224270353302612
  },
  "pendientes": {
    "desacuerdo": 0,
    "falta_respuesta": 0
  },
  "recall_blocking": {
    "en_blocking": 86,
    "n_match_z1_z2": 94,
    "ponderada": {
      "n_efectivo": 51.4120124540537,
      "p": 0.996720226773138,
      "wilson_95": [
        0.9245047806020567,
        0.9998674214645601
      ]
    },
    "sin_pesos": {
      "p": 0.9148936170212766,
      "wilson_95": [
        0.8409635520065142,
        0.956244511853529
      ]
    },
    "umbral_b3": 0.98,
    "veredicto": "CUMPLE"
  },
  "regla_ausencia": {
    "distribucion": {
      "MATCH": 134,
      "NON_MATCH": 165,
      "UNCERTAIN": 0
    },
    "por_candado": {
      "g_contenido": {
        "MATCH": 29,
        "NON_MATCH": 70,
        "UNCERTAIN": 0,
        "total": 99
      },
      "g_envase": {
        "MATCH": 133,
        "NON_MATCH": 162,
        "UNCERTAIN": 0,
        "total": 295
      },
      "g_marca": {
        "MATCH": 0,
        "NON_MATCH": 0,
        "UNCERTAIN": 0,
        "total": 0
      },
      "g_pack": {
        "MATCH": 17,
        "NON_MATCH": 44,
        "UNCERTAIN": 0,
        "total": 61
      }
    },
    "total_con_algun_u": 299
  }
}
```
