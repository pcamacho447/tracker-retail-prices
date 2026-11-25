# Métricas de Referencia — División: `entrenamiento`

- **Fecha:** 2026-11-25
- **Línea base:** `v1.0.0+9fee9d8a84a8`

## Resumen de Criterios

| Criterio | Subcriterio | Casos / Efectivo | Errores | Estimación | Wilson 95% | Dictamen |
|---|---|---:|---:|---:|---|---|
| **A1** | Cero NON_MATCH en N1/N2 | — | 2 | — | — | **NO CUMPLE** |
| **A2** | Nivel `N1` (ponderada estricta) | 59 / 34.8 | 1 | 99.28% | [88.8%, 100.0%] | **EVIDENCIA INSUFICIENTE** |
| **A2** | Nivel `N2` (ponderada estricta) | 71 / 53.3 | 1 | 97.56% | [89.2%, 99.5%] | **NO CUMPLE** |
| **B1** | F1 `marca` | 160 | 8 | 95.00% | [90.4%, 97.4%] | **NO CUMPLE** |
| **B1** | F1 `unidades` | 115 | 8 | 93.04% | [86.9%, 96.4%] | **NO CUMPLE** |
| **B1** | F1 `contenido_total` | 115 | 4 | 96.52% | [91.4%, 98.6%] | **NO CUMPLE** |
| **B1** | F1 `unidad_medida` | 115 | 1 | 99.13% | [95.2%, 99.8%] | **CUMPLE** |
| **B1** | F1 `presentacion` | 0 | — | no medido: la etiqueta no la pone el propietario | — | **EVIDENCIA INSUFICIENTE** |
| **B2** | Falsos conflictos en MATCH (Z1/Z2 ponderado) | 89 | 6 | 1.50% | [0.2%, 10.1%] | **EVIDENCIA INSUFICIENTE** |
| **B3** | Recall del blocking (Z1/Z2 ponderado) | 82 | 0 | 100.00% | [92.5%, 100.0%] | **CUMPLE** |

## Precisión por Nivel Automático (A2)

| Nivel | Variante | Modo | Casos / n_eff | Aciertos | Errores | Precisión | Wilson 95% |
|---|---|---|---:|---:|---:|---:|---|
| `N1` | Estricta (UNC=error) | Sin pesos | 59 | 58 | 1 | 98.31% | [91.0%, 99.7%] |
| `N1` | Estricta (UNC=error) | Ponderada | 34.8 | — | — | 99.28% | [88.8%, 100.0%] |
| `N1` | Sin UNCERTAIN | Sin pesos | 59 | 58 | 1 | 98.31% | [91.0%, 99.7%] |
| `N1` | Sin UNCERTAIN | Ponderada | 34.8 | — | — | 99.28% | [88.8%, 100.0%] |
| `N2` | Estricta (UNC=error) | Sin pesos | 71 | 70 | 1 | 98.59% | [92.4%, 99.8%] |
| `N2` | Estricta (UNC=error) | Ponderada | 53.3 | — | — | 97.56% | [89.2%, 99.5%] |
| `N2` | Sin UNCERTAIN | Sin pesos | 71 | 70 | 1 | 98.59% | [92.4%, 99.8%] |
| `N2` | Sin UNCERTAIN | Ponderada | 53.3 | — | — | 97.56% | [89.2%, 99.5%] |

## Extracción de Nombres (F1 / B1)

| Atributo | Casos | Aciertos | Errores | Acierto (Wilson 95%) | Cobertura | Afirmado Incorrecto | Dictamen |
|---|---:|---:|---:|---|---:|---:|---|
| `marca` | 160 | 152 | 8 | 95.00% [90.4%, 97.4%] | 97.8% | 3.12% | **NO CUMPLE** |
| `unidades` | 115 | 107 | 8 | 93.04% [86.9%, 96.4%] | 100.0% | 6.96% | **NO CUMPLE** |
| `contenido_total` | 115 | 111 | 4 | 96.52% [91.4%, 98.6%] | 98.3% | 2.61% | **NO CUMPLE** |
| `unidad_medida` | 115 | 114 | 1 | 99.13% [95.2%, 99.8%] | 98.3% | 0.00% | **CUMPLE** |

## Falsos Conflictos en Pares MATCH (B2) y Cobertura de Vetos

