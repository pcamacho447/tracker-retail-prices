from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.tables import department_of


def test_tottus_alimentos_queries_partitioned() -> None:
    config_path = Path("config/catalog/tottus.json")
    data = json.loads(config_path.read_text(encoding="utf-8"))
    queries = [q["query"] for q in data["queries"]]

    monolithic = {
        "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?sortBy=derived.price.search%2Casc",
        "/tottus-pe/category/cat7040473/Alimentos-y-bebidas?sortBy=derived.price.search%2Cdesc",
    }
    assert not any(q in monolithic for q in queries), (
        "Las queries monolíticas de cat7040473 deben reemplazarse por subcategorías"
    )

    alimentos_queries = [q for q in queries if "cat7040473" in q]
    assert len(alimentos_queries) >= 4, (
        "Tottus alimentos debe estar particionado en subcategorías para evitar huecos en tramo medio"
    )
    for q in alimentos_queries:
        assert "f.product.L1_category_paths=" in q
        assert department_of("tottus", None, q) == "Alimentos y bebidas"


def test_tottus_checks_stay_under_2500_cap() -> None:
    config_path = Path("config/catalog/tottus.json")
    data = json.loads(config_path.read_text(encoding="utf-8"))
    checks = data.get("checks", [])
    assert len(checks) >= 4
    for chk in checks:
        assert chk.get("total") is not None
        assert chk["total"] <= 2500, f"Check {chk['query']} excede tope 2500: {chk['total']}"
