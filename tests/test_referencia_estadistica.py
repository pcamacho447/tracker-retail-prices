import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import pytest
from scripts.referencia.estadistica import wilson, weighted_proportion, cohen_kappa, auc, precision_verdict

def test_wilson_known_values():
    assert wilson(150, 150)[0] == pytest.approx(0.9750, abs=1e-4)
    assert wilson(199, 200)[0] == pytest.approx(0.9722, abs=1e-4)
    assert wilson(0, 0) == (0.0, 1.0)

def test_weighted_proportion():
    p, n_eff = weighted_proportion([True, True, False], [1.0, 1.0, 2.0])
    assert p == pytest.approx(0.5)
    assert n_eff == pytest.approx(16 / 6)

def test_cohen_kappa():
    assert cohen_kappa(["a", "a", "b", "b"], ["a", "a", "b", "a"]) == pytest.approx(0.5)

def test_auc_ties_count_half():
    assert auc([0.9, 0.8], [0.1, 0.8]) == pytest.approx(0.875)

def test_precision_verdict_requires_sample_size():
    assert precision_verdict(150, 150) == "CUMPLE"
    assert precision_verdict(124, 124) == "EVIDENCIA INSUFICIENTE"   # cero errores, muestra chica
    assert precision_verdict(184, 185) == "CUMPLE"                   # un error con 185
    assert precision_verdict(183, 184) == "EVIDENCIA INSUFICIENTE"
    assert precision_verdict(193, 195) == "NO CUMPLE"
    assert precision_verdict(0, 0) == "EVIDENCIA INSUFICIENTE"
