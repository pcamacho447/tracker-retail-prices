# Métricas de Referencia — División: `test`

- **Fecha:** 2026-11-25
- **Línea base:** `v0-2026-11-16`

## Resumen de Criterios

| Criterio | Subcriterio | Casos / Efectivo | Errores | Estimación | Wilson 95% | Dictamen |
|---|---|---:|---:|---:|---|---|

| **A1** | Cero NON_MATCH en N1/N2 | — | 21 | — | — | **NO CUMPLE** |
| **A2** | Nivel `N1` (ponderada estricta) | 206 / 134.4 | 17 | 96.10% | [91.3%, 98.3%] | **NO CUMPLE** |
| **A2** | Nivel `N2` (ponderada estricta) | 207 / 141.7 | 6 | 98.16% | [94.4%, 99.4%] | **NO CUMPLE** |
| **B1** | F1 `marca` | 170 | 0 | 100.00% | [97.8%, 100.0%] | **CUMPLE** |
| **B1** | F1 `unidades` | 148 | 37 | 75.00% | [67.5%, 81.3%] | **NO CUMPLE** |
| **B1** | F1 `contenido_total` | 148 | 15 | 89.86% | [84.0%, 93.8%] | **NO CUMPLE** |
| **B1** | F1 `unidad_medida` | 148 | 6 | 95.95% | [91.4%, 98.1%] | **NO CUMPLE** |
| **B1** | F1 `presentacion` | 0 | — | no medido: la etiqueta no la pone el propietario | — | **EVIDENCIA INSUFICIENTE** |
| **B2** | Falsos conflictos en MATCH | 428 | 24 | 5.61% | [3.8%, 8.2%] | **NO CUMPLE** |
| **B3** | Recall del blocking (Z1/Z2 ponderado) | 213 | 23 | 99.36% | [96.0%, 99.9%] | **CUMPLE** |

## Precisión por Nivel Automático (A2)

| Nivel | Variante | Modo | Casos / n_eff | Aciertos | Errores | Precisión | Wilson 95% |
|---|---|---|---:|---:|---:|---:|---|
| `N1` | Estricta (UNC=error) | Sin pesos | 206 | 189 | 17 | 91.75% | [87.2%, 94.8%] |
| `N1` | Estricta (UNC=error) | Ponderada | 134.4 | — | — | 96.10% | [91.3%, 98.3%] |
| `N1` | Sin UNCERTAIN | Sin pesos | 204 | 189 | 15 | 92.65% | [88.2%, 95.5%] |
| `N1` | Sin UNCERTAIN | Ponderada | 133.5 | — | — | 96.47% | [91.8%, 98.5%] |
| `N2` | Estricta (UNC=error) | Sin pesos | 207 | 201 | 6 | 97.10% | [93.8%, 98.7%] |
| `N2` | Estricta (UNC=error) | Ponderada | 141.7 | — | — | 98.16% | [94.4%, 99.4%] |
| `N2` | Sin UNCERTAIN | Sin pesos | 207 | 201 | 6 | 97.10% | [93.8%, 98.7%] |
| `N2` | Sin UNCERTAIN | Ponderada | 141.7 | — | — | 98.16% | [94.4%, 99.4%] |

## Extracción de Nombres (F1 / B1)

| Atributo | Casos | Aciertos | Errores | Acierto (Wilson 95%) | Cobertura | Afirmado Incorrecto | Dictamen |
|---|---:|---:|---:|---|---:|---:|---|
| `marca` | 170 | 170 | 0 | 100.00% [97.8%, 100.0%] | 100.0% | 0.00% | **CUMPLE** |
| `unidades` | 148 | 111 | 37 | 75.00% [67.5%, 81.3%] | 79.7% | 4.73% | **NO CUMPLE** |
| `contenido_total` | 148 | 133 | 15 | 89.86% [84.0%, 93.8%] | 98.8% | 9.46% | **NO CUMPLE** |
| `unidad_medida` | 148 | 142 | 6 | 95.95% [91.4%, 98.1%] | 98.8% | 3.38% | **NO CUMPLE** |

## Falsos Conflictos en Pares MATCH (B2) y Cobertura de Vetos

| Candado | MATCH Totales | En Conflicto (`c`) | Fracción | Wilson 95% |
|---|---:|---:|---:|---|
| `g_marca` | 428 | 12 | 2.80% | [1.6%, 4.8%] |
| `g_contenido` | 428 | 5 | 1.17% | [0.5%, 2.7%] |
| `g_pack` | 428 | 8 | 1.87% | [1.0%, 3.6%] |
| `g_envase` | 428 | 0 | 0.00% | [0.0%, 0.9%] |
| `g_cabeza` | 428 | 66 | 15.42% | [12.3%, 19.1%] |

