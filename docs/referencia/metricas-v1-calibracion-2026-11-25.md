# Métricas de Referencia — División: `calibracion`

- **Fecha:** 2026-11-25
- **Línea base:** `v1.0.0+9fee9d8a84a8`

## Resumen de Criterios

| Criterio | Subcriterio | Casos / Efectivo | Errores | Estimación | Wilson 95% | Dictamen |
|---|---|---:|---:|---:|---|---|
| **A1** | Cero NON_MATCH en N1/N2 | — | 2 | — | — | **NO CUMPLE** |
| **A2** | Nivel `N1` (ponderada estricta) | 34 / 16.3 | 2 | 96.20% | [75.2%, 99.5%] | **NO CUMPLE** |
| **A2** | Nivel `N2` (ponderada estricta) | 29 / 21.2 | 0 | 100.00% | [84.7%, 100.0%] | **EVIDENCIA INSUFICIENTE** |
| **B1** | F1 `marca` | 80 | 1 | 98.75% | [93.3%, 99.8%] | **NO CUMPLE** |
| **B1** | F1 `unidades` | 60 | 6 | 90.00% | [79.9%, 95.3%] | **NO CUMPLE** |
| **B1** | F1 `contenido_total` | 60 | 4 | 93.33% | [84.1%, 97.4%] | **NO CUMPLE** |
| **B1** | F1 `unidad_medida` | 60 | 1 | 98.33% | [91.1%, 99.7%] | **NO CUMPLE** |
| **B1** | F1 `presentacion` | 0 | — | no medido: la etiqueta no la pone el propietario | — | **EVIDENCIA INSUFICIENTE** |
| **B2** | Falsos conflictos en MATCH (Z1/Z2 ponderado) | 50 | 7 | 4.91% | [0.9%, 23.3%] | **NO CUMPLE** |
| **B3** | Recall del blocking (Z1/Z2 ponderado) | 49 | 0 | 100.00% | [84.1%, 100.0%] | **CUMPLE** |

## Precisión por Nivel Automático (A2)

| Nivel | Variante | Modo | Casos / n_eff | Aciertos | Errores | Precisión | Wilson 95% |
|---|---|---|---:|---:|---:|---:|---|
| `N1` | Estricta (UNC=error) | Sin pesos | 34 | 32 | 2 | 94.12% | [80.9%, 98.4%] |
| `N1` | Estricta (UNC=error) | Ponderada | 16.3 | — | — | 96.20% | [75.2%, 99.5%] |
| `N1` | Sin UNCERTAIN | Sin pesos | 34 | 32 | 2 | 94.12% | [80.9%, 98.4%] |
| `N1` | Sin UNCERTAIN | Ponderada | 16.3 | — | — | 96.20% | [75.2%, 99.5%] |
| `N2` | Estricta (UNC=error) | Sin pesos | 29 | 29 | 0 | 100.00% | [88.3%, 100.0%] |
| `N2` | Estricta (UNC=error) | Ponderada | 21.2 | — | — | 100.00% | [84.7%, 100.0%] |
| `N2` | Sin UNCERTAIN | Sin pesos | 29 | 29 | 0 | 100.00% | [88.3%, 100.0%] |
| `N2` | Sin UNCERTAIN | Ponderada | 21.2 | — | — | 100.00% | [84.7%, 100.0%] |

## Extracción de Nombres (F1 / B1)

| Atributo | Casos | Aciertos | Errores | Acierto (Wilson 95%) | Cobertura | Afirmado Incorrecto | Dictamen |
|---|---:|---:|---:|---|---:|---:|---|
| `marca` | 80 | 79 | 1 | 98.75% [93.3%, 99.8%] | 100.0% | 1.25% | **NO CUMPLE** |
| `unidades` | 60 | 54 | 6 | 90.00% [79.9%, 95.3%] | 100.0% | 10.00% | **NO CUMPLE** |
| `contenido_total` | 60 | 56 | 4 | 93.33% [84.1%, 97.4%] | 100.0% | 6.67% | **NO CUMPLE** |
| `unidad_medida` | 60 | 59 | 1 | 98.33% [91.1%, 99.7%] | 100.0% | 1.67% | **NO CUMPLE** |

## Falsos Conflictos en Pares MATCH (B2) y Cobertura de Vetos

| Candado | MATCH Totales | En Conflicto (`c`) | Fracción | Wilson 95% |
|---|---:|---:|---:|---|
| `g_marca` | 101 | 3 | 2.97% | [1.0%, 8.4%] |
| `g_contenido` | 101 | 2 | 1.98% | [0.5%, 6.9%] |
| `g_pack` | 101 | 1 | 0.99% | [0.2%, 5.4%] |
| `g_envase` | 101 | 6 | 5.94% | [2.8%, 12.4%] |
| `g_cabeza` | 101 | 11 | 10.89% | [6.2%, 18.5%] |

