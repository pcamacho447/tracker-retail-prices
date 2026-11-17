import json
import sys
from datetime import date
from pathlib import Path
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.referencia.baseline_v0 import load_day, extract_v0
from scripts.referencia.muestreo import (
    SEMILLA,
    stable_key,
    allocate,
    related_groups,
    assign_divisions,
    main,
)
from tests.referencia_helpers import write_day

def test_allocate_floor_and_largest_remainder():
    assert allocate({"a": 100, "b": 10, "c": 0}, 20, floor_frac=0.25) == {"a": 15, "b": 5, "c": 0}
    assert allocate({"a": 3, "b": 3}, 10) == {"a": 3, "b": 3}

def test_balanced_assignment_hits_targets():
    # Grupos sintéticos con tamaños y zonas mezcladas: cada zona queda a ±3 de su meta por división
    pairs = []
    # Create 300 Z1, 100 Z2, 300 Z3, 250 Z4, 200 Z5, 50 Z6
    z_counts = {"Z1": 300, "Z2": 100, "Z3": 300, "Z4": 250, "Z5": 200, "Z6": 50}
    p_id = 1
    for z, count in z_counts.items():
        for i in range(count):
            pairs.append({
                "item_id": f"P{p_id:04d}",
                "rep_of": None,
                "zona": z,
                "pareja": "metro-wong",
                "a": {"retailer": "metro", "sku_id": f"m_{p_id}", "key": f"metro:m_{p_id}"},
                "b": {"retailer": "wong", "sku_id": f"w_{p_id}", "key": f"wong:w_{p_id}"},
            })
            p_id += 1

    names = []
    n_id = 1
    t_counts = {"tottus": 100, "plazavea": 100, "metro": 70, "wong": 70, "marketplace": 60}
    for t, count in t_counts.items():
        for i in range(count):
            names.append({
                "item_id": f"N{n_id:03d}",
                "rep_of": None,
                "tienda": t,
                "producto": {"retailer": t, "sku_id": f"s_{n_id}", "key": f"{t}:s_{n_id}"},
            })
            n_id += 1

    assign_divisions(pairs, names)
    # Check Z1 and Z3: 75/30/195 (0.25 / 0.10 / 0.65)
    for z in ("Z1", "Z3"):
        ent = sum(1 for p in pairs if p["zona"] == z and p["division"] == "entrenamiento")
        cal = sum(1 for p in pairs if p["zona"] == z and p["division"] == "calibracion")
        tst = sum(1 for p in pairs if p["zona"] == z and p["division"] == "test")
        assert abs(ent - 75) <= 3
        assert abs(cal - 30) <= 3
        assert abs(tst - 195) <= 3

def test_no_sku_in_two_divisions(tmp_path):
    rows = []
    for i in range(50):
        rows.append({
            "retailer": "plazavea",
            "sku_id": f"p_{i}",
            "raw_name": f"Producto {i} 100g",
            "brand": f"Marca_{i // 5}",
            "departamento": "Abarrotes",
            "gtin": f"77500000{i:05d}",
            "gtin_interno": False,
        })
        rows.append({
            "retailer": "metro",
            "sku_id": f"m_{i}",
            "raw_name": f"Producto {i} 100g",
            "brand": f"Marca_{i // 5}",
            "departamento": "Abarrotes",
            "gtin": f"77500000{i:05d}",
            "gtin_interno": False,
        })
    write_day(tmp_path, date(2026, 11, 15), rows)

    out = tmp_path / "matching"
    rc = main(["--dt", "2026-11-15", "--repo", str(tmp_path), "--out", str(out)])
    assert rc == 0

    sku_divisions = {}
    for div in ("entrenamiento", "calibracion", "test"):
        with (out / f"pares_{div}.jsonl").open() as f:
            for line in f:
                item = json.loads(line)
                for side in ("a", "b"):
                    k = f"{item[side]['retailer']}:{item[side]['sku_id']}"
                    if k in sku_divisions:
                        assert sku_divisions[k] == div, f"SKU {k} en {sku_divisions[k]} y {div}"
                    sku_divisions[k] = div

        with (out / f"nombres_{div}.jsonl").open() as f:
            for line in f:
                item = json.loads(line)
                prod = item["producto"]
                k = f"{prod['retailer']}:{prod['sku_id']}"
                if k in sku_divisions:
                    assert sku_divisions[k] == div, f"SKU {k} en {sku_divisions[k]} y {div}"
                sku_divisions[k] = div

