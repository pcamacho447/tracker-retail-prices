import json
import sys
from pathlib import Path
import polars as pl

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching.fichas import build_fichas, compute_fingerprint


def _setup_fake_repo(tmp_path: Path, raw_name_a: str = "Leche Gloria Lata 390g") -> Path:
    prod_dir = tmp_path / "data" / "tablas" / "productos"
    prod_dir.mkdir(parents=True, exist_ok=True)
    df_prod = pl.DataFrame({
        "retailer": ["metro", "plazavea"],
        "sku_id": ["m1", "p1"],
        "raw_name": [raw_name_a, "Agua San Luis Botella 750ml Paquete 6un"],
        "brand": ["GLORIA", "SAN LUIS"],
        "category_path": ["/Lacteos", "/Bebidas"],
        "gtin": ["7750000000001", "7750000000002"],
        "gtin_interno": [False, False],
        "measurement_unit": ["un", "un"],
        "last_seen": ["2026-11-25", "2026-11-25"],
    })
    df_prod.write_parquet(prod_dir / "2026-11_12.parquet")

    # Bronze sintético con atributos de origen
    b_metro = tmp_path / "data" / "bronze" / "dt=2026-11-25" / "retailer=metro"
    b_pv = tmp_path / "data" / "bronze" / "dt=2026-11-25" / "retailer=plazavea"
    b_metro.mkdir(parents=True, exist_ok=True)
    b_pv.mkdir(parents=True, exist_ok=True)

    pl.DataFrame({
        "sku_id": ["m1"],
        "raw_payload": [json.dumps({"Tipo de Producto": ["Leche Evaporada"]})],
    }).write_parquet(b_metro / "part-1.parquet")

    pl.DataFrame({
        "sku_id": ["p1"],
        "raw_payload": [json.dumps({"Contenido Neto": ["750 ml"], "Presentación/Empaque": ["Botella"], "Unidades Por Paquete": ["6"]})],
    }).write_parquet(b_pv / "part-1.parquet")
    return tmp_path


def test_fingerprint_collapses_whitespace():
    h1 = compute_fingerprint("Leche  Gloria  390g", " GLORIA ", "/Lacteos", "7751", False, "Leche", None, None, None)
    h2 = compute_fingerprint("Leche Gloria 390g", "GLORIA", "/Lacteos", "7751", False, "Leche", None, None, None)
    assert h1 == h2


def test_build_fichas_incremental_idempotent_and_preserves_origin(tmp_path):
    repo = _setup_fake_repo(tmp_path)

    # 1. Dry-run no escribe archivo
    st_dry = build_fichas(repo, dry_run=True)
    assert st_dry["nuevos"] == 2
    assert not (repo / "data/tablas/fichas/fichas.parquet").exists()

    # 2. Primera corrida real
    st1 = build_fichas(repo)
    assert st1["total"] == 2
    assert st1["nuevos"] == 2
    assert st1["reprocesados"] == 0
    assert st1["origen"]["tipo_producto"] == 1
    assert st1["origen"]["contenido_neto"] == 1
    assert st1["origen"]["presentacion"] == 1

    # 3. Segunda corrida sin cambios -> 0 reprocesados, 2 sin cambios
    st2 = build_fichas(repo)
    assert st2["nuevos"] == 0
    assert st2["reprocesados"] == 0
    assert st2["sin_cambios"] == 2

    # 4. Si el bronze se borra, los atributos de origen previos se conservan
    import shutil
    shutil.rmtree(repo / "data/bronze")
    st3 = build_fichas(repo)
    assert st3["sin_cambios"] == 2
    assert st3["origen"]["tipo_producto"] == 1
    assert st3["origen"]["contenido_neto"] == 1

    # 5. Si solo cambian espacios en raw_name -> huella igual -> 0 reprocesados
    _setup_fake_repo(tmp_path, raw_name_a="Leche   Gloria   Lata  390g")
    st4 = build_fichas(repo)
    assert st4["reprocesados"] == 0
    assert st4["sin_cambios"] == 2

    # 6. Con force=True -> reprocesa todos aunque huella y version_reglas no cambien
    st5 = build_fichas(repo, force=True)
    assert st5["reprocesados"] == 2
    assert st5["sin_cambios"] == 0
