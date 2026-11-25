# Métricas de Referencia — División: `calibracion`

- **Fecha:** 2026-11-25
- **Línea base:** `v0-2026-11-16`

## Resumen de Criterios

| Criterio | Subcriterio | Casos / Efectivo | Errores | Estimación | Wilson 95% | Dictamen |
|---|---|---:|---:|---:|---|---|

| **A1** | Cero NON_MATCH en N1/N2 | — | 3 | — | — | **NO CUMPLE** |
| **A2** | Nivel `N1` (ponderada estricta) | 30 / 20.9 | 4 | 91.67% | [72.5%, 97.9%] | **NO CUMPLE** |
| **A2** | Nivel `N2` (ponderada estricta) | 31 / 23.1 | 0 | 100.00% | [85.7%, 100.0%] | **EVIDENCIA INSUFICIENTE** |
| **B1** | F1 `marca` | 83 | 1 | 98.80% | [93.5%, 99.8%] | **NO CUMPLE** |
| **B1** | F1 `unidades` | 63 | 15 | 76.19% | [64.4%, 85.0%] | **NO CUMPLE** |
| **B1** | F1 `contenido_total` | 63 | 7 | 88.89% | [78.8%, 94.5%] | **NO CUMPLE** |
| **B1** | F1 `unidad_medida` | 63 | 3 | 95.24% | [86.9%, 98.4%] | **NO CUMPLE** |
| **B1** | F1 `presentacion` | 0 | — | no medido: la etiqueta no la pone el propietario | — | **EVIDENCIA INSUFICIENTE** |
| **B2** | Falsos conflictos en MATCH | 104 | 27 | 25.96% | [18.5%, 35.1%] | **NO CUMPLE** |
| **B3** | Recall del blocking (Z1/Z2 ponderado) | 51 | 2 | 98.67% | [84.2%, 99.9%] | **CUMPLE** |

## Precisión por Nivel Automático (A2)

| Nivel | Variante | Modo | Casos / n_eff | Aciertos | Errores | Precisión | Wilson 95% |
|---|---|---|---:|---:|---:|---:|---|
| `N1` | Estricta (UNC=error) | Sin pesos | 30 | 26 | 4 | 86.67% | [70.3%, 94.7%] |
| `N1` | Estricta (UNC=error) | Ponderada | 20.9 | — | — | 91.67% | [72.5%, 97.9%] |
| `N1` | Sin UNCERTAIN | Sin pesos | 29 | 26 | 3 | 89.66% | [73.6%, 96.4%] |
| `N1` | Sin UNCERTAIN | Ponderada | 20.2 | — | — | 93.74% | [74.8%, 98.7%] |
| `N2` | Estricta (UNC=error) | Sin pesos | 31 | 31 | 0 | 100.00% | [89.0%, 100.0%] |
| `N2` | Estricta (UNC=error) | Ponderada | 23.1 | — | — | 100.00% | [85.7%, 100.0%] |
| `N2` | Sin UNCERTAIN | Sin pesos | 31 | 31 | 0 | 100.00% | [89.0%, 100.0%] |
| `N2` | Sin UNCERTAIN | Ponderada | 23.1 | — | — | 100.00% | [85.7%, 100.0%] |

## Extracción de Nombres (F1 / B1)

| Atributo | Casos | Aciertos | Errores | Acierto (Wilson 95%) | Cobertura | Afirmado Incorrecto | Dictamen |
|---|---:|---:|---:|---|---:|---:|---|
| `marca` | 83 | 82 | 1 | 98.80% [93.5%, 99.8%] | 100.0% | 1.20% | **NO CUMPLE** |
| `unidades` | 63 | 48 | 15 | 76.19% [64.4%, 85.0%] | 84.1% | 7.94% | **NO CUMPLE** |
| `contenido_total` | 63 | 56 | 7 | 88.89% [78.8%, 94.5%] | 100.0% | 11.11% | **NO CUMPLE** |
| `unidad_medida` | 63 | 60 | 3 | 95.24% [86.9%, 98.4%] | 100.0% | 4.76% | **NO CUMPLE** |