def test_no_brand_or_code_in_two_divisions(tmp_path):
    rows = []
    for i in range(50):
        rows.append({
            "retailer": "plazavea",
            "sku_id": f"p_{i}",
            "raw_name": f"Producto {i} 100g",
            "brand": f"Marca_{i // 5}",
            "departamento": "Abarrotes",
            "gtin": f"77500000{i:05d}",
            "gtin_interno": False,
        })
        rows.append({
            "retailer": "metro",
            "sku_id": f"m_{i}",
            "raw_name": f"Producto {i} 100g",
            "brand": f"Marca_{i // 5}",
            "departamento": "Abarrotes",
            "gtin": f"77500000{i:05d}",
            "gtin_interno": False,
        })
    write_day(tmp_path, date(2026, 11, 15), rows)

    out = tmp_path / "matching"
    rc = main(["--dt", "2026-11-15", "--repo", str(tmp_path), "--out", str(out)])
    assert rc == 0

    brand_divisions = {}
    gtin_divisions = {}
    for div in ("entrenamiento", "calibracion", "test"):
        with (out / f"pares_{div}.jsonl").open() as f:
            for line in f:
                item = json.loads(line)
                for side in ("a", "b"):
                    bk = item[side].get("brand")
                    if bk:
                        bk_key = bk.lower().replace(" ", "")
                        if bk_key:
                            assert brand_divisions.get(bk_key, div) == div
                            brand_divisions[bk_key] = div
                    gtin = item[side].get("gtin")
                    if gtin:
                        assert gtin_divisions.get(gtin, div) == div
                        gtin_divisions[gtin] = div

def test_pilot_is_disjoint_and_never_in_reference(tmp_path):
    rows = []
    for i in range(30):
        rows.append({
            "retailer": "plazavea",
            "sku_id": f"p_{i}",
            "raw_name": f"Producto {i} 100g",
            "brand": f"Marca_{i}",
            "departamento": "Abarrotes",
            "gtin": f"77500000{i:05d}",
            "gtin_interno": False,
        })
        rows.append({
            "retailer": "metro",
            "sku_id": f"m_{i}",
            "raw_name": f"Producto {i} 100g",
            "brand": f"Marca_{i}",
            "departamento": "Abarrotes",
            "gtin": f"77500000{i:05d}",
            "gtin_interno": False,
        })
    write_day(tmp_path, date(2026, 11, 15), rows)
    out = tmp_path / "matching"
    rc = main(["--dt", "2026-11-15", "--repo", str(tmp_path), "--out", str(out)])
    assert rc == 0

    pilot_skus = set()
    with (out / "pares_piloto.jsonl").open() as f:
        for line in f:
            item = json.loads(line)
            assert item["division"] == "piloto"
            pilot_skus.add(f"{item['a']['retailer']}:{item['a']['sku_id']}")
            pilot_skus.add(f"{item['b']['retailer']}:{item['b']['sku_id']}")

    with (out / "nombres_piloto.jsonl").open() as f:
        for line in f:
            item = json.loads(line)
            assert item["division"] == "piloto"
            pilot_skus.add(f"{item['producto']['retailer']}:{item['producto']['sku_id']}")

    for div in ("entrenamiento", "calibracion", "test"):
        with (out / f"pares_{div}.jsonl").open() as f:
            for line in f:
                item = json.loads(line)
                assert f"{item['a']['retailer']}:{item['a']['sku_id']}" not in pilot_skus
                assert f"{item['b']['retailer']}:{item['b']['sku_id']}" not in pilot_skus
        with (out / f"nombres_{div}.jsonl").open() as f:
            for line in f:
                item = json.loads(line)
                assert f"{item['producto']['retailer']}:{item['producto']['sku_id']}" not in pilot_skus

def test_rehacer_referencia_keeps_pilot(tmp_path):
    rows = []
    for i in range(30):
        rows.append({
            "retailer": "plazavea",
            "sku_id": f"p_{i}",
            "raw_name": f"Producto {i} 100g",
            "brand": f"Marca_{i}",
            "departamento": "Abarrotes",
            "gtin": f"77500000{i:05d}",
            "gtin_interno": False,
        })
        rows.append({
            "retailer": "metro",
            "sku_id": f"m_{i}",
            "raw_name": f"Producto {i} 100g",
            "brand": f"Marca_{i}",
            "departamento": "Abarrotes",
            "gtin": f"77500000{i:05d}",
            "gtin_interno": False,
        })
    write_day(tmp_path, date(2026, 11, 15), rows)
    out = tmp_path / "matching"
    main(["--dt", "2026-11-15", "--repo", str(tmp_path), "--out", str(out)])

    pilot_pairs_bytes = (out / "pares_piloto.jsonl").read_bytes()
    pilot_names_bytes = (out / "nombres_piloto.jsonl").read_bytes()

    (out / "etiquetas_piloto_pares.jsonl").write_text('{"item_id": "P0001", "etiqueta": "MATCH"}\n')

    rc = main(["--dt", "2026-11-15", "--repo", str(tmp_path), "--out", str(out), "--rehacer-referencia"])
    assert rc == 0
    assert (out / "pares_piloto.jsonl").read_bytes() == pilot_pairs_bytes
    assert (out / "nombres_piloto.jsonl").read_bytes() == pilot_names_bytes
    assert '{"item_id": "P0001", "etiqueta": "MATCH"}\n' in (out / "etiquetas_piloto_pares.jsonl").read_text()

