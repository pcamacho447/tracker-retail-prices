import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching.fs_model import fit_fs_v1, train_and_save_fs_model, load_fs_model


def test_fit_fs_v1_excludes_repeats_and_preserves_signs():
    rows = []
    for i in range(40):
        rows.append({
            "item_id": f"M{i}", "rep_of": None, "zona": "Z3", "division": "entrenamiento",
            "pi": 0.2, "etiqueta": "MATCH",
            "g_marca": "e", "g_contenido": "e", "g_pack": "e", "g_nucleo": "igual",
            "g_envase": "e", "g_cabeza": "e", "g_residuo": "e", "tfidf": 0.92,
        })
    for i in range(40):
        rows.append({
            "item_id": f"N{i}", "rep_of": None, "zona": "Z5", "division": "entrenamiento",
            "pi": 0.05, "etiqueta": "NON_MATCH",
            "g_marca": "c", "g_contenido": "c", "g_pack": "c", "g_nucleo": "difiere",
            "g_envase": "c", "g_cabeza": "c", "g_residuo": "c", "tfidf": 0.35,
        })
    w = fit_fs_v1(rows)
    assert w["g_residuo"]["e"] > w["g_residuo"]["c"]
    assert w["g_contenido"]["e"] > w["g_contenido"]["c"]
    assert w["g_marca"]["e"] > w["g_marca"]["c"]


def test_train_and_load_fs_model_roundtrip(tmp_path):
    fx = ROOT_DIR / "tests" / "fixtures" / "matching"
    out_p = tmp_path / "fs_weights_v1.json"
    m1 = train_and_save_fs_model(fx, out_path=out_p)
    m2 = load_fs_model(out_p)
    assert m1.model_version == m2.model_version
    assert m1.model_version.startswith("fs-v1.0.0+")
    assert m1.weights["g_contenido"]["e"] > m1.weights["g_contenido"]["c"]
    assert m1.weights["g_residuo"]["e"] > m1.weights["g_residuo"]["c"]
    s_good = m2.score({"g_marca": "e", "g_contenido": "e", "g_pack": "e", "g_nucleo": "igual", "g_envase": "e", "g_cabeza": "e", "g_residuo": "e"}, tfidf=0.95)
    s_bad = m2.score({"g_marca": "c", "g_contenido": "c", "g_pack": "c", "g_nucleo": "difiere", "g_envase": "c", "g_cabeza": "c", "g_residuo": "c"}, tfidf=0.2)
    assert s_good > s_bad