## Falsos Conflictos en Pares MATCH (B2) y Cobertura de Vetos

| Candado | MATCH Totales | En Conflicto (`c`) | Fracción | Wilson 95% |
|---|---:|---:|---:|---|
| `g_marca` | 104 | 19 | 18.27% | [12.0%, 26.8%] |
| `g_contenido` | 104 | 1 | 0.96% | [0.2%, 5.2%] |
| `g_pack` | 104 | 5 | 4.81% | [2.1%, 10.8%] |
| `g_envase` | 104 | 3 | 2.88% | [1.0%, 8.1%] |
| `g_cabeza` | 104 | 11 | 10.58% | [6.0%, 18.0%] |

| Atributo NON_MATCH | Candado | Casos NON_MATCH | Vetados (`c`) | Cobertura | Wilson 95% |
|---|---|---:|---:|---:|---|
| `contenido` | `g_contenido` | 58 | 41 | 70.69% | [58.0%, 80.8%] |
| `pack` | `g_pack` | 36 | 17 | 47.22% | [32.0%, 63.0%] |
| `presentacion` | `g_envase` | 13 | 4 | 30.77% | [12.7%, 57.6%] |

## Ordenadores (AUC en Z3–Z6), Fellegi-Sunter y Consistencia

- **AUC Z3–Z6** (MATCH=53, NON_MATCH=135): `tfidf`=0.8345 · `jw`=0.8254 · `jac`=0.8340 · `fs`=0.8368
- **Umbral Fellegi-Sunter (calibración):** `sin umbral`
- **Regla de la ausencia (algún candado `u`):** total=189 → {'MATCH': 72, 'NON_MATCH': 116, 'UNCERTAIN': 1}
- **Consistencia a ciegas (primera pasada pares):** repeticiones=60 · kappa=0.8630

## JSON Completo