def test_sampling_is_deterministic(tmp_path):
    rows = [
        {"retailer": "metro", "sku_id": "1", "raw_name": "Arroz 1kg", "brand": "Costeño", "departamento": "Abarrotes"},
        {"retailer": "wong", "sku_id": "2", "raw_name": "Arroz 1kg", "brand": "Costeño", "departamento": "Abarrotes"},
    ]
    write_day(tmp_path, date(2026, 11, 15), rows)
    out1 = tmp_path / "m1"
    out2 = tmp_path / "m2"
    main(["--dt", "2026-11-15", "--repo", str(tmp_path), "--out", str(out1)])
    main(["--dt", "2026-11-15", "--repo", str(tmp_path), "--out", str(out2)])

    files = ["pares_piloto.jsonl", "nombres_piloto.jsonl", "idf_v0.json", "universo.json"]
    for f in files:
        assert (out1 / f).read_bytes() == (out2 / f).read_bytes()

def test_pi_and_quotas_recorded(tmp_path):
    rows = [
        {"retailer": "metro", "sku_id": "1", "raw_name": "Arroz 1kg", "brand": "Costeño", "departamento": "Abarrotes"},
        {"retailer": "wong", "sku_id": "2", "raw_name": "Arroz 1kg", "brand": "Costeño", "departamento": "Abarrotes"},
    ]
    write_day(tmp_path, date(2026, 11, 15), rows)
    out = tmp_path / "m"
    main(["--dt", "2026-11-15", "--repo", str(tmp_path), "--out", str(out)])
    with (out / "universo.json").open() as f:
        u = json.load(f)
        assert "f2_poblacion_N" in u
        assert "f2_cuotas_logradas" in u

def test_repeats_are_hidden_and_late(tmp_path):
    # Generar suficientes items para tener repeticiones
    rows = []
    for i in range(40):
        rows.append({"retailer": "metro", "sku_id": f"m_{i}", "raw_name": f"Arroz {i} 1kg", "brand": f"Marca_{i}", "departamento": "Abarrotes"})
        rows.append({"retailer": "wong", "sku_id": f"w_{i}", "raw_name": f"Arroz {i} 1kg", "brand": f"Marca_{i}", "departamento": "Abarrotes"})
    write_day(tmp_path, date(2026, 11, 15), rows)
    out = tmp_path / "m"
    main(["--dt", "2026-11-15", "--repo", str(tmp_path), "--out", str(out)])

    for div in ("entrenamiento", "calibracion", "test"):
        with (out / f"pares_{div}.jsonl").open() as f:
            for line in f:
                item = json.loads(line)
                if item.get("rep_of"):
                    assert item["division"] == div

def test_refuses_when_labels_exist(tmp_path):
    rows = [
        {"retailer": "metro", "sku_id": "1", "raw_name": "Arroz 1kg", "brand": "Costeño", "departamento": "Abarrotes"},
        {"retailer": "wong", "sku_id": "2", "raw_name": "Arroz 1kg", "brand": "Costeño", "departamento": "Abarrotes"},
    ]
    write_day(tmp_path, date(2026, 11, 15), rows)
    out = tmp_path / "matching"
    out.mkdir(parents=True, exist_ok=True)
    (out / "etiquetas_pares.jsonl").write_text('{"item_id": "P0001", "etiqueta": "MATCH"}\n')

    rc = main(["--dt", "2026-11-15", "--repo", str(tmp_path), "--out", str(out), "--rehacer-referencia"])
    assert rc != 0