| Candado | MATCH Totales | En Conflicto (`c`) | Fracción | Wilson 95% |
|---|---:|---:|---:|---|
| `g_marca` | 180 | 1 | 0.56% | [0.1%, 3.1%] |
| `g_contenido` | 180 | 5 | 2.78% | [1.2%, 6.3%] |
| `g_pack` | 180 | 5 | 2.78% | [1.2%, 6.3%] |
| `g_envase` | 180 | 3 | 1.67% | [0.6%, 4.8%] |
| `g_cabeza` | 180 | 28 | 15.56% | [11.0%, 21.6%] |

| Atributo NON_MATCH | Candado | Casos NON_MATCH | Vetados (`c`) | Cobertura | Wilson 95% |
|---|---|---:|---:|---:|---|
| `contenido` | `g_contenido` | 83 | 54 | 65.06% | [54.3%, 74.4%] |
| `pack` | `g_pack` | 54 | 29 | 53.70% | [40.6%, 66.3%] |
| `presentacion` | `g_envase` | 23 | 8 | 34.78% | [18.8%, 55.1%] |

## Ordenadores (AUC en Z3–Z6), Fellegi-Sunter y Consistencia

- **AUC Z3–Z6** (MATCH=91, NON_MATCH=184): `tfidf`=0.9238 · `jw`=0.9214 · `jac`=0.9229 · `fs`=0.9630
- **Umbral Fellegi-Sunter (calibración):** `sin umbral`
- **Regla de la ausencia (algún candado `u`):** total=273 → {'MATCH': 126, 'NON_MATCH': 147, 'UNCERTAIN': 0}
- **Consistencia a ciegas (primera pasada pares):** repeticiones=60 · kappa=0.8630

## JSON Completo