```json
{
  "A1": {
    "dictamen": "NO CUMPLE",
    "errores_por_atributo": {
      "contenido": 1,
      "variante": 3
    },
    "pares_non_match_aprobados": 3,
    "uncertain_aprobados": {
      "por_atributo": {
        "contenido": 1,
        "marca": 1,
        "pack": 1,
        "presentacion": 1,
        "tipo": 1,
        "variante": 1
      },
      "total": 1
    }
  },
  "A2": {
    "dictamen": "NO CUMPLE",
    "niveles": {
      "N1": {
        "estricta": {
          "ponderada": {
            "n_efectivo": 20.856161655683245,
            "n_evaluados": 30,
            "p": 0.9167205513671395,
            "veredicto": "NO CUMPLE",
            "wilson_95": [
              0.725113997778866,
              0.9786939801229216
            ]
          },
          "sin_pesos": {
            "aciertos": 26,
            "errores": 4,
            "n": 30,
            "p": 0.8666666666666667,
            "wilson_95": [
              0.7031867316460598,
              0.9469034455288754
            ]
          }
        },
        "n_efectivo": 20.856161655683245,
        "n_evaluados": 30,
        "p_ponderada": 0.9167205513671395,
        "por_categoria": {
          "alimentos": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 10.733042946308844,
                "n_evaluados": 14,
                "p": 0.9534951127329596,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.6727987990499924,
                  0.9951324384602951
                ]
              },
              "sin_pesos": {
                "aciertos": 13,
                "errores": 1,
                "n": 14,
                "p": 0.9285714285714286,
                "wilson_95": [
                  0.6853129533326209,
                  0.9872777848933957
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 10.733042946308844,
                "n_evaluados": 14,
                "p": 0.9534951127329596,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.6727987990499924,
                  0.9951324384602951
                ]
              },
              "sin_pesos": {
                "aciertos": 13,
                "errores": 1,
                "n": 14,
                "p": 0.9285714285714286,
                "wilson_95": [
                  0.6853129533326209,
                  0.9872777848933957
                ]
              }
            }
          },
          "higiene": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 7.31294999763537,
                "n_evaluados": 9,
                "p": 0.8532505258940197,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.49092391254299383,
                  0.972265748252165
                ]
              },
              "sin_pesos": {
                "aciertos": 7,
                "errores": 2,
                "n": 9,
                "p": 0.7777777777777778,
                "wilson_95": [
                  0.45258896669221177,
                  0.9367748934594302
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 6.536504485708901,
                "n_evaluados": 8,
                "p": 0.920815091076158,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.5386566487477176,
                  0.9914396010075273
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
          },
          "limpieza": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 1.6713334795829524,
                "n_evaluados": 3,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.3031736677483854,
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
                "n_efectivo": 1.6713334795829524,
                "n_evaluados": 3,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.3031736677483854,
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
          "mascotas": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 4.0,
                "n_evaluados": 4,
                "p": 0.75,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.3006418400969081,
                  0.954412739704631
                ]
              },
              "sin_pesos": {
                "aciertos": 3,
                "errores": 1,
                "n": 4,
                "p": 0.75,
                "wilson_95": [
                  0.3006418400969081,
                  0.954412739704631
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 4.0,
                "n_evaluados": 4,
                "p": 0.75,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.3006418400969081,
                  0.954412739704631
                ]
              },
              "sin_pesos": {
                "aciertos": 3,
                "errores": 1,
                "n": 4,
                "p": 0.75,
                "wilson_95": [
                  0.3006418400969081,
                  0.954412739704631
                ]
              }
            }
          }
        },
        "por_pareja": {
          "marketplace": {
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
          "metro-wong": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 7.650084374401353,
                "n_evaluados": 8,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6657142738951571,
                  1.0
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
                "n_efectivo": 7.650084374401353,
                "n_evaluados": 8,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6657142738951571,
                  1.0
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
                "n_efectivo": 19.484878181340566,
                "n_evaluados": 21,
                "p": 0.8228252904728128,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.6058487341087615,
                  0.933473958676478
                ]
              },
              "sin_pesos": {
                "aciertos": 17,
                "errores": 4,
                "n": 21,
                "p": 0.8095238095238095,
                "wilson_95": [
                  0.5999943512871267,
                  0.9233243500065463
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 18.492391200415973,
                "n_evaluados": 20,
                "p": 0.8633782130064622,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.6453287287109708,
                  0.9564243988544392
                ]
              },
              "sin_pesos": {
                "aciertos": 17,
                "errores": 3,
                "n": 20,
                "p": 0.85,
                "wilson_95": [
                  0.6395811333571357,
                  0.9476312545132735
                ]
              }
            }
          }
        },
        "sin_uncertain": {
          "ponderada": {
            "n_efectivo": 20.15025520218098,
            "n_evaluados": 29,
            "p": 0.9374167163775259,
            "veredicto": "NO CUMPLE",
            "wilson_95": [
              0.7478020531969671,
              0.9869564916939437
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
        "veredicto": "NO CUMPLE"
      },
      "N2": {
        "estricta": {
          "ponderada": {
            "n_efectivo": 23.06252446130497,
            "n_evaluados": 31,
            "p": 1.0,
            "veredicto": "EVIDENCIA INSUFICIENTE",
            "wilson_95": [
              0.8572159805342555,
              0.9999999999999999
            ]
          },
          "sin_pesos": {
            "aciertos": 31,
            "errores": 0,
            "n": 31,
            "p": 1.0,
            "wilson_95": [
              0.889744602991977,
              1.0
            ]
          }
        },
        "n_efectivo": 23.06252446130497,
        "n_evaluados": 31,
        "p_ponderada": 1.0,
        "por_categoria": {
          "alimentos": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 20.81732631165561,
                "n_evaluados": 26,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8442154043178888,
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
                "n_efectivo": 20.81732631165561,
                "n_evaluados": 26,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8442154043178888,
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
          "higiene": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 2.154297549188816,
                "n_evaluados": 3,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.3593037132455062,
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
                "n_efectivo": 2.154297549188816,
                "n_evaluados": 3,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.3593037132455062,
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
                "n_efectivo": 7.859813084112148,
                "n_evaluados": 8,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6717058715794061,
                  1.0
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
                "n_efectivo": 7.859813084112148,
                "n_evaluados": 8,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6717058715794061,
                  1.0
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
                "n_efectivo": 5.0,
                "n_evaluados": 5,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.5655175313406071,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 5,
                "errores": 0,
                "n": 5,
                "p": 1.0,
                "wilson_95": [
                  0.5655175313406071,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 5.0,
                "n_evaluados": 5,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.5655175313406071,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 5,
                "errores": 0,
                "n": 5,
                "p": 1.0,
                "wilson_95": [
                  0.5655175313406071,
                  1.0
                ]
              }
            }
          },
          "tottus-otras": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 17.82568650645547,
                "n_evaluados": 18,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8227058150693173,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 18,
                "errores": 0,
                "n": 18,
                "p": 1.0,
                "wilson_95": [
                  0.8241207740667156,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 17.82568650645547,
                "n_evaluados": 18,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8227058150693173,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 18,
                "errores": 0,
                "n": 18,
                "p": 1.0,
                "wilson_95": [
                  0.8241207740667156,
                  1.0
                ]
              }
            }
          }
        },
        "sin_uncertain": {
          "ponderada": {
            "n_efectivo": 23.06252446130497,
            "n_evaluados": 31,
            "p": 1.0,
            "veredicto": "EVIDENCIA INSUFICIENTE",
            "wilson_95": [
              0.8572159805342555,
              0.9999999999999999
            ]
          },
          "sin_pesos": {
            "aciertos": 31,
            "errores": 0,
            "n": 31,
            "p": 1.0,
            "wilson_95": [
              0.889744602991977,
              1.0
            ]
          }
        },
        "veredicto": "EVIDENCIA INSUFICIENTE"
      }
    }
  },
  "F1": {
    "distribucion_al_peso": {
      "false": 63,
      "null": 15,
      "true": 5
    },
    "distribucion_combo": {
      "false": 68,
      "true": 15
    },
    "n_etiquetados": 83,
    "n_total": 83,
    "por_atributo": {
      "contenido_total": {
        "acierto": {
          "p": 0.8888888888888888,
          "wilson_95": [
            0.7879534415353472,
            0.9451245136753444
          ]
        },
        "aciertos": 56,
        "afirmado_incorrecto": {
          "incorrectos": 7,
          "n": 63,
          "p": 0.1111111111111111,
          "wilson_95": [
            0.054875486324655554,
            0.2120465584646527
          ]
        },
        "cobertura": {
          "afirmados": 34,
          "n_conocidos": 34,
          "p": 1.0,
          "wilson_95": [
            0.8984854444077807,
            0.9999999999999999
          ]
        },
        "errores": 7,
        "n": 63,
        "umbral_b1": 0.98,
        "veredicto": "NO CUMPLE"
      },
      "marca": {
        "acierto": {
          "p": 0.9879518072289156,
          "wilson_95": [
            0.934864192645231,
            0.9978700225954329
          ]
        },
        "aciertos": 82,
        "afirmado_incorrecto": {
          "incorrectos": 1,
          "n": 83,
          "p": 0.012048192771084338,
          "wilson_95": [
            0.002129977404567135,
            0.06513580735476905
          ]
        },
        "cobertura": {
          "afirmados": 83,
          "n_conocidos": 83,
          "p": 1.0,
          "wilson_95": [
            0.9557646896910507,
            1.0
          ]
        },
        "errores": 1,
        "n": 83,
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
          "p": 0.9523809523809523,
          "wilson_95": [
            0.8690903207207067,
            0.9836738312590775
          ]
        },
        "aciertos": 60,
        "afirmado_incorrecto": {
          "incorrectos": 3,
          "n": 63,
          "p": 0.047619047619047616,
          "wilson_95": [
            0.01632616874092256,
            0.1309096792792932
          ]
        },
        "cobertura": {
          "afirmados": 34,
          "n_conocidos": 34,
          "p": 1.0,
          "wilson_95": [
            0.8984854444077807,
            0.9999999999999999
          ]
        },
        "errores": 3,
        "n": 63,
        "umbral_b1": 0.98,
        "veredicto": "NO CUMPLE"
      },
      "unidades": {
        "acierto": {
          "p": 0.7619047619047619,
          "wilson_95": [
            0.6436433978955869,
            0.8500621637769197
          ]
        },
        "aciertos": 48,
        "afirmado_incorrecto": {
          "incorrectos": 5,
          "n": 63,
          "p": 0.07936507936507936,
          "wilson_95": [
            0.03437584695925111,
            0.17270309944551093
          ]
        },
        "cobertura": {
          "afirmados": 53,
          "n_conocidos": 63,
          "p": 0.8412698412698413,
          "wilson_95": [
            0.7318842311913697,
            0.9114290764425027
          ]
        },
        "errores": 15,
        "n": 63,
        "umbral_b1": 0.97,
        "veredicto": "NO CUMPLE"
      }
    },
    "por_tienda": {
      "marketplace": {
        "contenido_total": {
          "acierto": {
            "p": 0.7272727272727273,
            "wilson_95": [
              0.4343546966810743,
              0.9025394078669138
            ]
          },
          "aciertos": 8,
          "afirmado_incorrecto": {
            "incorrectos": 3,
            "n": 11,
            "p": 0.2727272727272727,
            "wilson_95": [
              0.09746059213308625,
              0.5656453033189258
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
          "errores": 3,
          "n": 11,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "marca": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.7719046248681998,
              1.0
            ]
          },
          "aciertos": 13,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 13,
            "p": 0.0,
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
          "n": 13,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.7411670300055737,
              1.0
            ]
          },
          "aciertos": 11,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 11,
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.2588329699944264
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
          "n": 11,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidades": {
          "acierto": {
            "p": 0.5454545454545454,
            "wilson_95": [
              0.28009153578597584,
              0.7872872851236217
            ]
          },
          "aciertos": 6,
          "afirmado_incorrecto": {
            "incorrectos": 1,
            "n": 11,
            "p": 0.09090909090909091,
            "wilson_95": [
              0.016232172705325593,
              0.3773584391082959
            ]
          },
          "cobertura": {
            "afirmados": 7,
            "n_conocidos": 11,
            "p": 0.6363636363636364,
            "wilson_95": [
              0.3538011726201243,
              0.8483352901086687
            ]
          },
          "errores": 5,
          "n": 11,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      },
      "metro": {
        "contenido_total": {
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
            "p": 0.3,
            "wilson_95": [
              0.10779126655639398,
              0.6032218546540291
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
          "errores": 3,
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
            "p": 0.07142857142857142,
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
            "p": 0.2,
            "wilson_95": [
              0.05668215093776688,
              0.5098375308778678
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
            "incorrectos": 2,
            "n": 10,
            "p": 0.2,
            "wilson_95": [
              0.05668215093776688,
              0.5098375308778678
            ]
          },
          "cobertura": {
            "afirmados": 9,
            "n_conocidos": 10,
            "p": 0.9,
            "wilson_95": [
              0.5958499704752279,
              0.982123787103926
            ]
          },
          "errores": 3,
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
              0.8156818626193445,
              1.0
            ]
          },
          "aciertos": 17,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 17,
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.18431813738065556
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
          "n": 17,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "marca": {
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
            "afirmados": 22,
            "n_conocidos": 22,
            "p": 1.0,
            "wilson_95": [
              0.8513451233948545,
              1.0
            ]
          },
          "errores": 0,
          "n": 22,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8156818626193445,
              1.0
            ]
          },
          "aciertos": 17,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 17,
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.18431813738065556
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
          "n": 17,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidades": {
          "acierto": {
            "p": 0.8823529411764706,
            "wilson_95": [
              0.6566364919396065,
              0.9671202265340099
            ]
          },
          "aciertos": 15,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 17,
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.18431813738065556
            ]
          },
          "cobertura": {
            "afirmados": 15,
            "n_conocidos": 17,
            "p": 0.8823529411764706,
            "wilson_95": [
              0.6566364919396065,
              0.9671202265340099
            ]
          },
          "errores": 2,
          "n": 17,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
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
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.1936076829974049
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
            "p": 0.0,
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
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.1936076829974049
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
            "p": 0.875,
            "wilson_95": [
              0.6397717251782153,
              0.9650225125737311
            ]
          },
          "aciertos": 14,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 16,
            "p": 0.0,
            "wilson_95": [
              0.0,
              0.1936076829974049
            ]
          },
          "cobertura": {
            "afirmados": 14,
            "n_conocidos": 16,
            "p": 0.875,
            "wilson_95": [
              0.6397717251782153,
              0.9650225125737311
            ]
          },
          "errores": 2,
          "n": 16,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      },
      "wong": {
        "contenido_total": {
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
            "p": 0.1111111111111111,
            "wilson_95": [
              0.01989088741690992,
              0.4349997083707909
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
          "errores": 1,
          "n": 9,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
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
            "p": 0.0,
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
            "p": 0.1111111111111111,
            "wilson_95": [
              0.01989088741690992,
              0.4349997083707909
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
          "errores": 1,
          "n": 9,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidades": {
          "acierto": {
            "p": 0.6666666666666666,
            "wilson_95": [
              0.35420213352505864,
              0.8794161825659264
            ]
          },
          "aciertos": 6,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 9,
            "p": 0.2222222222222222,
            "wilson_95": [
              0.06322510654056962,
              0.5474110333077882
            ]
          },
          "cobertura": {
            "afirmados": 8,
            "n_conocidos": 9,
            "p": 0.8888888888888888,
            "wilson_95": [
              0.565000291629209,
              0.9801091125830901
            ]
          },
          "errores": 3,
          "n": 9,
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
      "detectados_en_c": 41,
      "n_non_match": 58,
      "p": 0.7068965517241379,
      "wilson_95": [
        0.579870989986657,
        0.8082181727555695
      ]
    },
    "pack": {
      "candado": "g_pack",
      "detectados_en_c": 17,
      "n_non_match": 36,
      "p": 0.4722222222222222,
      "wilson_95": [
        0.31986041408461635,
        0.6299406209136547
      ]
    },
    "presentacion": {
      "candado": "g_envase",
      "detectados_en_c": 4,
      "n_non_match": 13,
      "p": 0.3076923076923077,
      "wilson_95": [
        0.12680703567070326,
        0.5763065701492199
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
        "MATCH": 74,
        "NON_MATCH": 82,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 42,
          "marca": 4,
          "otro": 2,
          "pack": 20,
          "presentacion": 8,
          "tipo": 12,
          "variante": 54
        },
        "atributos_uncertain": {},
        "total": 156
      },
      "higiene": {
        "MATCH": 19,
        "NON_MATCH": 38,
        "UNCERTAIN": 1,
        "atributos_non_match": {
          "contenido": 9,
          "marca": 1,
          "pack": 14,
          "presentacion": 2,
          "tipo": 1,
          "variante": 23
        },
        "atributos_uncertain": {
          "contenido": 1,
          "marca": 1,
          "pack": 1,
          "presentacion": 1,
          "tipo": 1,
          "variante": 1
        },
        "total": 58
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
        "NON_MATCH": 27,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 14,
          "marca": 2,
          "pack": 9,
          "presentacion": 1,
          "tipo": 4,
          "variante": 19
        },
        "atributos_uncertain": {},
        "total": 55
      },
      "plazavea-cencosud": {
        "MATCH": 42,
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
        "total": 89
      },
      "tottus-otras": {
        "MATCH": 33,
        "NON_MATCH": 71,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 28,
          "otro": 2,
          "pack": 19,
          "presentacion": 8,
          "tipo": 7,
          "variante": 45
        },
        "atributos_uncertain": {},
        "total": 104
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
        "MATCH": 25,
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
        "total": 31
      },
      "Z3": {
        "MATCH": 31,
        "NON_MATCH": 0,
        "UNCERTAIN": 0,
        "atributos_non_match": {},
        "atributos_uncertain": {},
        "total": 31
      },
      "Z4": {
        "MATCH": 20,
        "NON_MATCH": 60,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 9,
          "marca": 1,
          "otro": 3,
          "pack": 10,
          "presentacion": 2,
          "tipo": 7,
          "variante": 48
        },
        "atributos_uncertain": {},
        "total": 80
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
        "NON_MATCH": 17,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 13,
          "marca": 3,
          "otro": 1,
          "pack": 5,
          "presentacion": 5,
          "tipo": 7,
          "variante": 14
        },
        "atributos_uncertain": {},
        "total": 17
      }
    },
    "total": {
      "MATCH": 104,
      "NON_MATCH": 144,
      "UNCERTAIN": 1,
      "atributos_uncertain": {
        "contenido": 1,
        "marca": 1,
        "pack": 1,
        "presentacion": 1,
        "tipo": 1,
        "variante": 1
      },
      "n": 249
    }
  },
  "division": "calibracion",
  "falsos_conflictos": {
    "con_algun_conflicto": 27,
    "n_match": 104,
    "ponderada": {
      "n_efectivo": 26.48617207405877,
      "p": 0.11292015077995735,
      "wilson_95": [
        0.03910079889219502,
        0.2847986835345659
      ]
    },
    "por_candado": {
      "g_cabeza": {
        "en_conflicto": 11,
        "n_match": 104,
        "p": 0.10576923076923077,
        "wilson_95": [
          0.060093345120220534,
          0.17953118471612367
        ]
      },
      "g_contenido": {
        "en_conflicto": 1,
        "n_match": 104,
        "p": 0.009615384615384616,
        "wilson_95": [
          0.0016993728308729097,
          0.052467725258238174
        ]
      },
      "g_envase": {
        "en_conflicto": 3,
        "n_match": 104,
        "p": 0.028846153846153848,
        "wilson_95": [
          0.009858182826105816,
          0.08140040161245189
        ]
      },
      "g_marca": {
        "en_conflicto": 19,
        "n_match": 104,
        "p": 0.18269230769230768,
        "wilson_95": [
          0.12019423259179135,
          0.2677962426423393
        ]
      },
      "g_pack": {
        "en_conflicto": 5,
        "n_match": 104,
        "p": 0.04807692307692308,
        "wilson_95": [
          0.020708042194764534,
          0.1076420285932398
        ]
      }
    },
    "sin_pesos": {
      "p": 0.25961538461538464,
      "wilson_95": [
        0.18498993500063923,
        0.35136648563127804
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
    "acuerdo": 106,
    "adjudicacion": 28,
    "pendiente": 0,
    "primera": 115
  },
  "ordenadores_auc": {
    "fs": 0.836827393431167,
    "jac": 0.8339622641509434,
    "jw": 0.8254367575122292,
    "n_match_z3_z6": 53,
    "n_non_match_z3_z6": 135,
    "tfidf": 0.8344514325646402
  },
  "pendientes": {
    "desacuerdo": 0,
    "falta_respuesta": 0
  },
  "recall_blocking": {
    "en_blocking": 49,
    "n_match_z1_z2": 51,
    "ponderada": {
      "n_efectivo": 24.48609723430824,
      "p": 0.9867081543920438,
      "wilson_95": [
        0.842381621498985,
        0.9990311106505061
      ]
    },
    "sin_pesos": {
      "p": 0.9607843137254902,
      "wilson_95": [
        0.8678369424018634,
        0.989178916744612
      ]
    },
    "umbral_b3": 0.98,
    "veredicto": "CUMPLE"
  },
  "regla_ausencia": {
    "distribucion": {
      "MATCH": 72,
      "NON_MATCH": 116,
      "UNCERTAIN": 1
    },
    "por_candado": {
      "g_contenido": {
        "MATCH": 21,
        "NON_MATCH": 53,
        "UNCERTAIN": 1,
        "total": 75
      },
      "g_envase": {
        "MATCH": 71,
        "NON_MATCH": 113,
        "UNCERTAIN": 0,
        "total": 184
      },
      "g_marca": {
        "MATCH": 0,
        "NON_MATCH": 0,
        "UNCERTAIN": 0,
        "total": 0
      },
      "g_pack": {
        "MATCH": 9,
        "NON_MATCH": 34,
        "UNCERTAIN": 1,
        "total": 44
      }
    },
    "total_con_algun_u": 189
  }
}
```