def test_marketplace_only_in_code_zones(tmp_path):
    rows = [
        {"retailer": "plazavea", "sku_id": "p1", "raw_name": "Arroz 1kg", "brand": "Costeño", "gtin": "7751111111111", "es_marketplace": True, "departamento": "Abarrotes"},
        {"retailer": "metro", "sku_id": "m1", "raw_name": "Arroz 1kg", "brand": "Costeño", "gtin": "7751111111111", "es_marketplace": False, "departamento": "Abarrotes"},
    ]
    write_day(tmp_path, date(2026, 11, 15), rows)
    out = tmp_path / "m"
    main(["--dt", "2026-11-15", "--repo", str(tmp_path), "--out", str(out)])

    for fn in ["pares_piloto.jsonl", "pares_entrenamiento.jsonl", "pares_calibracion.jsonl", "pares_test.jsonl"]:
        p = out / fn
        if p.exists():
            with p.open() as f:
                for line in f:
                    item = json.loads(line)
                    if item["pareja"] == "marketplace":
                        assert item["zona"] in ("Z1", "Z2")

def test_pareja_quotas_follow_table():
    from scripts.referencia.muestreo import allocate_parejas_zone, CUOTAS_F2_ZONA_PAREJA
    # población sobrada en todas las parejas: logrado por zona × pareja == CUOTAS_F2_ZONA_PAREJA
    for z, cfg in CUOTAS_F2_ZONA_PAREJA.items():
        z_pop = {par: 10000 for par in cfg}
        alloc = allocate_parejas_zone(cfg, z_pop)
        assert alloc == cfg

def test_pareja_shortfall_goes_to_same_zone():
    from scripts.referencia.muestreo import allocate_parejas_zone
    # Z2 metro-wong con 23 pares disponibles: logra 23 y los 7 que faltan van a las otras parejas de Z2;
    # el total de Z2 sigue siendo 100
    cfg = {"metro-wong": 30, "plazavea-cencosud": 60, "marketplace": 10}
    pop = {"metro-wong": 23, "plazavea-cencosud": 500, "marketplace": 50}
    alloc = allocate_parejas_zone(cfg, pop)
    assert alloc["metro-wong"] == 23
    assert alloc["plazavea-cencosud"] == 66
    assert alloc["marketplace"] == 11
    assert sum(alloc.values()) == 100

def test_reference_ids_follow_queue_order(tmp_path):
    rows = []
    for i in range(50):
        rows.append({
            "retailer": "plazavea",
            "sku_id": f"p_{i}",
            "raw_name": f"Producto {i} 100g",
            "brand": f"Marca_{i // 5}",
            "departamento": "Abarrotes",
            "gtin": f"77500000{i:05d}",
            "gtin_interno": False,
        })
        rows.append({
            "retailer": "metro",
            "sku_id": f"m_{i}",
            "raw_name": f"Producto {i} 100g",
            "brand": f"Marca_{i // 5}",
            "departamento": "Abarrotes",
            "gtin": f"77500000{i:05d}",
            "gtin_interno": False,
        })
    write_day(tmp_path, date(2026, 11, 15), rows)
    out = tmp_path / "matching"
    main(["--dt", "2026-11-15", "--repo", str(tmp_path), "--out", str(out)])

    ref_pairs = []
    for d in ("entrenamiento", "calibracion", "test"):
        with (out / f"pares_{d}.jsonl").open() as f:
            for l in f:
                if l.strip():
                    ref_pairs.append(json.loads(l))
    by_ord_p = [i["item_id"] for i in sorted(ref_pairs, key=lambda x: x["orden"])]
    assert by_ord_p == sorted(by_ord_p)
    assert by_ord_p[0] == "R0001"

    ref_names = []
    for d in ("entrenamiento", "calibracion", "test"):
        with (out / f"nombres_{d}.jsonl").open() as f:
            for l in f:
                if l.strip():
                    ref_names.append(json.loads(l))
    by_ord_n = [i["item_id"] for i in sorted(ref_names, key=lambda x: x["orden"])]
    assert by_ord_n == sorted(by_ord_n)
    assert by_ord_n[0] == "RN001"

