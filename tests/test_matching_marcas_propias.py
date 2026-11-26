from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching import load_rules
from scripts.matching.extractor import CompiledRules, extract_record_v1


def test_submarcas_retail_consolidation() -> None:
    config = json.loads(Path("config/matching/marcas.json").read_text(encoding="utf-8"))
    assert "marcas_propias" in config
    assert "bells" in config["marcas_propias"]
    assert "tottus" in config["marcas_propias"]
    assert config["submarcas"].get("bellsfrescos") == "bells"
    assert config["submarcas"].get("bellsseleccion") == "bells"
    assert config["submarcas"].get("tottusxplend") == "tottus"


def test_extractor_resolves_retail_submarca_and_private_label_flag() -> None:
    compiled = CompiledRules(load_rules())
    assert "bells" in compiled.marcas_propias
    res_bells = extract_record_v1("Huevos Pardos Bell's Frescos 15 unidades", "Bell's Frescos", "un", compiled=compiled)
    assert res_bells["marca_norm"] == "bellsfrescos"
    assert res_bells["marca_madre"] == "bells"
    assert res_bells["es_marca_propia"] is True

    res_tottus = extract_record_v1("Panetón Tottus Xplend Caja 900g", "Tottus Xplend", "un", compiled=compiled)
    assert res_tottus["marca_madre"] == "tottus"
    assert res_tottus["es_marca_propia"] is True

    res_wong = extract_record_v1("Salsa Pesto Wong Pote 250 g", "Wong", "un", compiled=compiled)
    assert res_wong["marca_norm"] == "wong"
    assert res_wong["es_marca_propia"] is True

    res_nat = extract_record_v1("Leche Gloria Entera 400g", "Gloria", "un", compiled=compiled)
    assert res_nat["es_marca_propia"] is False