| Atributo NON_MATCH | Candado | Casos NON_MATCH | Vetados (`c`) | Cobertura | Wilson 95% |
|---|---|---:|---:|---:|---|
| `contenido` | `g_contenido` | 74 | 57 | 77.03% | [66.3%, 85.1%] |
| `pack` | `g_pack` | 33 | 12 | 36.36% | [22.2%, 53.4%] |
| `presentacion` | `g_envase` | 20 | 6 | 30.00% | [14.5%, 51.9%] |

## Ordenadores (AUC en Z3–Z6), Fellegi-Sunter y Consistencia

- **AUC Z3–Z6** (MATCH=215, NON_MATCH=148): `tfidf`=0.9181 · `jw`=0.9211 · `jac`=0.9301 · `fs`=0.8064
- **Umbral Fellegi-Sunter (calibración):** `sin umbral`
- **Regla de la ausencia (algún candado `u`):** total=403 → {'MATCH': 279, 'NON_MATCH': 122, 'UNCERTAIN': 2}
- **Consistencia a ciegas (primera pasada pares):** repeticiones=60 · kappa=0.8630

## JSON Completo

```json
{
  "A1": {
    "dictamen": "NO CUMPLE",
    "errores_por_atributo": {
      "contenido": 1,
      "otro": 5,
      "pack": 4,
      "tipo": 1,
      "variante": 10
    },
    "pares_non_match_aprobados": 21,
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
            "n_efectivo": 134.38811865132243,
            "n_evaluados": 206,
            "p": 0.960958296221191,
            "veredicto": "NO CUMPLE",
            "wilson_95": [
              0.9134100803469128,
              0.9828860570158301
            ]
          },
          "sin_pesos": {
            "aciertos": 189,
            "errores": 17,
            "n": 206,
            "p": 0.9174757281553398,
            "wilson_95": [
              0.8718270948779163,
              0.9478393376610306
            ]
          }
        },
        "n_efectivo": 134.38811865132243,
        "n_evaluados": 206,
        "p_ponderada": 0.960958296221191,
        "por_categoria": {
          "alimentos": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 77.24924763283072,
                "n_evaluados": 105,
                "p": 0.9626184756975203,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8939598427374552,
                  0.987446442271413
                ]
              },
              "sin_pesos": {
                "aciertos": 97,
                "errores": 8,
                "n": 105,
                "p": 0.9238095238095239,
                "wilson_95": [
                  0.8568137675202285,
                  0.9608893477702845
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 77.24924763283072,
                "n_evaluados": 105,
                "p": 0.9626184756975203,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8939598427374552,
                  0.987446442271413
                ]
              },
              "sin_pesos": {
                "aciertos": 97,
                "errores": 8,
                "n": 105,
                "p": 0.9238095238095239,
                "wilson_95": [
                  0.8568137675202285,
                  0.9608893477702845
                ]
              }
            }
          },
          "higiene": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 26.95176960298514,
                "n_evaluados": 38,
                "p": 0.9382831625607925,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.7825455974798581,
                  0.984668975310782
                ]
              },
              "sin_pesos": {
                "aciertos": 35,
                "errores": 3,
                "n": 38,
                "p": 0.9210526315789473,
                "wilson_95": [
                  0.7920062841024803,
                  0.9727854047051169
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 26.95176960298514,
                "n_evaluados": 38,
                "p": 0.9382831625607925,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.7825455974798581,
                  0.984668975310782
                ]
              },
              "sin_pesos": {
                "aciertos": 35,
                "errores": 3,
                "n": 38,
                "p": 0.9210526315789473,
                "wilson_95": [
                  0.7920062841024803,
                  0.9727854047051169
                ]
              }
            }
          },
          "limpieza": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 21.430218294819138,
                "n_evaluados": 38,
                "p": 0.9738934169278998,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8067071246141593,
                  0.9970099617089416
                ]
              },
              "sin_pesos": {
                "aciertos": 35,
                "errores": 3,
                "n": 38,
                "p": 0.9210526315789473,
                "wilson_95": [
                  0.7920062841024803,
                  0.9727854047051169
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 20.675354815002187,
                "n_evaluados": 37,
                "p": 0.9975340354482405,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8391860173434157,
                  0.9999681111545665
                ]
              },
              "sin_pesos": {
                "aciertos": 35,
                "errores": 2,
                "n": 37,
                "p": 0.9459459459459459,
                "wilson_95": [
                  0.822953455158113,
                  0.9850490233016582
                ]
              }
            }
          },
          "mascotas": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 18.446659754283484,
                "n_evaluados": 25,
                "p": 0.9766715858780792,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.7911871657133986,
                  0.9978429631186512
                ]
              },
              "sin_pesos": {
                "aciertos": 22,
                "errores": 3,
                "n": 25,
                "p": 0.88,
                "wilson_95": [
                  0.7004420590811532,
                  0.9583318288209496
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 17.835294360755586,
                "n_evaluados": 24,
                "p": 0.9971604079740379,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8181481358188427,
                  0.9999635178700372
                ]
              },
              "sin_pesos": {
                "aciertos": 22,
                "errores": 2,
                "n": 24,
                "p": 0.9166666666666666,
                "wilson_95": [
                  0.7415119762950233,
                  0.9768411849122034
                ]
              }
            }
          }
        },
        "por_pareja": {
          "marketplace": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 22.987491808827027,
                "n_evaluados": 23,
                "p": 0.7391150442477876,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.5352270034435428,
                  0.8745285016822618
                ]
              },
              "sin_pesos": {
                "aciertos": 17,
                "errores": 6,
                "n": 23,
                "p": 0.7391304347826086,
                "wilson_95": [
                  0.5352999499700668,
                  0.8745138402805501
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 22.987491808827027,
                "n_evaluados": 23,
                "p": 0.7391150442477876,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.5352270034435428,
                  0.8745285016822618
                ]
              },
              "sin_pesos": {
                "aciertos": 17,
                "errores": 6,
                "n": 23,
                "p": 0.7391304347826086,
                "wilson_95": [
                  0.5352999499700668,
                  0.8745138402805501
                ]
              }
            }
          },
          "metro-wong": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 57.88152094341682,
                "n_evaluados": 63,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.9377629062594619,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 63,
                "errores": 0,
                "n": 63,
                "p": 1.0,
                "wilson_95": [
                  0.9425287995566037,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 57.88152094341682,
                "n_evaluados": 63,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.9377629062594619,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 63,
                "errores": 0,
                "n": 63,
                "p": 1.0,
                "wilson_95": [
                  0.9425287995566037,
                  1.0
                ]
              }
            }
          },
          "plazavea-cencosud": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 112.6041174709698,
                "n_evaluados": 120,
                "p": 0.9066733122886375,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8387465640872744,
                  0.9477683188950896
                ]
              },
              "sin_pesos": {
                "aciertos": 109,
                "errores": 11,
                "n": 120,
                "p": 0.9083333333333333,
                "wilson_95": [
                  0.8432915296559418,
                  0.9480428173815438
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 111.0485320723149,
                "n_evaluados": 118,
                "p": 0.9153732093988419,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8487305696088887,
                  0.9542390325826926
                ]
              },
              "sin_pesos": {
                "aciertos": 109,
                "errores": 9,
                "n": 118,
                "p": 0.923728813559322,
                "wilson_95": [
                  0.8613819046550341,
                  0.9593567906803934
                ]
              }
            }
          }
        },
        "sin_uncertain": {
          "ponderada": {
            "n_efectivo": 133.47963110775268,
            "n_evaluados": 204,
            "p": 0.9647262040844207,
            "veredicto": "NO CUMPLE",
            "wilson_95": [
              0.9182450471850503,
              0.9852065973109503
            ]
          },
          "sin_pesos": {
            "aciertos": 189,
            "errores": 15,
            "n": 204,
            "p": 0.9264705882352942,
            "wilson_95": [
              0.8822396878444922,
              0.954936883839294
            ]
          }
        },
        "veredicto": "NO CUMPLE"
      },
      "N2": {
        "estricta": {
          "ponderada": {
            "n_efectivo": 141.67511680773063,
            "n_evaluados": 207,
            "p": 0.9815516805078667,
            "veredicto": "NO CUMPLE",
            "wilson_95": [
              0.9435483441150637,
              0.9941302710099585
            ]
          },
          "sin_pesos": {
            "aciertos": 201,
            "errores": 6,
            "n": 207,
            "p": 0.9710144927536232,
            "wilson_95": [
              0.9382161542613101,
              0.9866493870541919
            ]
          }
        },
        "n_efectivo": 141.67511680773063,
        "n_evaluados": 207,
        "p_ponderada": 0.9815516805078667,
        "por_categoria": {
          "alimentos": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 89.54407676263793,
                "n_evaluados": 127,
                "p": 0.985441623468289,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.9340259169701944,
                  0.9969195810855881
                ]
              },
              "sin_pesos": {
                "aciertos": 125,
                "errores": 2,
                "n": 127,
                "p": 0.984251968503937,
                "wilson_95": [
                  0.944398360473109,
                  0.9956706440431884
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 89.54407676263793,
                "n_evaluados": 127,
                "p": 0.985441623468289,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.9340259169701944,
                  0.9969195810855881
                ]
              },
              "sin_pesos": {
                "aciertos": 125,
                "errores": 2,
                "n": 127,
                "p": 0.984251968503937,
                "wilson_95": [
                  0.944398360473109,
                  0.9956706440431884
                ]
              }
            }
          },
          "higiene": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 26.504225185845872,
                "n_evaluados": 32,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8734100416785294,
                  0.9999999999999999
                ]
              },
              "sin_pesos": {
                "aciertos": 32,
                "errores": 0,
                "n": 32,
                "p": 1.0,
                "wilson_95": [
                  0.8928208002353198,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 26.504225185845872,
                "n_evaluados": 32,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8734100416785294,
                  0.9999999999999999
                ]
              },
              "sin_pesos": {
                "aciertos": 32,
                "errores": 0,
                "n": 32,
                "p": 1.0,
                "wilson_95": [
                  0.8928208002353198,
                  1.0
                ]
              }
            }
          },
          "limpieza": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 25.217060661326123,
                "n_evaluados": 29,
                "p": 0.9403316163477085,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.7781699090838862,
                  0.9860719900433658
                ]
              },
              "sin_pesos": {
                "aciertos": 26,
                "errores": 3,
                "n": 29,
                "p": 0.896551724137931,
                "wilson_95": [
                  0.7361491875205077,
                  0.9641851089287603
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 25.217060661326123,
                "n_evaluados": 29,
                "p": 0.9403316163477085,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.7781699090838862,
                  0.9860719900433658
                ]
              },
              "sin_pesos": {
                "aciertos": 26,
                "errores": 3,
                "n": 29,
                "p": 0.896551724137931,
                "wilson_95": [
                  0.7361491875205077,
                  0.9641851089287603
                ]
              }
            }
          },
          "mascotas": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 10.703703703703702,
                "n_evaluados": 11,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.735894400709026,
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
                "n_efectivo": 10.703703703703702,
                "n_evaluados": 11,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.735894400709026,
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
          "otros": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 8.0,
                "n_evaluados": 8,
                "p": 0.875,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.5291118149439162,
                  0.9775825088000281
                ]
              },
              "sin_pesos": {
                "aciertos": 7,
                "errores": 1,
                "n": 8,
                "p": 0.875,
                "wilson_95": [
                  0.5291118149439162,
                  0.9775825088000281
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 8.0,
                "n_evaluados": 8,
                "p": 0.875,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.5291118149439162,
                  0.9775825088000281
                ]
              },
              "sin_pesos": {
                "aciertos": 7,
                "errores": 1,
                "n": 8,
                "p": 0.875,
                "wilson_95": [
                  0.5291118149439162,
                  0.9775825088000281
                ]
              }
            }
          }
        },
        "por_pareja": {
          "metro-wong": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 42.656346749226,
                "n_evaluados": 43,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.9173840823409868,
                  0.9999999999999999
                ]
              },
              "sin_pesos": {
                "aciertos": 43,
                "errores": 0,
                "n": 43,
                "p": 1.0,
                "wilson_95": [
                  0.9179901955865446,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 42.656346749226,
                "n_evaluados": 43,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.9173840823409868,
                  0.9999999999999999
                ]
              },
              "sin_pesos": {
                "aciertos": 43,
                "errores": 0,
                "n": 43,
                "p": 1.0,
                "wilson_95": [
                  0.9179901955865446,
                  1.0
                ]
              }
            }
          },
          "plazavea-cencosud": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 52.288408302870494,
                "n_evaluados": 62,
                "p": 0.9227261552749647,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8181854030063964,
                  0.9694051941634165
                ]
              },
              "sin_pesos": {
                "aciertos": 56,
                "errores": 6,
                "n": 62,
                "p": 0.9032258064516129,
                "wilson_95": [
                  0.8045118129142941,
                  0.9548881282404698
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 52.288408302870494,
                "n_evaluados": 62,
                "p": 0.9227261552749647,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8181854030063964,
                  0.9694051941634165
                ]
              },
              "sin_pesos": {
                "aciertos": 56,
                "errores": 6,
                "n": 62,
                "p": 0.9032258064516129,
                "wilson_95": [
                  0.8045118129142941,
                  0.9548881282404698
                ]
              }
            }
          },
          "tottus-otras": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 90.27087653172761,
                "n_evaluados": 102,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.9591821957829728,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 102,
                "errores": 0,
                "n": 102,
                "p": 1.0,
                "wilson_95": [
                  0.9637055373017458,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 90.27087653172761,
                "n_evaluados": 102,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.9591821957829728,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 102,
                "errores": 0,
                "n": 102,
                "p": 1.0,
                "wilson_95": [
                  0.9637055373017458,
                  1.0
                ]
              }
            }
          }
        },
        "sin_uncertain": {
          "ponderada": {
            "n_efectivo": 141.67511680773063,
            "n_evaluados": 207,
            "p": 0.9815516805078667,
            "veredicto": "NO CUMPLE",
            "wilson_95": [
              0.9435483441150637,
              0.9941302710099585
            ]
          },
          "sin_pesos": {
            "aciertos": 201,
            "errores": 6,
            "n": 207,
            "p": 0.9710144927536232,
            "wilson_95": [
              0.9382161542613101,
              0.9866493870541919
            ]
          }
        },
        "veredicto": "NO CUMPLE"
      }
    }
  },
  "F1": {
    "distribucion_al_peso": {
      "false": 148,
      "null": 16,
      "true": 6
    },
    "distribucion_combo": {
      "false": 154,
      "true": 16
    },
    "n_etiquetados": 170,
    "n_total": 170,
    "por_atributo": {
      "contenido_total": {
        "acierto": {
          "p": 0.8986486486486487,
          "wilson_95": [
            0.8395127577285529,
            0.9376136007072416
          ]
        },
        "aciertos": 133,
        "afirmado_incorrecto": {
          "incorrectos": 14,
          "n": 148,
          "p": 0.0945945945945946,
          "wilson_95": [
            0.05718575516862419,
            0.15251625320175421
          ]
        },
        "cobertura": {
          "afirmados": 84,
          "n_conocidos": 85,
          "p": 0.9882352941176471,
          "wilson_95": [
            0.9363282905147914,
            0.9979202128883218
          ]
        },
        "errores": 15,
        "n": 148,
        "umbral_b1": 0.98,
        "veredicto": "NO CUMPLE"
      },
      "marca": {
        "acierto": {
          "p": 1.0,
          "wilson_95": [
            0.9779025158554434,
            0.9999999999999999
          ]
        },
        "aciertos": 170,
        "afirmado_incorrecto": {
          "incorrectos": 0,
          "n": 170,
          "p": 0.0,
          "wilson_95": [
            0.0,
            0.022097484144556447
          ]
        },
        "cobertura": {
          "afirmados": 170,
          "n_conocidos": 170,
          "p": 1.0,
          "wilson_95": [
            0.9779025158554434,
            0.9999999999999999
          ]
        },
        "errores": 0,
        "n": 170,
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
          "p": 0.9594594594594594,
          "wilson_95": [
            0.9143814303503833,
            0.9812896268298544
          ]
        },
        "aciertos": 142,
        "afirmado_incorrecto": {
          "incorrectos": 5,
          "n": 148,
          "p": 0.033783783783783786,
          "wilson_95": [
            0.014515094894459398,
            0.07664221473147576
          ]
        },
        "cobertura": {
          "afirmados": 84,
          "n_conocidos": 85,
          "p": 0.9882352941176471,
          "wilson_95": [
            0.9363282905147914,
            0.9979202128883218
          ]
        },
        "errores": 6,
        "n": 148,
        "umbral_b1": 0.98,
        "veredicto": "NO CUMPLE"
      },
      "unidades": {
        "acierto": {
          "p": 0.75,
          "wilson_95": [
            0.6745116951432933,
            0.8128387330283066
          ]
        },
        "aciertos": 111,
        "afirmado_incorrecto": {
          "incorrectos": 7,
          "n": 148,
          "p": 0.0472972972972973,
          "wilson_95": [
            0.023096998366517914,
            0.0944035776470713
          ]
        },
        "cobertura": {
          "afirmados": 118,
          "n_conocidos": 148,
          "p": 0.7972972972972973,
          "wilson_95": [
            0.7253921218545935,
            0.8541597386737957
          ]
        },
        "errores": 37,
        "n": 148,
        "umbral_b1": 0.97,
        "veredicto": "NO CUMPLE"
      }
    },
    "por_tienda": {
      "marketplace": {
        "contenido_total": {
          "acierto": {
            "p": 0.9166666666666666,
            "wilson_95": [
              0.7415119762950233,
              0.9768411849122034
            ]
          },
          "aciertos": 22,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 24,
            "p": 0.08333333333333333,
            "wilson_95": [
              0.023158815087796658,
              0.2584880237049766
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
          "n": 24,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "marca": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.871271076371412,
              1.0
            ]
          },
          "aciertos": 26,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 26,
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.12872892362858793
            ]
          },
          "cobertura": {
            "afirmados": 26,
            "n_conocidos": 26,
            "p": 1.0,
            "wilson_95": [
              0.871271076371412,
              1.0
            ]
          },
          "errores": 0,
          "n": 26,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 0.9583333333333334,
            "wilson_95": [
              0.7975819334115467,
              0.9926065439164028
            ]
          },
          "aciertos": 23,
          "afirmado_incorrecto": {
            "incorrectos": 1,
            "n": 24,
            "p": 0.041666666666666664,
            "wilson_95": [
              0.007393456083597233,
              0.20241806658845338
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
          "errores": 1,
          "n": 24,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidades": {
          "acierto": {
            "p": 0.75,
            "wilson_95": [
              0.5510055583116656,
              0.8800063384126703
            ]
          },
          "aciertos": 18,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 24,
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.13797620655132792
            ]
          },
          "cobertura": {
            "afirmados": 18,
            "n_conocidos": 24,
            "p": 0.75,
            "wilson_95": [
              0.5510055583116656,
              0.8800063384126703
            ]
          },
          "errores": 6,
          "n": 24,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      },
      "metro": {
        "contenido_total": {
          "acierto": {
            "p": 0.9166666666666666,
            "wilson_95": [
              0.7415119762950233,
              0.9768411849122034
            ]
          },
          "aciertos": 22,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 24,
            "p": 0.08333333333333333,
            "wilson_95": [
              0.023158815087796658,
              0.2584880237049766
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
          "errores": 2,
          "n": 24,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "marca": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8830301998708162,
              0.9999999999999999
            ]
          },
          "aciertos": 29,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 29,
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.11696980012918376
            ]
          },
          "cobertura": {
            "afirmados": 29,
            "n_conocidos": 29,
            "p": 1.0,
            "wilson_95": [
              0.8830301998708162,
              0.9999999999999999
            ]
          },
          "errores": 0,
          "n": 29,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidad_medida": {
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
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.13797620655132792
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
          "errores": 0,
          "n": 24,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidades": {
          "acierto": {
            "p": 0.6666666666666666,
            "wilson_95": [
              0.46706316684738447,
              0.8202780976355061
            ]
          },
          "aciertos": 16,
          "afirmado_incorrecto": {
            "incorrectos": 1,
            "n": 24,
            "p": 0.041666666666666664,
            "wilson_95": [
              0.007393456083597233,
              0.20241806658845338
            ]
          },
          "cobertura": {
            "afirmados": 17,
            "n_conocidos": 24,
            "p": 0.7083333333333334,
            "wilson_95": [
              0.5083230617667995,
              0.8508535188368138
            ]
          },
          "errores": 8,
          "n": 24,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      },
      "plazavea": {
        "contenido_total": {
          "acierto": {
            "p": 0.8888888888888888,
            "wilson_95": [
              0.7468519127209039,
              0.955933597303301
            ]
          },
          "aciertos": 32,
          "afirmado_incorrecto": {
            "incorrectos": 4,
            "n": 36,
            "p": 0.1111111111111111,
            "wilson_95": [
              0.04406640269669905,
              0.253148087279096
            ]
          },
          "cobertura": {
            "afirmados": 22,
            "n_conocidos": 22,
            "p": 1.0,
            "wilson_95": [
              0.8513451233948545,
              1.0
            ]
          },
          "errores": 4,
          "n": 36,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "marca": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.9179901955865446,
              1.0
            ]
          },
          "aciertos": 43,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 43,
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.08200980441345543
            ]
          },
          "cobertura": {
            "afirmados": 43,
            "n_conocidos": 43,
            "p": 1.0,
            "wilson_95": [
              0.9179901955865446,
              1.0
            ]
          },
          "errores": 0,
          "n": 43,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 0.9722222222222222,
            "wilson_95": [
              0.8583028121147521,
              0.9950795929146393
            ]
          },
          "aciertos": 35,
          "afirmado_incorrecto": {
            "incorrectos": 1,
            "n": 36,
            "p": 0.027777777777777776,
            "wilson_95": [
              0.004920407085360526,
              0.1416971878852477
            ]
          },
          "cobertura": {
            "afirmados": 22,
            "n_conocidos": 22,
            "p": 1.0,
            "wilson_95": [
              0.8513451233948545,
              1.0
            ]
          },
          "errores": 1,
          "n": 36,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidades": {
          "acierto": {
            "p": 0.8055555555555556,
            "wilson_95": [
              0.649719568678599,
              0.9024690463404192
            ]
          },
          "aciertos": 29,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 36,
            "p": 0.05555555555555555,
            "wilson_95": [
              0.015369986525553617,
              0.18144657344678355
            ]
          },
          "cobertura": {
            "afirmados": 31,
            "n_conocidos": 36,
            "p": 0.8611111111111112,
            "wilson_95": [
              0.7134046947289879,
              0.9391818502934882
            ]
          },
          "errores": 7,
          "n": 36,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      },
      "tottus": {
        "contenido_total": {
          "acierto": {
            "p": 0.9024390243902439,
            "wilson_95": [
              0.7745231856818329,
              0.9614029153702623
            ]
          },
          "aciertos": 37,
          "afirmado_incorrecto": {
            "incorrectos": 3,
            "n": 41,
            "p": 0.07317073170731707,
            "wilson_95": [
              0.02519783043757287,
              0.19427448662838706
            ]
          },
          "cobertura": {
            "afirmados": 26,
            "n_conocidos": 27,
            "p": 0.9629629629629629,
            "wilson_95": [
              0.8171653389987218,
              0.9934318540919532
            ]
          },
          "errores": 4,
          "n": 41,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "marca": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.9179901955865446,
              1.0
            ]
          },
          "aciertos": 43,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 43,
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.08200980441345543
            ]
          },
          "cobertura": {
            "afirmados": 43,
            "n_conocidos": 43,
            "p": 1.0,
            "wilson_95": [
              0.9179901955865446,
              1.0
            ]
          },
          "errores": 0,
          "n": 43,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 0.926829268292683,
            "wilson_95": [
              0.8057255133716131,
              0.9748021695624273
            ]
          },
          "aciertos": 38,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 41,
            "p": 0.04878048780487805,
            "wilson_95": [
              0.013480945243651773,
              0.16138978994036302
            ]
          },
          "cobertura": {
            "afirmados": 26,
            "n_conocidos": 27,
            "p": 0.9629629629629629,
            "wilson_95": [
              0.8171653389987218,
              0.9934318540919532
            ]
          },
          "errores": 3,
          "n": 41,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidades": {
          "acierto": {
            "p": 0.8048780487804879,
            "wilson_95": [
              0.6598641468537585,
              0.897655626670556
            ]
          },
          "aciertos": 33,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 41,
            "p": 0.04878048780487805,
            "wilson_95": [
              0.013480945243651773,
              0.16138978994036302
            ]
          },
          "cobertura": {
            "afirmados": 35,
            "n_conocidos": 41,
            "p": 0.8536585365853658,
            "wilson_95": [
              0.7155654182993241,
              0.9311575189888808
            ]
          },
          "errores": 8,
          "n": 41,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      },
      "wong": {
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
            "incorrectos": 3,
            "n": 23,
            "p": 0.13043478260869565,
            "wilson_95": [
              0.04537659058182972,
              0.32127482448539857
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
          "errores": 3,
          "n": 23,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "marca": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8830301998708162,
              0.9999999999999999
            ]
          },
          "aciertos": 29,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 29,
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.11696980012918376
            ]
          },
          "cobertura": {
            "afirmados": 29,
            "n_conocidos": 29,
            "p": 1.0,
            "wilson_95": [
              0.8830301998708162,
              0.9999999999999999
            ]
          },
          "errores": 0,
          "n": 29,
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
            "incorrectos": 1,
            "n": 23,
            "p": 0.043478260869565216,
            "wilson_95": [
              0.007716666057951335,
              0.2099115525545071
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
          "n": 23,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidades": {
          "acierto": {
            "p": 0.6521739130434783,
            "wilson_95": [
              0.4489033522338618,
              0.8118872415619854
            ]
          },
          "aciertos": 15,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 23,
            "p": 0.08695652173913043,
            "wilson_95": [
              0.024180004265691737,
              0.26795981257415163
            ]
          },
          "cobertura": {
            "afirmados": 17,
            "n_conocidos": 23,
            "p": 0.7391304347826086,
            "wilson_95": [
              0.5352999499700668,
              0.8745138402805501
            ]
          },
          "errores": 8,
          "n": 23,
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
      "detectados_en_c": 57,
      "n_non_match": 74,
      "p": 0.7702702702702703,
      "wilson_95": [
        0.6625368542964842,
        0.8513281294135184
      ]
    },
    "pack": {
      "candado": "g_pack",
      "detectados_en_c": 12,
      "n_non_match": 33,
      "p": 0.36363636363636365,
      "wilson_95": [
        0.22187178144210248,
        0.5338382182894987
      ]
    },
    "presentacion": {
      "candado": "g_envase",
      "detectados_en_c": 6,
      "n_non_match": 20,
      "p": 0.3,
      "wilson_95": [
        0.14547724402157294,
        0.518972820052479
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
        "MATCH": 236,
        "NON_MATCH": 68,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 29,
          "marca": 4,
          "otro": 3,
          "pack": 17,
          "presentacion": 10,
          "tipo": 8,
          "variante": 45
        },
        "atributos_uncertain": {},
        "total": 304
      },
      "higiene": {
        "MATCH": 75,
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
        "total": 104
      },
      "limpieza": {
        "MATCH": 70,
        "NON_MATCH": 31,
        "UNCERTAIN": 1,
        "atributos_non_match": {
          "contenido": 17,
          "otro": 8,
          "pack": 6,
          "presentacion": 3,
          "tipo": 7,
          "variante": 15
        },
        "atributos_uncertain": {
          "contenido": 1,
          "marca": 1,
          "pack": 1,
          "presentacion": 1,
          "tipo": 1,
          "variante": 1
        },
        "total": 102
      },
      "mascotas": {
        "MATCH": 40,
        "NON_MATCH": 36,
        "UNCERTAIN": 1,
        "atributos_non_match": {
          "contenido": 15,
          "otro": 1,
          "pack": 5,
          "presentacion": 3,
          "tipo": 4,
          "variante": 32
        },
        "atributos_uncertain": {
          "contenido": 1,
          "marca": 1,
          "pack": 1,
          "presentacion": 1,
          "tipo": 1,
          "variante": 1
        },
        "total": 77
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
        "MATCH": 111,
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
        "total": 137
      },
      "plazavea-cencosud": {
        "MATCH": 186,
        "NON_MATCH": 61,
        "UNCERTAIN": 2,
        "atributos_non_match": {
          "contenido": 22,
          "marca": 3,
          "otro": 11,
          "pack": 11,
          "presentacion": 6,
          "tipo": 6,
          "variante": 34
        },
        "atributos_uncertain": {
          "contenido": 2,
          "marca": 2,
          "pack": 2,
          "presentacion": 2,
          "tipo": 2,
          "variante": 2
        },
        "total": 249
      },
      "tottus-otras": {
        "MATCH": 109,
        "NON_MATCH": 76,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 43,
          "marca": 1,
          "otro": 5,
          "pack": 16,
          "presentacion": 11,
          "tipo": 14,
          "variante": 61
        },
        "atributos_uncertain": {},
        "total": 185
      }
    },
    "por_zona": {
      "Z1": {
        "MATCH": 189,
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
        "total": 206
      },
      "Z2": {
        "MATCH": 24,
        "NON_MATCH": 7,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 5,
          "marca": 2,
          "pack": 3,
          "presentacion": 3,
          "tipo": 1,
          "variante": 4
        },
        "atributos_uncertain": {},
        "total": 31
      },
      "Z3": {
        "MATCH": 201,
        "NON_MATCH": 6,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "otro": 4,
          "pack": 1,
          "variante": 1
        },
        "atributos_uncertain": {},
        "total": 207
      },
      "Z4": {
        "MATCH": 14,
        "NON_MATCH": 64,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 13,
          "otro": 8,
          "pack": 7,
          "presentacion": 4,
          "tipo": 8,
          "variante": 51
        },
        "atributos_uncertain": {},
        "total": 78
      },
      "Z5": {
        "MATCH": 0,
        "NON_MATCH": 63,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 48,
          "otro": 5,
          "pack": 16,
          "presentacion": 9,
          "tipo": 7,
          "variante": 36
        },
        "atributos_uncertain": {},
        "total": 63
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
      "MATCH": 428,
      "NON_MATCH": 170,
      "UNCERTAIN": 2,
      "atributos_uncertain": {
        "contenido": 2,
        "marca": 2,
        "pack": 2,
        "presentacion": 2,
        "tipo": 2,
        "variante": 2
      },
      "n": 600
    }
  },
  "division": "test",
  "falsos_conflictos": {
    "con_algun_conflicto": 24,
    "n_match": 428,
    "ponderada": {
      "n_efectivo": 83.54606748163036,
      "p": 0.014982577856298567,
      "wilson_95": [
        0.0030870329273148256,
        0.06951978027171402
      ]
    },
    "por_candado": {
      "g_cabeza": {
        "en_conflicto": 66,
        "n_match": 428,
        "p": 0.1542056074766355,
        "wilson_95": [
          0.12308115676273702,
          0.19148210734163867
        ]
      },
      "g_contenido": {
        "en_conflicto": 5,
        "n_match": 428,
        "p": 0.011682242990654205,
        "wilson_95": [
          0.004999995486614733,
          0.0270521815256455
        ]
      },
      "g_envase": {
        "en_conflicto": 0,
        "n_match": 428,
        "p": 0.0,
        "wilson_95": [
          0.0,
          0.008895530529299957
        ]
      },
      "g_marca": {
        "en_conflicto": 12,
        "n_match": 428,
        "p": 0.028037383177570093,
        "wilson_95": [
          0.01610995808620229,
          0.04836152400220234
        ]
      },
      "g_pack": {
        "en_conflicto": 8,
        "n_match": 428,
        "p": 0.018691588785046728,
        "wilson_95": [
          0.009501077910448645,
          0.036445086991587765
        ]
      }
    },
    "sin_pesos": {
      "p": 0.056074766355140186,
      "wilson_95": [
        0.037968375459429694,
        0.08207905818807962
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
    "acuerdo": 337,
    "adjudicacion": 44,
    "pendiente": 0,
    "primera": 219
  },
  "ordenadores_auc": {
    "fs": 0.8063796354494029,
    "jac": 0.9301068510370836,
    "jw": 0.9210716530483972,
    "n_match_z3_z6": 215,
    "n_non_match_z3_z6": 148,
    "tfidf": 0.9180703959773727
  },
  "pendientes": {
    "desacuerdo": 0,
    "falta_respuesta": 0
  },
  "recall_blocking": {
    "en_blocking": 190,
    "n_match_z1_z2": 213,
    "ponderada": {
      "n_efectivo": 132.73632246286658,
      "p": 0.9935791234943036,
      "wilson_95": [
        0.9604048561627995,
        0.9989880560999261
      ]
    },
    "sin_pesos": {
      "p": 0.892018779342723,
      "wilson_95": [
        0.8431858764377652,
        0.926962050354314
      ]
    },
    "umbral_b3": 0.98,
    "veredicto": "CUMPLE"
  },
  "regla_ausencia": {
    "distribucion": {
      "MATCH": 279,
      "NON_MATCH": 122,
      "UNCERTAIN": 2
    },
    "por_candado": {
      "g_contenido": {
        "MATCH": 61,
        "NON_MATCH": 38,
        "UNCERTAIN": 1,
        "total": 100
      },
      "g_envase": {
        "MATCH": 276,
        "NON_MATCH": 121,
        "UNCERTAIN": 2,
        "total": 399
      },
      "g_marca": {
        "MATCH": 0,
        "NON_MATCH": 1,
        "UNCERTAIN": 0,
        "total": 1
      },
      "g_pack": {
        "MATCH": 36,
        "NON_MATCH": 34,
        "UNCERTAIN": 1,
        "total": 71
      }
    },
    "total_con_algun_u": 403
  }
}
```
