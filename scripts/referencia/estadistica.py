"""Estadística para el conjunto de referencia y evaluación."""

from __future__ import annotations

import math
from collections import Counter


def wilson(k: float, n: float, z: float = 1.959964) -> tuple[float, float]:
    """Intervalo de confianza Wilson (inferior, superior).

    Devuelve (0.0, 1.0) si n == 0. Acepta n fraccionario (tamaño efectivo).
    """
    if n <= 0:
        return 0.0, 1.0

    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    margin = (z / denom) * math.sqrt((p * (1.0 - p) / n) + (z2 / (4.0 * (n * n))))

    lower = max(0.0, center - margin)
    upper = min(1.0, center + margin)
    return lower, upper


def weighted_proportion(hits: list[bool], weights: list[float]) -> tuple[float, float]:
    """Proporción de Hájek y tamaño efectivo de Kish, (Σw)² / Σw²."""
    if not hits or not weights:
        return 0.0, 0.0

    sum_w = sum(weights)
    if sum_w == 0:
        return 0.0, 0.0

    # Hájek ratio estimator
    weighted_hits = sum(w for h, w in zip(hits, weights, strict=True) if h)
    p = weighted_hits / sum_w

    sum_w2 = sum(w * w for w in weights)
    n_eff = (sum_w * sum_w) / sum_w2 if sum_w2 > 0 else 0.0

    return p, n_eff


def cohen_kappa(a: list[str], b: list[str]) -> float:
    """Cohen's kappa for two raters with categorical ratings."""
    if not a or not b or len(a) != len(b):
        return 0.0

    n = len(a)
    p_o = sum(1 for x, y in zip(a, b, strict=True) if x == y) / n

    counter_a = Counter(a)
    counter_b = Counter(b)
    categories = set(counter_a.keys()) | set(counter_b.keys())

    p_e = sum((counter_a[c] / n) * (counter_b[c] / n) for c in categories)

    if p_e == 1.0:
        return 1.0
    return (p_o - p_e) / (1.0 - p_e)


def auc(pos: list[float], neg: list[float]) -> float:
    """Mann-Whitney U AUC; un empate cuenta 0.5."""
    if not pos or not neg:
        return 0.0

    # For each pair (p, n), p > n is 1.0, p == n is 0.5, p < n is 0.0
    # Equivalent to Mann-Whitney statistic / (n_pos * n_neg)
    total = 0.0
    for p in pos:
        for n in neg:
            if p > n:
                total += 1.0
            elif p == n:
                total += 0.5
    return total / (len(pos) * len(neg))


def precision_verdict(
    k_ok: float, n: float, point_min: float = 0.99, lower_min: float = 0.97
) -> str:
    """Devuelve 'CUMPLE', 'NO CUMPLE' o 'EVIDENCIA INSUFICIENTE'.

    Regla:
    - n == 0 o (k_ok/n >= point_min y límite inferior < lower_min): EVIDENCIA INSUFICIENTE.
    - k_ok/n < point_min: NO CUMPLE.
    - En otro caso: CUMPLE.
    """
    if n <= 0:
        return "EVIDENCIA INSUFICIENTE"

    p = k_ok / n
    if p < point_min:
        return "NO CUMPLE"

    lower, _ = wilson(k_ok, n)
    if lower < lower_min:
        return "EVIDENCIA INSUFICIENTE"

    return "CUMPLE"