| Atributo NON_MATCH | Candado | Casos NON_MATCH | Vetados (`c`) | Cobertura | Wilson 95% |
|---|---|---:|---:|---:|---|
| `contenido` | `g_contenido` | 55 | 40 | 72.73% | [59.8%, 82.7%] |
| `pack` | `g_pack` | 34 | 24 | 70.59% | [53.8%, 83.2%] |
| `presentacion` | `g_envase` | 12 | 5 | 41.67% | [19.3%, 68.0%] |

## Ordenadores (AUC en Z3–Z6), Fellegi-Sunter y Consistencia

- **AUC Z3–Z6** (MATCH=51, NON_MATCH=129): `tfidf`=0.8357 · `jw`=0.8238 · `jac`=0.8276 · `fs`=0.9292
- **Umbral Fellegi-Sunter (calibración):** `sin umbral`
- **Regla de la ausencia (algún candado `u`):** total=168 → {'MATCH': 67, 'NON_MATCH': 100, 'UNCERTAIN': 1}
- **Consistencia a ciegas (primera pasada pares):** repeticiones=60 · kappa=0.8630

## JSON Completo

```json
{
  "A1": {
    "dictamen": "NO CUMPLE",
    "errores_por_atributo": {
      "marca": 1,
      "variante": 2
    },
    "pares_non_match_aprobados": 2,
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
            "n_efectivo": 16.252606915194615,
            "n_evaluados": 34,
            "p": 0.9620473598859987,
            "veredicto": "NO CUMPLE",
            "wilson_95": [
              0.7521322529406325,
              0.995299769277799
            ]
          },
          "sin_pesos": {
            "aciertos": 32,
            "errores": 2,
            "n": 34,
            "p": 0.9411764705882353,
            "wilson_95": [
              0.8090639295407052,
              0.9837173449367485
            ]
          }
        },
        "n_efectivo": 16.252606915194615,
        "n_evaluados": 34,
        "p_ponderada": 0.9620473598859987,
        "por_categoria": {
          "alimentos": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 9.783946303104193,
                "n_evaluados": 24,
                "p": 0.9419788339080789,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.641482947776175,
                  0.9932573949207402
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
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 9.783946303104193,
                "n_evaluados": 24,
                "p": 0.9419788339080789,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.641482947776175,
                  0.9932573949207402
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
          },
          "higiene": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 5.1783664733926305,
                "n_evaluados": 7,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.5741093945572731,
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
                "n_efectivo": 5.1783664733926305,
                "n_evaluados": 7,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.5741093945572731,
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
          "limpieza": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 1.1101928281712534,
                "n_evaluados": 2,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.22420656647732973,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 2,
                "errores": 0,
                "n": 2,
                "p": 1.0,
                "wilson_95": [
                  0.34238022395464934,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 1.1101928281712534,
                "n_evaluados": 2,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.22420656647732973,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 2,
                "errores": 0,
                "n": 2,
                "p": 1.0,
                "wilson_95": [
                  0.34238022395464934,
                  1.0
                ]
              }
            }
          },
          "mascotas": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 1.0,
                "n_evaluados": 1,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.2065493117918027,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 1,
                "errores": 0,
                "n": 1,
                "p": 1.0,
                "wilson_95": [
                  0.2065493117918027,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 1.0,
                "n_evaluados": 1,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.2065493117918027,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 1,
                "errores": 0,
                "n": 1,
                "p": 1.0,
                "wilson_95": [
                  0.2065493117918027,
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
                "n_efectivo": 7.7076133223105545,
                "n_evaluados": 17,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6673794384888869,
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
                "n_efectivo": 7.7076133223105545,
                "n_evaluados": 17,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6673794384888869,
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
          },
          "plazavea-cencosud": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 12.989136437040358,
                "n_evaluados": 17,
                "p": 0.8987365478604475,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.6372733516942194,
                  0.9781824090359098
                ]
              },
              "sin_pesos": {
                "aciertos": 15,
                "errores": 2,
                "n": 17,
                "p": 0.8823529411764706,
                "wilson_95": [
                  0.6566364919396065,
                  0.9671202265340099
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 12.989136437040358,
                "n_evaluados": 17,
                "p": 0.8987365478604475,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.6372733516942194,
                  0.9781824090359098
                ]
              },
              "sin_pesos": {
                "aciertos": 15,
                "errores": 2,
                "n": 17,
                "p": 0.8823529411764706,
                "wilson_95": [
                  0.6566364919396065,
                  0.9671202265340099
                ]
              }
            }
          }
        },
        "sin_uncertain": {
          "ponderada": {
            "n_efectivo": 16.252606915194615,
            "n_evaluados": 34,
            "p": 0.9620473598859987,
            "veredicto": "NO CUMPLE",
            "wilson_95": [
              0.7521322529406325,
              0.995299769277799
            ]
          },
          "sin_pesos": {
            "aciertos": 32,
            "errores": 2,
            "n": 34,
            "p": 0.9411764705882353,
            "wilson_95": [
              0.8090639295407052,
              0.9837173449367485
            ]
          }
        },
        "veredicto": "NO CUMPLE"
      },
      "N2": {
        "estricta": {
          "ponderada": {
            "n_efectivo": 21.229042356330485,
            "n_evaluados": 29,
            "p": 1.0,
            "veredicto": "EVIDENCIA INSUFICIENTE",
            "wilson_95": [
              0.846773750357626,
              1.0
            ]
          },
          "sin_pesos": {
            "aciertos": 29,
            "errores": 0,
            "n": 29,
            "p": 1.0,
            "wilson_95": [
              0.8830301998708162,
              0.9999999999999999
            ]
          }
        },
        "n_efectivo": 21.229042356330485,
        "n_evaluados": 29,
        "p_ponderada": 1.0,
        "por_categoria": {
          "alimentos": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 18.990392529766723,
                "n_evaluados": 24,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8317500051951681,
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
                "n_efectivo": 18.990392529766723,
                "n_evaluados": 24,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8317500051951681,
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
          "higiene": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 2.1542975491888163,
                "n_evaluados": 3,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.35930371324550625,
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
                "n_efectivo": 2.1542975491888163,
                "n_evaluados": 3,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.35930371324550625,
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
          },
          "limpieza": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 1.0,
                "n_evaluados": 1,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.2065493117918027,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 1,
                "errores": 0,
                "n": 1,
                "p": 1.0,
                "wilson_95": [
                  0.2065493117918027,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 1.0,
                "n_evaluados": 1,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.2065493117918027,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 1,
                "errores": 0,
                "n": 1,
                "p": 1.0,
                "wilson_95": [
                  0.2065493117918027,
                  1.0
                ]
              }
            }
          },
          "mascotas": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 1.0,
                "n_evaluados": 1,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.2065493117918027,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 1,
                "errores": 0,
                "n": 1,
                "p": 1.0,
                "wilson_95": [
                  0.2065493117918027,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 1.0,
                "n_evaluados": 1,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.2065493117918027,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 1,
                "errores": 0,
                "n": 1,
                "p": 1.0,
                "wilson_95": [
                  0.2065493117918027,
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
                "n_efectivo": 7.85981308411215,
                "n_evaluados": 8,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6717058715794059,
                  0.9999999999999999
                ]
              },
              "sin_pesos": {
                "aciertos": 8,
                "errores": 0,
                "n": 8,
                "p": 1.0,
                "wilson_95": [
                  0.6755924316585924,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 7.85981308411215,
                "n_evaluados": 8,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6717058715794059,
                  0.9999999999999999
                ]
              },
              "sin_pesos": {
                "aciertos": 8,
                "errores": 0,
                "n": 8,
                "p": 1.0,
                "wilson_95": [
                  0.6755924316585924,
                  1.0
                ]
              }
            }
          },
          "plazavea-cencosud": {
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
          },
          "tottus-otras": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 16.826347431173776,
                "n_evaluados": 17,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8141332068232959,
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
                "n_efectivo": 16.826347431173776,
                "n_evaluados": 17,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8141332068232959,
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
        "sin_uncertain": {
          "ponderada": {
            "n_efectivo": 21.229042356330485,
            "n_evaluados": 29,
            "p": 1.0,
            "veredicto": "EVIDENCIA INSUFICIENTE",
            "wilson_95": [
              0.846773750357626,
              1.0
            ]
          },
          "sin_pesos": {
            "aciertos": 29,
            "errores": 0,
            "n": 29,
            "p": 1.0,
            "wilson_95": [
              0.8830301998708162,
              0.9999999999999999
            ]
          }
        },
        "veredicto": "EVIDENCIA INSUFICIENTE"
      }
    }
  },
  "F1": {
    "distribucion_al_peso": {
      "false": 60,
      "null": 15,
      "true": 5
    },
    "distribucion_combo": {
      "false": 65,
      "true": 15
    },
    "n_etiquetados": 80,
    "n_total": 80,
    "por_atributo": {
      "contenido_total": {
        "acierto": {
          "p": 0.9333333333333333,
          "wilson_95": [
            0.8407464259125857,
            0.9737713014577508
          ]
        },
        "aciertos": 56,
        "afirmado_incorrecto": {
          "incorrectos": 4,
          "n": 60,
          "n_afirmados": 34,
          "p": 0.06666666666666667,
          "p_sobre_afirmados": 0.11764705882352941,
          "wilson_95": [
            0.046714466323908174,
            0.2662084291289653
          ]
        },
        "cobertura": {
          "afirmados": 33,
          "n_conocidos": 33,
          "p": 1.0,
          "wilson_95": [
            0.8957300009841286,
            0.9999999999999999
          ]
        },
        "errores": 4,
        "n": 60,
        "umbral_b1": 0.98,
        "veredicto": "NO CUMPLE"
      },
      "marca": {
        "acierto": {
          "p": 0.9875,
          "wilson_95": [
            0.9325372985264325,
            0.9977900245039738
          ]
        },
        "aciertos": 79,
        "afirmado_incorrecto": {
          "incorrectos": 1,
          "n": 80,
          "n_afirmados": 80,
          "p": 0.0125,
          "p_sobre_afirmados": 0.0125,
          "wilson_95": [
            0.002209975496026112,
            0.06746270147356748
          ]
        },
        "cobertura": {
          "afirmados": 80,
          "n_conocidos": 80,
          "p": 1.0,
          "wilson_95": [
            0.9541818697747756,
            0.9999999999999999
          ]
        },
        "errores": 1,
        "n": 80,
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
          "p": 0.9833333333333333,
          "wilson_95": [
            0.9114487018291041,
            0.9970518402378096
          ]
        },
        "aciertos": 59,
        "afirmado_incorrecto": {
          "incorrectos": 1,
          "n": 60,
          "n_afirmados": 34,
          "p": 0.016666666666666666,
          "p_sobre_afirmados": 0.029411764705882353,
          "wilson_95": [
            0.005210906218596753,
            0.14915573433878604
          ]
        },
        "cobertura": {
          "afirmados": 33,
          "n_conocidos": 33,
          "p": 1.0,
          "wilson_95": [
            0.8957300009841286,
            0.9999999999999999
          ]
        },
        "errores": 1,
        "n": 60,
        "umbral_b1": 0.98,
        "veredicto": "NO CUMPLE"
      },
      "unidades": {
        "acierto": {
          "p": 0.9,
          "wilson_95": [
            0.798505351773914,
            0.9533571657987043
          ]
        },
        "aciertos": 54,
        "afirmado_incorrecto": {
          "incorrectos": 6,
          "n": 60,
          "n_afirmados": 60,
          "p": 0.1,
          "p_sobre_afirmados": 0.1,
          "wilson_95": [
            0.04664283420129568,
            0.2014946482260861
          ]
        },
        "cobertura": {
          "afirmados": 60,
          "n_conocidos": 60,
          "p": 1.0,
          "wilson_95": [
            0.9398281469657729,
            1.0
          ]
        },
        "errores": 6,
        "n": 60,
        "umbral_b1": 0.97,
        "veredicto": "NO CUMPLE"
      }
    },
    "por_tienda": {
      "marketplace": {
        "contenido_total": {
          "acierto": {
            "p": 0.8,
            "wilson_95": [
              0.49016246912213235,
              0.943317849062233
            ]
          },
          "aciertos": 8,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 10,
            "n_afirmados": 6,
            "p": 0.2,
            "p_sobre_afirmados": 0.3333333333333333,
            "wilson_95": [
              0.09677141021353453,
              0.7000066870052566
            ]
          },
          "cobertura": {
            "afirmados": 6,
            "n_conocidos": 6,
            "p": 1.0,
            "wilson_95": [
              0.6096657083436265,
              1.0
            ]
          },
          "errores": 2,
          "n": 10,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "marca": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.7575059904469021,
              1.0
            ]
          },
          "aciertos": 12,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 12,
            "n_afirmados": 12,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.2424940095530979
            ]
          },
          "cobertura": {
            "afirmados": 12,
            "n_conocidos": 12,
            "p": 1.0,
            "wilson_95": [
              0.7575059904469021,
              1.0
            ]
          },
          "errores": 0,
          "n": 12,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.7224671969739421,
              0.9999999999999999
            ]
          },
          "aciertos": 10,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 10,
            "n_afirmados": 6,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              2.7755575615628914e-17,
              0.39033429165637346
            ]
          },
          "cobertura": {
            "afirmados": 6,
            "n_conocidos": 6,
            "p": 1.0,
            "wilson_95": [
              0.6096657083436265,
              1.0
            ]
          },
          "errores": 0,
          "n": 10,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidades": {
          "acierto": {
            "p": 0.7,
            "wilson_95": [
              0.3967781453459709,
              0.892208733443606
            ]
          },
          "aciertos": 7,
          "afirmado_incorrecto": {
            "incorrectos": 3,
            "n": 10,
            "n_afirmados": 10,
            "p": 0.3,
            "p_sobre_afirmados": 0.3,
            "wilson_95": [
              0.10779126655639398,
              0.6032218546540291
            ]
          },
          "cobertura": {
            "afirmados": 10,
            "n_conocidos": 10,
            "p": 1.0,
            "wilson_95": [
              0.7224671969739421,
              0.9999999999999999
            ]
          },
          "errores": 3,
          "n": 10,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      },
      "metro": {
        "contenido_total": {
          "acierto": {
            "p": 0.8,
            "wilson_95": [
              0.49016246912213235,
              0.943317849062233
            ]
          },
          "aciertos": 8,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 10,
            "n_afirmados": 6,
            "p": 0.2,
            "p_sobre_afirmados": 0.3333333333333333,
            "wilson_95": [
              0.09677141021353453,
              0.7000066870052566
            ]
          },
          "cobertura": {
            "afirmados": 5,
            "n_conocidos": 5,
            "p": 1.0,
            "wilson_95": [
              0.5655175313406071,
              1.0
            ]
          },
          "errores": 2,
          "n": 10,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "marca": {
          "acierto": {
            "p": 0.9285714285714286,
            "wilson_95": [
              0.6853129533326209,
              0.9872777848933957
            ]
          },
          "aciertos": 13,
          "afirmado_incorrecto": {
            "incorrectos": 1,
            "n": 14,
            "n_afirmados": 14,
            "p": 0.07142857142857142,
            "p_sobre_afirmados": 0.07142857142857142,
            "wilson_95": [
              0.012722215106604179,
              0.314687046667379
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
          "n": 14,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 0.9,
            "wilson_95": [
              0.5958499704752279,
              0.982123787103926
            ]
          },
          "aciertos": 9,
          "afirmado_incorrecto": {
            "incorrectos": 1,
            "n": 10,
            "n_afirmados": 6,
            "p": 0.1,
            "p_sobre_afirmados": 0.16666666666666666,
            "wilson_95": [
              0.030053369411815023,
              0.5635028250257673
            ]
          },
          "cobertura": {
            "afirmados": 5,
            "n_conocidos": 5,
            "p": 1.0,
            "wilson_95": [
              0.5655175313406071,
              1.0
            ]
          },
          "errores": 1,
          "n": 10,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidades": {
          "acierto": {
            "p": 0.8,
            "wilson_95": [
              0.49016246912213235,
              0.943317849062233
            ]
          },
          "aciertos": 8,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 10,
            "n_afirmados": 10,
            "p": 0.2,
            "p_sobre_afirmados": 0.2,
            "wilson_95": [
              0.05668215093776688,
              0.5098375308778678
            ]
          },
          "cobertura": {
            "afirmados": 10,
            "n_conocidos": 10,
            "p": 1.0,
            "wilson_95": [
              0.7224671969739421,
              0.9999999999999999
            ]
          },
          "errores": 2,
          "n": 10,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      },
      "plazavea": {
        "contenido_total": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.7961166964035129,
              1.0
            ]
          },
          "aciertos": 15,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 15,
            "n_afirmados": 7,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.35433043867586833
            ]
          },
          "cobertura": {
            "afirmados": 7,
            "n_conocidos": 7,
            "p": 1.0,
            "wilson_95": [
              0.6456695613241317,
              1.0
            ]
          },
          "errores": 0,
          "n": 15,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "marca": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8388748398148704,
              1.0
            ]
          },
          "aciertos": 20,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 20,
            "n_afirmados": 20,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.16112516018512968
            ]
          },
          "cobertura": {
            "afirmados": 20,
            "n_conocidos": 20,
            "p": 1.0,
            "wilson_95": [
              0.8388748398148704,
              1.0
            ]
          },
          "errores": 0,
          "n": 20,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.7961166964035129,
              1.0
            ]
          },
          "aciertos": 15,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 15,
            "n_afirmados": 7,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.35433043867586833
            ]
          },
          "cobertura": {
            "afirmados": 7,
            "n_conocidos": 7,
            "p": 1.0,
            "wilson_95": [
              0.6456695613241317,
              1.0
            ]
          },
          "errores": 0,
          "n": 15,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidades": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.7961166964035129,
              1.0
            ]
          },
          "aciertos": 15,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 15,
            "n_afirmados": 15,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.2038833035964871
            ]
          },
          "cobertura": {
            "afirmados": 15,
            "n_conocidos": 15,
            "p": 1.0,
            "wilson_95": [
              0.7961166964035129,
              1.0
            ]
          },
          "errores": 0,
          "n": 15,
          "umbral_b1": 0.97,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        }
      },
      "tottus": {
        "contenido_total": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8063923170025951,
              1.0
            ]
          },
          "aciertos": 16,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 16,
            "n_afirmados": 11,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.2588329699944264
            ]
          },
          "cobertura": {
            "afirmados": 11,
            "n_conocidos": 11,
            "p": 1.0,
            "wilson_95": [
              0.7411670300055737,
              1.0
            ]
          },
          "errores": 0,
          "n": 16,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "marca": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8388748398148704,
              1.0
            ]
          },
          "aciertos": 20,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 20,
            "n_afirmados": 20,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.16112516018512968
            ]
          },
          "cobertura": {
            "afirmados": 20,
            "n_conocidos": 20,
            "p": 1.0,
            "wilson_95": [
              0.8388748398148704,
              1.0
            ]
          },
          "errores": 0,
          "n": 20,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8063923170025951,
              1.0
            ]
          },
          "aciertos": 16,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 16,
            "n_afirmados": 11,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.2588329699944264
            ]
          },
          "cobertura": {
            "afirmados": 11,
            "n_conocidos": 11,
            "p": 1.0,
            "wilson_95": [
              0.7411670300055737,
              1.0
            ]
          },
          "errores": 0,
          "n": 16,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidades": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8063923170025951,
              1.0
            ]
          },
          "aciertos": 16,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 16,
            "n_afirmados": 16,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.1936076829974049
            ]
          },
          "cobertura": {
            "afirmados": 16,
            "n_conocidos": 16,
            "p": 1.0,
            "wilson_95": [
              0.8063923170025951,
              1.0
            ]
          },
          "errores": 0,
          "n": 16,
          "umbral_b1": 0.97,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        }
      },
      "wong": {
        "contenido_total": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.700854948272956,
              1.0
            ]
          },
          "aciertos": 9,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 9,
            "n_afirmados": 4,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.4898908403969213
            ]
          },
          "cobertura": {
            "afirmados": 4,
            "n_conocidos": 4,
            "p": 1.0,
            "wilson_95": [
              0.5101091596030786,
              0.9999999999999999
            ]
          },
          "errores": 0,
          "n": 9,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "marca": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.7846891945970195,
              0.9999999999999999
            ]
          },
          "aciertos": 14,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 14,
            "n_afirmados": 14,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.21531080540298042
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
          "n": 14,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.700854948272956,
              1.0
            ]
          },
          "aciertos": 9,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 9,
            "n_afirmados": 4,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.4898908403969213
            ]
          },
          "cobertura": {
            "afirmados": 4,
            "n_conocidos": 4,
            "p": 1.0,
            "wilson_95": [
              0.5101091596030786,
              0.9999999999999999
            ]
          },
          "errores": 0,
          "n": 9,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidades": {
          "acierto": {
            "p": 0.8888888888888888,
            "wilson_95": [
              0.565000291629209,
              0.9801091125830901
            ]
          },
          "aciertos": 8,
          "afirmado_incorrecto": {
            "incorrectos": 1,
            "n": 9,
            "n_afirmados": 9,
            "p": 0.1111111111111111,
            "p_sobre_afirmados": 0.1111111111111111,
            "wilson_95": [
              0.01989088741690992,
              0.4349997083707909
            ]
          },
          "cobertura": {
            "afirmados": 9,
            "n_conocidos": 9,
            "p": 1.0,
            "wilson_95": [
              0.700854948272956,
              1.0
            ]
          },
          "errores": 1,
          "n": 9,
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
      "detectados_en_c": 40,
      "n_non_match": 55,
      "p": 0.7272727272727273,
      "wilson_95": [
        0.5976780178042617,
        0.8271924812503902
      ]
    },
    "pack": {
      "candado": "g_pack",
      "detectados_en_c": 24,
      "n_non_match": 34,
      "p": 0.7058823529411765,
      "wilson_95": [
        0.5383109006960254,
        0.8316536940601198
      ]
    },
    "presentacion": {
      "candado": "g_envase",
      "detectados_en_c": 5,
      "n_non_match": 12,
      "p": 0.4166666666666667,
      "wilson_95": [
        0.1932603124346072,
        0.6804886891575758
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
    "N1": 34,
    "N2": 29,
    "abstencion": 83,
    "no_match": 1,
    "veto": 93
  },
  "distribucion_etiquetas": {
    "por_categoria": {
      "alimentos": {
        "MATCH": 72,
        "NON_MATCH": 77,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 39,
          "marca": 3,
          "otro": 2,
          "pack": 18,
          "presentacion": 7,
          "tipo": 10,
          "variante": 50
        },
        "atributos_uncertain": {},
        "total": 149
      },
      "higiene": {
        "MATCH": 18,
        "NON_MATCH": 37,
        "UNCERTAIN": 1,
        "atributos_non_match": {
          "contenido": 9,
          "marca": 1,
          "pack": 14,
          "presentacion": 2,
          "tipo": 1,
          "variante": 22
        },
        "atributos_uncertain": {
          "contenido": 1,
          "marca": 1,
          "pack": 1,
          "presentacion": 1,
          "tipo": 1,
          "variante": 1
        },
        "total": 56
      },
      "limpieza": {
        "MATCH": 6,
        "NON_MATCH": 9,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 2,
          "marca": 1,
          "otro": 3,
          "tipo": 3,
          "variante": 6
        },
        "atributos_uncertain": {},
        "total": 15
      },
      "mascotas": {
        "MATCH": 5,
        "NON_MATCH": 12,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 4,
          "pack": 1,
          "presentacion": 3,
          "variante": 12
        },
        "atributos_uncertain": {},
        "total": 17
      },
      "otros": {
        "MATCH": 0,
        "NON_MATCH": 3,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 1,
          "otro": 1,
          "pack": 1,
          "tipo": 1,
          "variante": 2
        },
        "atributos_uncertain": {},
        "total": 3
      }
    },
    "por_pareja": {
      "marketplace": {
        "MATCH": 1,
        "NON_MATCH": 0,
        "UNCERTAIN": 0,
        "atributos_non_match": {},
        "atributos_uncertain": {},
        "total": 1
      },
      "metro-wong": {
        "MATCH": 28,
        "NON_MATCH": 25,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 12,
          "marca": 1,
          "pack": 7,
          "tipo": 3,
          "variante": 18
        },
        "atributos_uncertain": {},
        "total": 53
      },
      "plazavea-cencosud": {
        "MATCH": 40,
        "NON_MATCH": 46,
        "UNCERTAIN": 1,
        "atributos_non_match": {
          "contenido": 16,
          "marca": 4,
          "otro": 4,
          "pack": 8,
          "presentacion": 4,
          "tipo": 6,
          "variante": 33
        },
        "atributos_uncertain": {
          "contenido": 1,
          "marca": 1,
          "pack": 1,
          "presentacion": 1,
          "tipo": 1,
          "variante": 1
        },
        "total": 87
      },
      "tottus-otras": {
        "MATCH": 32,
        "NON_MATCH": 67,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 27,
          "otro": 2,
          "pack": 19,
          "presentacion": 8,
          "tipo": 6,
          "variante": 41
        },
        "atributos_uncertain": {},
        "total": 99
      }
    },
    "por_zona": {
      "Z1": {
        "MATCH": 26,
        "NON_MATCH": 3,
        "UNCERTAIN": 1,
        "atributos_non_match": {
          "contenido": 1,
          "variante": 3
        },
        "atributos_uncertain": {
          "contenido": 1,
          "marca": 1,
          "pack": 1,
          "presentacion": 1,
          "tipo": 1,
          "variante": 1
        },
        "total": 30
      },
      "Z2": {
        "MATCH": 24,
        "NON_MATCH": 6,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 3,
          "marca": 2,
          "pack": 1,
          "tipo": 1,
          "variante": 5
        },
        "atributos_uncertain": {},
        "total": 30
      },
      "Z3": {
        "MATCH": 30,
        "NON_MATCH": 0,
        "UNCERTAIN": 0,
        "atributos_non_match": {},
        "atributos_uncertain": {},
        "total": 30
      },
      "Z4": {
        "MATCH": 19,
        "NON_MATCH": 56,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 8,
          "marca": 1,
          "otro": 3,
          "pack": 9,
          "presentacion": 2,
          "tipo": 7,
          "variante": 45
        },
        "atributos_uncertain": {},
        "total": 75
      },
      "Z5": {
        "MATCH": 2,
        "NON_MATCH": 58,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 32,
          "otro": 2,
          "pack": 20,
          "presentacion": 6,
          "tipo": 2,
          "variante": 27
        },
        "atributos_uncertain": {},
        "total": 60
      },
      "Z6": {
        "MATCH": 0,
        "NON_MATCH": 15,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 11,
          "marca": 2,
          "otro": 1,
          "pack": 4,
          "presentacion": 4,
          "tipo": 5,
          "variante": 12
        },
        "atributos_uncertain": {},
        "total": 15
      }
    },
    "total": {
      "MATCH": 101,
      "NON_MATCH": 138,
      "UNCERTAIN": 1,
      "atributos_uncertain": {
        "contenido": 1,
        "marca": 1,
        "pack": 1,
        "presentacion": 1,
        "tipo": 1,
        "variante": 1
      },
      "n": 240
    }
  },
  "division": "calibracion",
  "falsos_conflictos": {
    "con_algun_conflicto": 10,
    "n_match": 101,
    "ponderada": {
      "n_efectivo": 37.38854957113732,
      "p": 0.08905109667219702,
      "wilson_95": [
        0.032344089476461876,
        0.22233549852302698
      ]
    },
    "por_candado": {
      "g_cabeza": {
        "en_conflicto": 11,
        "n_match": 101,
        "p": 0.10891089108910891,
        "wilson_95": [
          0.0619112806608893,
          0.1845700174537651
        ]
      },
      "g_contenido": {
        "en_conflicto": 2,
        "n_match": 101,
        "p": 0.019801980198019802,
        "wilson_95": [
          0.005447322412138619,
          0.06934617020965221
        ]
      },
      "g_envase": {
        "en_conflicto": 6,
        "n_match": 101,
        "p": 0.0594059405940594,
        "wilson_95": [
          0.027508127352951557,
          0.12359105659900085
        ]
      },
      "g_marca": {
        "en_conflicto": 3,
        "n_match": 101,
        "p": 0.0297029702970297,
        "wilson_95": [
          0.01015248057162274,
          0.08371743488270848
        ]
      },
      "g_pack": {
        "en_conflicto": 1,
        "n_match": 101,
        "p": 0.009900990099009901,
        "wilson_95": [
          0.0017499112296309911,
          0.05396715855961945
        ]
      }
    },
    "por_codigo_z1_z2": {
      "con_algun_conflicto": 7,
      "n_match": 50,
      "ponderada": {
        "n_efectivo": 20.304391653396156,
        "p": 0.04910972611650463,
        "wilson_95": [
          0.008704808829498006,
          0.23298247814481682
        ]
      },
      "sin_pesos": {
        "p": 0.14,
        "wilson_95": [
          0.0695083338917044,
          0.2618619382368978
        ]
      }
    },
    "sin_pesos": {
      "p": 0.09900990099009901,
      "wilson_95": [
        0.054673032713995325,
        0.17273184256811866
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
    "acuerdo": 106,
    "adjudicacion": 28,
    "pendiente": 0,
    "primera": 115
  },
  "motor": "v1",
  "ordenadores_auc": {
    "fs": 0.9292445660434716,
    "jac": 0.8276333789329685,
    "jw": 0.8237574099407204,
    "n_match_z3_z6": 51,
    "n_non_match_z3_z6": 129,
    "tfidf": 0.8356893144854841
  },
  "pendientes": {
    "desacuerdo": 0,
    "falta_respuesta": 0
  },
  "recall_blocking": {
    "en_blocking": 49,
    "n_match_z1_z2": 49,
    "ponderada": {
      "n_efectivo": 20.272909812821325,
      "p": 1.0,
      "wilson_95": [
        0.8406983433809272,
        1.0
      ]
    },
    "sin_pesos": {
      "p": 1.0,
      "wilson_95": [
        0.9273021797160157,
        1.0
      ]
    },
    "umbral_b3": 0.98,
    "veredicto": "CUMPLE"
  },
  "regla_ausencia": {
    "distribucion": {
      "MATCH": 67,
      "NON_MATCH": 100,
      "UNCERTAIN": 1
    },
    "por_candado": {
      "g_contenido": {
        "MATCH": 19,
        "NON_MATCH": 55,
        "UNCERTAIN": 1,
        "total": 75
      },
      "g_envase": {
        "MATCH": 66,
        "NON_MATCH": 96,
        "UNCERTAIN": 0,
        "total": 162
      },
      "g_marca": {
        "MATCH": 0,
        "NON_MATCH": 0,
        "UNCERTAIN": 0,
        "total": 0
      },
      "g_pack": {
        "MATCH": 0,
        "NON_MATCH": 11,
        "UNCERTAIN": 0,
        "total": 11
      }
    },
    "total_con_algun_u": 168
  }
}
```