```json
{
  "A1": {
    "dictamen": "NO CUMPLE",
    "errores_por_atributo": {
      "contenido": 1,
      "pack": 1,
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
            "n_efectivo": 34.7599183517673,
            "n_evaluados": 59,
            "p": 0.9928207505099533,
            "veredicto": "EVIDENCIA INSUFICIENTE",
            "wilson_95": [
              0.8879685737325774,
              0.9995857198023134
            ]
          },
          "sin_pesos": {
            "aciertos": 58,
            "errores": 1,
            "n": 59,
            "p": 0.9830508474576272,
            "wilson_95": [
              0.910042739450708,
              0.9970017661147945
            ]
          }
        },
        "n_efectivo": 34.7599183517673,
        "n_evaluados": 59,
        "p_ponderada": 0.9928207505099533,
        "por_categoria": {
          "alimentos": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 19.58224142114093,
                "n_evaluados": 32,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8360011940173112,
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
                "n_efectivo": 19.58224142114093,
                "n_evaluados": 32,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8360011940173112,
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
          "higiene": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 11.558334246440918,
                "n_evaluados": 14,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.7505512671870206,
                  0.9999999999999999
                ]
              },
              "sin_pesos": {
                "aciertos": 14,
                "errores": 0,
                "n": 14,
                "p": 1.0,
                "wilson_95": [
                  0.7846891945970195,
                  0.9999999999999999
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 11.558334246440918,
                "n_evaluados": 14,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.7505512671870206,
                  0.9999999999999999
                ]
              },
              "sin_pesos": {
                "aciertos": 14,
                "errores": 0,
                "n": 14,
                "p": 1.0,
                "wilson_95": [
                  0.7846891945970195,
                  0.9999999999999999
                ]
              }
            }
          },
          "limpieza": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 6.2487393627048,
                "n_evaluados": 11,
                "p": 0.924692444341142,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.5335432926596235,
                  0.9924706328993997
                ]
              },
              "sin_pesos": {
                "aciertos": 10,
                "errores": 1,
                "n": 11,
                "p": 0.9090909090909091,
                "wilson_95": [
                  0.6226415608917041,
                  0.9837678272946745
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 6.2487393627048,
                "n_evaluados": 11,
                "p": 0.924692444341142,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.5335432926596235,
                  0.9924706328993997
                ]
              },
              "sin_pesos": {
                "aciertos": 10,
                "errores": 1,
                "n": 11,
                "p": 0.9090909090909091,
                "wilson_95": [
                  0.6226415608917041,
                  0.9837678272946745
                ]
              }
            }
          },
          "mascotas": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 2.0,
                "n_evaluados": 2,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.34238022395464934,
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
                "n_efectivo": 2.0,
                "n_evaluados": 2,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.34238022395464934,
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
          }
        },
        "por_pareja": {
          "marketplace": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 3.0167161502429836,
                "n_evaluados": 4,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.4398715600534955,
                  1.0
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
                "n_efectivo": 3.0167161502429836,
                "n_evaluados": 4,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.4398715600534955,
                  1.0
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
          "metro-wong": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 22.119415313596683,
                "n_evaluados": 30,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8520289088704212,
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
                "n_efectivo": 22.119415313596683,
                "n_evaluados": 30,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8520289088704212,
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
          "plazavea-cencosud": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 21.665411364112536,
                "n_evaluados": 25,
                "p": 0.9696882050046443,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8018401254036723,
                  0.9960616223522293
                ]
              },
              "sin_pesos": {
                "aciertos": 24,
                "errores": 1,
                "n": 25,
                "p": 0.96,
                "wilson_95": [
                  0.8045593608838223,
                  0.9929037665766179
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 21.665411364112536,
                "n_evaluados": 25,
                "p": 0.9696882050046443,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8018401254036723,
                  0.9960616223522293
                ]
              },
              "sin_pesos": {
                "aciertos": 24,
                "errores": 1,
                "n": 25,
                "p": 0.96,
                "wilson_95": [
                  0.8045593608838223,
                  0.9929037665766179
                ]
              }
            }
          }
        },
        "sin_uncertain": {
          "ponderada": {
            "n_efectivo": 34.7599183517673,
            "n_evaluados": 59,
            "p": 0.9928207505099533,
            "veredicto": "EVIDENCIA INSUFICIENTE",
            "wilson_95": [
              0.8879685737325774,
              0.9995857198023134
            ]
          },
          "sin_pesos": {
            "aciertos": 58,
            "errores": 1,
            "n": 59,
            "p": 0.9830508474576272,
            "wilson_95": [
              0.910042739450708,
              0.9970017661147945
            ]
          }
        },
        "veredicto": "EVIDENCIA INSUFICIENTE"
      },
      "N2": {
        "estricta": {
          "ponderada": {
            "n_efectivo": 53.259201713394326,
            "n_evaluados": 71,
            "p": 0.9755683378376425,
            "veredicto": "NO CUMPLE",
            "wilson_95": [
              0.8923191189033671,
              0.9948296380325167
            ]
          },
          "sin_pesos": {
            "aciertos": 70,
            "errores": 1,
            "n": 71,
            "p": 0.9859154929577465,
            "wilson_95": [
              0.9244394940234428,
              0.997509396756987
            ]
          }
        },
        "n_efectivo": 53.259201713394326,
        "n_evaluados": 71,
        "p_ponderada": 0.9755683378376425,
        "por_categoria": {
          "alimentos": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 38.16985610468896,
                "n_evaluados": 48,
                "p": 0.9682593289779647,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8572990891154765,
                  0.9935855457848936
                ]
              },
              "sin_pesos": {
                "aciertos": 47,
                "errores": 1,
                "n": 48,
                "p": 0.9791666666666666,
                "wilson_95": [
                  0.8910078189694375,
                  0.9963128890632689
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 38.16985610468896,
                "n_evaluados": 48,
                "p": 0.9682593289779647,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8572990891154765,
                  0.9935855457848936
                ]
              },
              "sin_pesos": {
                "aciertos": 47,
                "errores": 1,
                "n": 48,
                "p": 0.9791666666666666,
                "wilson_95": [
                  0.8910078189694375,
                  0.9963128890632689
                ]
              }
            }
          },
          "higiene": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 7.7632508833922245,
                "n_evaluados": 10,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6689741528060347,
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
                "n_efectivo": 7.7632508833922245,
                "n_evaluados": 10,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6689741528060347,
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
          "limpieza": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 7.64486051753637,
                "n_evaluados": 9,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6655622442741318,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 9,
                "errores": 0,
                "n": 9,
                "p": 1.0,
                "wilson_95": [
                  0.700854948272956,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 7.64486051753637,
                "n_evaluados": 9,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.6655622442741318,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 9,
                "errores": 0,
                "n": 9,
                "p": 1.0,
                "wilson_95": [
                  0.700854948272956,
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
                "n_efectivo": 10.845161290322581,
                "n_evaluados": 11,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.7384381950096665,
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
                "n_efectivo": 10.845161290322581,
                "n_evaluados": 11,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.7384381950096665,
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
          "plazavea-cencosud": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 21.991528325308845,
                "n_evaluados": 23,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8512963734866158,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 23,
                "errores": 0,
                "n": 23,
                "p": 1.0,
                "wilson_95": [
                  0.8568833796149266,
                  1.0
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 21.991528325308845,
                "n_evaluados": 23,
                "p": 1.0,
                "veredicto": "EVIDENCIA INSUFICIENTE",
                "wilson_95": [
                  0.8512963734866158,
                  1.0
                ]
              },
              "sin_pesos": {
                "aciertos": 23,
                "errores": 0,
                "n": 23,
                "p": 1.0,
                "wilson_95": [
                  0.8568833796149266,
                  1.0
                ]
              }
            }
          },
          "tottus-otras": {
            "estricta": {
              "ponderada": {
                "n_efectivo": 32.301828465883645,
                "n_evaluados": 37,
                "p": 0.9650078020508248,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8379214273611627,
                  0.9932482508621115
                ]
              },
              "sin_pesos": {
                "aciertos": 36,
                "errores": 1,
                "n": 37,
                "p": 0.972972972972973,
                "wilson_95": [
                  0.8617593000381216,
                  0.9952130256010299
                ]
              }
            },
            "sin_uncertain": {
              "ponderada": {
                "n_efectivo": 32.301828465883645,
                "n_evaluados": 37,
                "p": 0.9650078020508248,
                "veredicto": "NO CUMPLE",
                "wilson_95": [
                  0.8379214273611627,
                  0.9932482508621115
                ]
              },
              "sin_pesos": {
                "aciertos": 36,
                "errores": 1,
                "n": 37,
                "p": 0.972972972972973,
                "wilson_95": [
                  0.8617593000381216,
                  0.9952130256010299
                ]
              }
            }
          }
        },
        "sin_uncertain": {
          "ponderada": {
            "n_efectivo": 53.259201713394326,
            "n_evaluados": 71,
            "p": 0.9755683378376425,
            "veredicto": "NO CUMPLE",
            "wilson_95": [
              0.8923191189033671,
              0.9948296380325167
            ]
          },
          "sin_pesos": {
            "aciertos": 70,
            "errores": 1,
            "n": 71,
            "p": 0.9859154929577465,
            "wilson_95": [
              0.9244394940234428,
              0.997509396756987
            ]
          }
        },
        "veredicto": "NO CUMPLE"
      }
    }
  },
  "F1": {
    "distribucion_al_peso": {
      "false": 115,
      "null": 26,
      "true": 19
    },
    "distribucion_combo": {
      "false": 134,
      "true": 26
    },
    "n_etiquetados": 160,
    "n_total": 160,
    "por_atributo": {
      "contenido_total": {
        "acierto": {
          "p": 0.9652173913043478,
          "wilson_95": [
            0.9139670355837263,
            0.9863921573043065
          ]
        },
        "aciertos": 111,
        "afirmado_incorrecto": {
          "incorrectos": 3,
          "n": 115,
          "n_afirmados": 59,
          "p": 0.02608695652173913,
          "p_sobre_afirmados": 0.05084745762711865,
          "wilson_95": [
            0.01744271733720823,
            0.13916502310188572
          ]
        },
        "cobertura": {
          "afirmados": 59,
          "n_conocidos": 60,
          "p": 0.9833333333333333,
          "wilson_95": [
            0.9114487018291041,
            0.9970518402378096
          ]
        },
        "errores": 4,
        "n": 115,
        "umbral_b1": 0.98,
        "veredicto": "NO CUMPLE"
      },
      "marca": {
        "acierto": {
          "p": 0.95,
          "wilson_95": [
            0.9044490203678324,
            0.9744494036527249
          ]
        },
        "aciertos": 152,
        "afirmado_incorrecto": {
          "incorrectos": 5,
          "n": 160,
          "n_afirmados": 136,
          "p": 0.03125,
          "p_sobre_afirmados": 0.03676470588235294,
          "wilson_95": [
            0.015804086319454555,
            0.08317556529477296
          ]
        },
        "cobertura": {
          "afirmados": 132,
          "n_conocidos": 135,
          "p": 0.9777777777777777,
          "wilson_95": [
            0.9367032024946205,
            0.9924140873942013
          ]
        },
        "errores": 8,
        "n": 160,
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
          "p": 0.991304347826087,
          "wilson_95": [
            0.9523832731538339,
            0.9984633511110984
          ]
        },
        "aciertos": 114,
        "afirmado_incorrecto": {
          "incorrectos": 0,
          "n": 115,
          "n_afirmados": 59,
          "p": 0.0,
          "p_sobre_afirmados": 0.0,
          "wilson_95": [
            0.0,
            0.06112937143219893
          ]
        },
        "cobertura": {
          "afirmados": 59,
          "n_conocidos": 60,
          "p": 0.9833333333333333,
          "wilson_95": [
            0.9114487018291041,
            0.9970518402378096
          ]
        },
        "errores": 1,
        "n": 115,
        "umbral_b1": 0.98,
        "veredicto": "CUMPLE"
      },
      "unidades": {
        "acierto": {
          "p": 0.9304347826086956,
          "wilson_95": [
            0.868711271326892,
            0.9643313463919422
          ]
        },
        "aciertos": 107,
        "afirmado_incorrecto": {
          "incorrectos": 8,
          "n": 115,
          "n_afirmados": 115,
          "p": 0.06956521739130435,
          "p_sobre_afirmados": 0.06956521739130435,
          "wilson_95": [
            0.0356686536080579,
            0.13128872867310806
          ]
        },
        "cobertura": {
          "afirmados": 115,
          "n_conocidos": 115,
          "p": 1.0,
          "wilson_95": [
            0.9676757680572317,
            1.0
          ]
        },
        "errores": 8,
        "n": 115,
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
              0.8063923170025951,
              1.0
            ]
          },
          "aciertos": 16,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 16,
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
          "n": 16,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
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
            "incorrectos": 3,
            "n": 24,
            "n_afirmados": 10,
            "p": 0.125,
            "p_sobre_afirmados": 0.3,
            "wilson_95": [
              0.10779126655639398,
              0.6032218546540291
            ]
          },
          "cobertura": {
            "afirmados": 7,
            "n_conocidos": 9,
            "p": 0.7777777777777778,
            "wilson_95": [
              0.45258896669221177,
              0.9367748934594302
            ]
          },
          "errores": 5,
          "n": 24,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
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
      "metro": {
        "contenido_total": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8318207737404363,
              0.9999999999999999
            ]
          },
          "aciertos": 19,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 19,
            "n_afirmados": 10,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.2775328030260577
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
          "errores": 0,
          "n": 19,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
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
            "n_afirmados": 23,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.14311662038507353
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
          "errores": 0,
          "n": 28,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8318207737404363,
              0.9999999999999999
            ]
          },
          "aciertos": 19,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 19,
            "n_afirmados": 10,
            "p": 0.0,
            "p_sobre_afirmados": 0.0,
            "wilson_95": [
              0.0,
              0.2775328030260577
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
          "errores": 0,
          "n": 19,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidades": {
          "acierto": {
            "p": 0.8947368421052632,
            "wilson_95": [
              0.6860591708809097,
              0.9706414399668032
            ]
          },
          "aciertos": 17,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 19,
            "n_afirmados": 19,
            "p": 0.10526315789473684,
            "p_sobre_afirmados": 0.10526315789473684,
            "wilson_95": [
              0.029358560033196812,
              0.31394082911909027
            ]
          },
          "cobertura": {
            "afirmados": 19,
            "n_conocidos": 19,
            "p": 1.0,
            "wilson_95": [
              0.8318207737404363,
              0.9999999999999999
            ]
          },
          "errores": 2,
          "n": 19,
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
            "incorrectos": 0,
            "n": 28,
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
            "p": 0.9642857142857143,
            "wilson_95": [
              0.8228780209422653,
              0.9936674802210836
            ]
          },
          "aciertos": 27,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 28,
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
          "n": 28,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidades": {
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
          "umbral_b1": 0.97,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        }
      },
      "tottus": {
        "contenido_total": {
          "acierto": {
            "p": 0.96875,
            "wilson_95": [
              0.8425573603233156,
              0.9944621398972968
            ]
          },
          "aciertos": 31,
          "afirmado_incorrecto": {
            "incorrectos": 1,
            "n": 32,
            "n_afirmados": 16,
            "p": 0.03125,
            "p_sobre_afirmados": 0.0625,
            "wilson_95": [
              0.01111934464124728,
              0.28328737798148207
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
          "errores": 1,
          "n": 32,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "marca": {
          "acierto": {
            "p": 0.95,
            "wilson_95": [
              0.8349612250489412,
              0.9861793327384413
            ]
          },
          "aciertos": 38,
          "afirmado_incorrecto": {
            "incorrectos": 1,
            "n": 40,
            "n_afirmados": 39,
            "p": 0.025,
            "p_sobre_afirmados": 0.02564102564102564,
            "wilson_95": [
              0.004540703050750619,
              0.13180990297042533
            ]
          },
          "cobertura": {
            "afirmados": 38,
            "n_conocidos": 39,
            "p": 0.9743589743589743,
            "wilson_95": [
              0.8681900970295746,
              0.9954592969492493
            ]
          },
          "errores": 2,
          "n": 40,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidad_medida": {
          "acierto": {
            "p": 1.0,
            "wilson_95": [
              0.8928208002353198,
              1.0
            ]
          },
          "aciertos": 32,
          "afirmado_incorrecto": {
            "incorrectos": 0,
            "n": 32,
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
          "n": 32,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidades": {
          "acierto": {
            "p": 0.90625,
            "wilson_95": [
              0.7578184512368681,
              0.9675984489543291
            ]
          },
          "aciertos": 29,
          "afirmado_incorrecto": {
            "incorrectos": 3,
            "n": 32,
            "n_afirmados": 32,
            "p": 0.09375,
            "p_sobre_afirmados": 0.09375,
            "wilson_95": [
              0.03240155104567083,
              0.24218154876313192
            ]
          },
          "cobertura": {
            "afirmados": 32,
            "n_conocidos": 32,
            "p": 1.0,
            "wilson_95": [
              0.8928208002353198,
              1.0
            ]
          },
          "errores": 3,
          "n": 32,
          "umbral_b1": 0.97,
          "veredicto": "NO CUMPLE"
        }
      },
      "wong": {
        "contenido_total": {
          "acierto": {
            "p": 0.9,
            "wilson_95": [
              0.6989663528135878,
              0.9721335190383086
            ]
          },
          "aciertos": 18,
          "afirmado_incorrecto": {
            "incorrectos": 2,
            "n": 20,
            "n_afirmados": 12,
            "p": 0.1,
            "p_sobre_afirmados": 0.16666666666666666,
            "wilson_95": [
              0.04696514175692079,
              0.44803086461181113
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
          "errores": 2,
          "n": 20,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "marca": {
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
            "n_afirmados": 24,
            "p": 0.03571428571428571,
            "p_sobre_afirmados": 0.041666666666666664,
            "wilson_95": [
              0.007393456083597233,
              0.20241806658845338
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
          "errores": 1,
          "n": 28,
          "umbral_b1": 0.98,
          "veredicto": "NO CUMPLE"
        },
        "unidad_medida": {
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
          "n": 20,
          "umbral_b1": 0.98,
          "veredicto": "EVIDENCIA INSUFICIENTE"
        },
        "unidades": {
          "acierto": {
            "p": 0.85,
            "wilson_95": [
              0.6395811333571357,
              0.9476312545132735
            ]
          },
          "aciertos": 17,
          "afirmado_incorrecto": {
            "incorrectos": 3,
            "n": 20,
            "n_afirmados": 20,
            "p": 0.15,
            "p_sobre_afirmados": 0.15,
            "wilson_95": [
              0.05236874548672649,
              0.36041886664286427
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
          "errores": 3,
          "n": 20,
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
      "detectados_en_c": 54,
      "n_non_match": 83,
      "p": 0.6506024096385542,
      "wilson_95": [
        0.5434421856709801,
        0.7444387449588543
      ]
    },
    "pack": {
      "candado": "g_pack",
      "detectados_en_c": 29,
      "n_non_match": 54,
      "p": 0.5370370370370371,
      "wilson_95": [
        0.4060535592270908,
        0.6631009897307583
      ]
    },
    "presentacion": {
      "candado": "g_envase",
      "detectados_en_c": 8,
      "n_non_match": 23,
      "p": 0.34782608695652173,
      "wilson_95": [
        0.18811275843801456,
        0.5510966477661382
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
    "N1": 59,
    "N2": 71,
    "abstencion": 136,
    "veto": 124
  },
  "distribucion_etiquetas": {
    "por_categoria": {
      "alimentos": {
        "MATCH": 98,
        "NON_MATCH": 101,
        "UNCERTAIN": 1,
        "atributos_non_match": {
          "contenido": 38,
          "marca": 10,
          "otro": 5,
          "pack": 26,
          "presentacion": 15,
          "tipo": 18,
          "variante": 71
        },
        "atributos_uncertain": {
          "contenido": 1,
          "marca": 1,
          "pack": 1,
          "presentacion": 1,
          "tipo": 1,
          "variante": 1
        },
        "total": 200
      },
      "higiene": {
        "MATCH": 36,
        "NON_MATCH": 51,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 14,
          "marca": 2,
          "otro": 9,
          "pack": 16,
          "presentacion": 6,
          "tipo": 7,
          "variante": 32
        },
        "atributos_uncertain": {},
        "total": 87
      },
      "limpieza": {
        "MATCH": 31,
        "NON_MATCH": 33,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 19,
          "marca": 2,
          "otro": 4,
          "pack": 7,
          "presentacion": 1,
          "tipo": 4,
          "variante": 19
        },
        "atributos_uncertain": {},
        "total": 64
      },
      "mascotas": {
        "MATCH": 15,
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
        "total": 32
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
        "MATCH": 7,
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
        "total": 10
      },
      "metro-wong": {
        "MATCH": 47,
        "NON_MATCH": 44,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 16,
          "marca": 3,
          "otro": 4,
          "pack": 14,
          "presentacion": 4,
          "tipo": 12,
          "variante": 24
        },
        "atributos_uncertain": {},
        "total": 91
      },
      "plazavea-cencosud": {
        "MATCH": 80,
        "NON_MATCH": 79,
        "UNCERTAIN": 2,
        "atributos_non_match": {
          "contenido": 26,
          "marca": 9,
          "otro": 10,
          "pack": 19,
          "presentacion": 10,
          "tipo": 11,
          "variante": 57
        },
        "atributos_uncertain": {
          "contenido": 2,
          "marca": 2,
          "pack": 2,
          "presentacion": 2,
          "tipo": 2,
          "variante": 2
        },
        "total": 161
      },
      "tottus-otras": {
        "MATCH": 46,
        "NON_MATCH": 82,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 39,
          "marca": 2,
          "otro": 10,
          "pack": 20,
          "presentacion": 9,
          "tipo": 8,
          "variante": 55
        },
        "atributos_uncertain": {},
        "total": 128
      }
    },
    "por_zona": {
      "Z1": {
        "MATCH": 68,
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
        "total": 75
      },
      "Z2": {
        "MATCH": 21,
        "NON_MATCH": 19,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 8,
          "marca": 8,
          "otro": 2,
          "pack": 6,
          "presentacion": 3,
          "tipo": 6,
          "variante": 12
        },
        "atributos_uncertain": {},
        "total": 40
      },
      "Z3": {
        "MATCH": 74,
        "NON_MATCH": 1,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "variante": 1
        },
        "atributos_uncertain": {},
        "total": 75
      },
      "Z4": {
        "MATCH": 15,
        "NON_MATCH": 85,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 17,
          "marca": 1,
          "otro": 9,
          "pack": 21,
          "presentacion": 7,
          "tipo": 13,
          "variante": 66
        },
        "atributos_uncertain": {},
        "total": 100
      },
      "Z5": {
        "MATCH": 1,
        "NON_MATCH": 79,
        "UNCERTAIN": 0,
        "atributos_non_match": {
          "contenido": 49,
          "otro": 12,
          "pack": 20,
          "presentacion": 7,
          "tipo": 7,
          "variante": 36
        },
        "atributos_uncertain": {},
        "total": 80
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
      "MATCH": 180,
      "NON_MATCH": 208,
      "UNCERTAIN": 2,
      "atributos_uncertain": {
        "contenido": 2,
        "marca": 2,
        "pack": 2,
        "presentacion": 2,
        "tipo": 2,
        "variante": 2
      },
      "n": 390
    }
  },
  "division": "entrenamiento",
  "falsos_conflictos": {
    "con_algun_conflicto": 9,
    "n_match": 180,
    "ponderada": {
      "n_efectivo": 1.512573492266695,
      "p": 0.8204127067660046,
      "wilson_95": [
        0.19232129475298337,
        0.9887189877947236
      ]
    },
    "por_candado": {
      "g_cabeza": {
        "en_conflicto": 28,
        "n_match": 180,
        "p": 0.15555555555555556,
        "wilson_95": [
          0.10987007004316102,
          0.2156357176362919
        ]
      },
      "g_contenido": {
        "en_conflicto": 5,
        "n_match": 180,
        "p": 0.027777777777777776,
        "wilson_95": [
          0.011922121957608806,
          0.06336807082873787
        ]
      },
      "g_envase": {
        "en_conflicto": 3,
        "n_match": 180,
        "p": 0.016666666666666666,
        "wilson_95": [
          0.005684086576301466,
          0.04784822839325337
        ]
      },
      "g_marca": {
        "en_conflicto": 1,
        "n_match": 180,
        "p": 0.005555555555555556,
        "wilson_95": [
          0.0009813660563752335,
          0.03079307109638775
        ]
      },
      "g_pack": {
        "en_conflicto": 5,
        "n_match": 180,
        "p": 0.027777777777777776,
        "wilson_95": [
          0.011922121957608806,
          0.06336807082873787
        ]
      }
    },
    "por_codigo_z1_z2": {
      "con_algun_conflicto": 6,
      "n_match": 89,
      "ponderada": {
        "n_efectivo": 47.44129586672179,
        "p": 0.014993407594565135,
        "wilson_95": [
          0.0020676291963216964,
          0.10058037165015596
        ]
      },
      "sin_pesos": {
        "p": 0.06741573033707865,
        "wilson_95": [
          0.031261384870067986,
          0.13936776154985592
        ]
      }
    },
    "sin_pesos": {
      "p": 0.05,
      "wilson_95": [
        0.026525138353560254,
        0.09228081006637012
      ]
    },
    "umbral_b2": 0.03,
    "veredicto": "EVIDENCIA INSUFICIENTE"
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
    "acuerdo": 194,
    "adjudicacion": 33,
    "pendiente": 0,
    "primera": 184
  },
  "motor": "v1",
  "ordenadores_auc": {
    "fs": 0.9629718107978977,
    "jac": 0.9228977544194935,
    "jw": 0.9214046822742475,
    "n_match_z3_z6": 91,
    "n_non_match_z3_z6": 184,
    "tfidf": 0.9238234591495461
  },
  "pendientes": {
    "desacuerdo": 0,
    "falta_respuesta": 0
  },
  "recall_blocking": {
    "en_blocking": 82,
    "n_match_z1_z2": 82,
    "ponderada": {
      "n_efectivo": 47.18455675600427,
      "p": 1.0,
      "wilson_95": [
        0.9247156801620254,
        0.9999999999999999
      ]
    },
    "sin_pesos": {
      "p": 1.0,
      "wilson_95": [
        0.955249375635518,
        1.0
      ]
    },
    "umbral_b3": 0.98,
    "veredicto": "CUMPLE"
  },
  "regla_ausencia": {
    "distribucion": {
      "MATCH": 126,
      "NON_MATCH": 147,
      "UNCERTAIN": 0
    },
    "por_candado": {
      "g_contenido": {
        "MATCH": 34,
        "NON_MATCH": 78,
        "UNCERTAIN": 0,
        "total": 112
      },
      "g_envase": {
        "MATCH": 125,
        "NON_MATCH": 139,
        "UNCERTAIN": 0,
        "total": 264
      },
      "g_marca": {
        "MATCH": 8,
        "NON_MATCH": 3,
        "UNCERTAIN": 0,
        "total": 11
      },
      "g_pack": {
        "MATCH": 7,
        "NON_MATCH": 29,
        "UNCERTAIN": 0,
        "total": 36
      }
    },
    "total_con_algun_u": 273
  }
}
```