def test_reference_and_pilot_ids_never_collide(tmp_path):
    rows = []
    for i in range(50):
        rows.append({
            "retailer": "plazavea",
            "sku_id": f"p_{i}",
            "raw_name": f"Producto {i} 100g",
            "brand": f"Marca_{i // 5}",
            "departamento": "Abarrotes",
            "gtin": f"77500000{i:05d}",
            "gtin_interno": False,
        })
        rows.append({
            "retailer": "metro",
            "sku_id": f"m_{i}",
            "raw_name": f"Producto {i} 100g",
            "brand": f"Marca_{i // 5}",
            "departamento": "Abarrotes",
            "gtin": f"77500000{i:05d}",
            "gtin_interno": False,
        })
    write_day(tmp_path, date(2026, 11, 15), rows)
    out = tmp_path / "matching"
    main(["--dt", "2026-11-15", "--repo", str(tmp_path), "--out", str(out)])

    all_ids = []
    pilot_ids = set()
    for fn in ("pares_piloto.jsonl", "nombres_piloto.jsonl"):
        with (out / fn).open() as f:
            for l in f:
                if l.strip():
                    pid = json.loads(l)["item_id"]
                    pilot_ids.add(pid)
                    all_ids.append(pid)

    ref_ids = set()
    for prefix in ("pares", "nombres"):
        for d in ("entrenamiento", "calibracion", "test"):
            with (out / f"{prefix}_{d}.jsonl").open() as f:
                for l in f:
                    if l.strip():
                        rid = json.loads(l)["item_id"]
                        ref_ids.add(rid)
                        all_ids.append(rid)

    assert len(all_ids) == len(set(all_ids))
    assert not (pilot_ids & ref_ids)

def test_rep_of_points_to_renamed_original(tmp_path):
    rows = []
    for i in range(50):
        rows.append({
            "retailer": "plazavea",
            "sku_id": f"p_{i}",
            "raw_name": f"Producto {i} 100g",
            "brand": f"Marca_{i // 5}",
            "departamento": "Abarrotes",
            "gtin": f"77500000{i:05d}",
            "gtin_interno": False,
        })
        rows.append({
            "retailer": "metro",
            "sku_id": f"m_{i}",
            "raw_name": f"Producto {i} 100g",
            "brand": f"Marca_{i // 5}",
            "departamento": "Abarrotes",
            "gtin": f"77500000{i:05d}",
            "gtin_interno": False,
        })
    write_day(tmp_path, date(2026, 11, 15), rows)
    out = tmp_path / "matching"
    main(["--dt", "2026-11-15", "--repo", str(tmp_path), "--out", str(out)])

    for prefix in ("pares", "nombres"):
        items = []
        for d in ("entrenamiento", "calibracion", "test"):
            with (out / f"{prefix}_{d}.jsonl").open() as f:
                for l in f:
                    if l.strip():
                        items.append(json.loads(l))
        by_id = {it["item_id"]: it for it in items}
        reps = [it for it in items if it.get("rep_of")]
        assert len(reps) > 0
        for r in reps:
            assert r["rep_of"] in by_id
            orig = by_id[r["rep_of"]]
            if prefix == "pares":
                assert {r["a"]["sku_id"], r["b"]["sku_id"]} == {orig["a"]["sku_id"], orig["b"]["sku_id"]}
            else:
                assert r["producto"]["sku_id"] == orig["producto"]["sku_id"]

def test_repeats_total_exact(tmp_path):
    # 60 pares y 20 nombres repetidos en la referencia
    rows = []
    # Generar suficientes datos para poblar todas las zonas y tiendas
    stores = ["tottus", "plazavea", "metro", "wong"]
    for i in range(200):
        s1 = stores[i % len(stores)]
        s2 = stores[(i + 1) % len(stores)]
        rows.append({
            "retailer": s1,
            "sku_id": f"s1_{i}",
            "raw_name": f"Producto {i} 100g",
            "brand": f"Marca_{i // 5}",
            "departamento": "Abarrotes",
            "gtin": f"77500000{i:05d}",
            "gtin_interno": False,
        })
        rows.append({
            "retailer": s2,
            "sku_id": f"s2_{i}",
            "raw_name": f"Producto {i} 100g",
            "brand": f"Marca_{i // 5}",
            "departamento": "Abarrotes",
            "gtin": f"77500000{i:05d}",
            "gtin_interno": False,
        })
    write_day(tmp_path, date(2026, 11, 15), rows)
    out = tmp_path / "matching"
    main(["--dt", "2026-11-15", "--repo", str(tmp_path), "--out", str(out)])

    ref_pairs = []
    for d in ("entrenamiento", "calibracion", "test"):
        with (out / f"pares_{d}.jsonl").open() as f:
            for l in f:
                if l.strip():
                    ref_pairs.append(json.loads(l))
    rep_p = [p for p in ref_pairs if p.get("rep_of")]
    assert len(rep_p) == 60

    ref_names = []
    for d in ("entrenamiento", "calibracion", "test"):
        with (out / f"nombres_{d}.jsonl").open() as f:
            for l in f:
                if l.strip():
                    ref_names.append(json.loads(l))
    rep_n = [n for n in ref_names if n.get("rep_of")]
    assert len(rep_n) == 20
