"""Pruebas de regresión para los hallazgos de la revisión independiente de rama E1.8 (#1-#13)."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import duckdb
import polars as pl
import pyarrow as pa
import pyarrow.parquet as pq

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.historial import open_history
from scripts.matching import load_rules
from scripts.matching.equivalentes import classify_trade_item, load_comparison_rules
from scripts.matching.extractor import CompiledRules, extract_record_v1
from scripts.matching.fichas import build_fichas
from scripts.matching.identidad import _trade_item_to_ext, det_uuid, plan_identity_updates
from scripts.matching.probabilistico import generate_probabilistic_candidates
from scripts.tables import PRECIOS_SCHEMA, PRODUCTOS_SCHEMA, precios_path, productos_path


def test_fix1_solo_sku_gtin_title_change_refreshes_ti_without_self_conflict():
    """Hallazgo #1: un SKU único con GTIN que corrige su peso/título refresca su Trade Item sin chocar consigo mismo."""
    rules = load_rules()
    rec_day1 = {
        "retailer": "metro",
        "sku_id": "m1",
        "raw_name": "Leche Evaporada Gloria Lata 390g",
        "brand": "GLORIA",
        "category_path": "Lácteos",
        "gtin": "07750000000123",
        "gtin_interno": False,
        "measurement_unit": "un",
        "mkt": False,
    }
    p1 = plan_identity_updates([rec_day1], active_bridges={}, existing_trade_items={}, existing_gtins={}, rules=rules)
    assert p1.decisions_n1 == 1
    ti_id = p1.new_bridges[0]["trade_item_id"]

    active_bridges = {
        ("metro", "m1"): {
            "bridge_id": 10,
            "retailer": "metro",
            "sku_id": "m1",
            "trade_item_id": ti_id,
            "match_method": "N1",
            "confidence_score": 1.0,
            "match_status": "confirmed",
            "rule_version": rules.version,
            "sku_fingerprint": p1.new_bridges[0]["sku_fingerprint"],
            "critical_sig": p1.new_decisions[0]["evidence"]["critical_sig"],
        }
    }
    existing_tis = {ti_id: dict(p1.new_trade_items[0])}
    existing_gtins = {("07750000000123", False, "global"): ti_id}

    # Día 2: el catálogo corrige 390g -> 400g en el único SKU de ese GTIN
    rec_day2 = dict(rec_day1, raw_name="Leche Evaporada Gloria Lata 400g")
    p2 = plan_identity_updates(
        [rec_day2],
        active_bridges=active_bridges,
        existing_trade_items=existing_tis,
        existing_gtins=existing_gtins,
        rules=rules,
    )
    assert p2.decisions_n1 == 1
    assert p2.queued_review == 0
    assert len(p2.refreshed_trade_items) == 1
    assert p2.refreshed_trade_items[0]["contenido_total"] == 400.0


def test_fix3_toilet_paper_with_meters_classified_and_unit_mismatch_prevented(tmp_path):
    """Hallazgo #3: papel higiénico con metraje ('30m') entra por rollo ('u') y equivalentes no mezcla S/u con S/kg."""
    cg_rules = load_comparison_rules()
    ti_ph = {
        "commercial_description": "Papel Higiénico Suave Doble Hoja 30m Paquete 12un",
        "product_type": "Papel Higiénico",
        "contenido_total": 360.0,
        "contenido_unidad_base": "m",
        "pack_units": 12,
        "combo": False,
        "al_peso": False,
    }
    matched = classify_trade_item(ti_ph, cg_rules)
    assert matched is not None and matched["group_code"] == "papel_higienico:doble_hoja:12_18u"

    # Verificar en DuckDB que un SKU sin gramaje en el nombre (vinculado a un TI de 170g) use 170g y no S/u
    repo = tmp_path
    dt = date(2026, 11, 25)
    p_file = precios_path(repo, dt)
    p_file.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_arrays(
            [
                pa.array([dt, dt], type=pa.date32()),
                pa.array(["metro", "tottus"], type=pa.string()),
                pa.array(["m1", "t1"], type=pa.string()),
                pa.array(["metro", "tottus"], type=pa.string()),
                pa.array(["Abarrotes", "Abarrotes"], type=pa.string()),
                pa.array([6.0, 6.0], type=pa.float64()),
                pa.array([6.0, 6.0], type=pa.float64()),
                pa.array([None, None], type=pa.float64()),
                pa.array([None, None], type=pa.string()),
                pa.array([[], []], type=pa.list_(pa.string())),
                pa.array(["1", "TOTTUS_PERU"], type=pa.string()),
                pa.array([False, False], type=pa.bool_()),
                pa.array(["Abarrotes", "Abarrotes"], type=pa.string()),
            ],
            schema=PRECIOS_SCHEMA,
        ),
        p_file,
    )
    prod_file = productos_path(repo, "2026-11_2026-12")
    prod_file.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_arrays(
            [
                pa.array(["metro", "tottus"], type=pa.string()),
                pa.array(["m1", "t1"], type=pa.string()),
                pa.array(["m1", "t1"], type=pa.string()),
                pa.array([None, None], type=pa.string()),
                pa.array(["Filete de Atún Florida Lata 170g", "Filete de Atún Florida Lata"], type=pa.string()),
                pa.array(["FLORIDA", "FLORIDA"], type=pa.string()),
                pa.array(["Abarrotes", "Abarrotes"], type=pa.string()),
                pa.array(["un", "un"], type=pa.string()),
                pa.array([1.0, 1.0], type=pa.float64()),
                pa.array(["http://a", "http://b"], type=pa.string()),
                pa.array([dt, dt], type=pa.date32()),
                pa.array([dt, dt], type=pa.date32()),
                pa.array([None, None], type=pa.string()),
                pa.array([None, None], type=pa.bool_()),
                pa.array(["1", "TOTTUS_PERU"], type=pa.string()),
                pa.array([False, False], type=pa.bool_()),
                pa.array(["Abarrotes", "Abarrotes"], type=pa.string()),
            ],
            schema=PRODUCTOS_SCHEMA,
        ),
        prod_file,
    )
    build_fichas(repo)

    id_dir = repo / "data" / "tablas" / "identidad"
    id_dir.mkdir(parents=True, exist_ok=True)
    ti_id = det_uuid("atun:test")
    cg_id = det_uuid("cg:atun_conservas:filete:120_190g")
    pl.DataFrame({
        "trade_item_id": [ti_id],
        "brand": ["florida"],
        "marca_madre": ["florida"],
        "commercial_description": ["Filete de Atún Florida Lata 170g"],
        "pack_units": [1],
        "presentation": ["lata"],
        "product_type": ["Atún"],
        "variant": [None],
        "estado": ["confirmado"],
        "rule_version": ["v1"],
        "exact_key": ["k"],
        "combo": [False],
        "al_peso": [False],
        "contenido_total": [170.0],
        "contenido_unidad_base": ["g"],
        "core_key": ["atun filete"],
    }).write_parquet(id_dir / "dim_trade_item.parquet")
    pl.DataFrame({
        "bridge_id": [1, 2],
        "retailer": ["metro", "tottus"],
        "market_id": ["PE-LIM", "PE-LIM"],
        "sku_id": ["m1", "t1"],
        "trade_item_id": [ti_id, ti_id],
        "match_method": ["N1", "H"],
        "confidence_score": [1.0, 1.0],
        "match_status": ["confirmed", "confirmed"],
        "rule_version": ["v1", "v1"],
        "decision_id": ["d1", "d2"],
        "sku_fingerprint": ["h1", "h2"],
        "is_store_duplicate": [False, False],
        "valid_from": ["2026-11-25T10:00:00-05:00"] * 2,
    }).write_parquet(id_dir / "bridge_sku_trade_item_vigente.parquet")
    pl.DataFrame({
        "comparison_group_id": [cg_id],
        "group_code": ["atun_conservas:filete:120_190g"],
        "category_id": ["despensa"],
        "comparison_unit": ["kg"],
        "group_description": ["atun filete 120-190g"],
        "rule_version": ["cg-v1"],
    }).write_parquet(id_dir / "dim_comparison_group.parquet")
    pl.DataFrame({
        "trade_item_id": [ti_id],
        "comparison_group_id": [cg_id],
        "rule_version": ["cg-v1"],
    }).write_parquet(id_dir / "bridge_trade_item_comparison_group.parquet")

    db_path, _ = open_history(repo)
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT retailer, round(precio_por_unidad_base, 2) FROM equivalentes ORDER BY retailer"
        ).fetchall()
        # Ambos deben salir a ~35.29/kg, jamás 6.00 para Tottus
        assert rows == [("metro", 35.29), ("tottus", 35.29)]
    finally:
        con.close()


def test_fix4_colision_gtin_distinto_reachable_in_n1():
    """Hallazgo #4: dos tiendas con GTIN global distinto pero idéntica exact_key encolan colision_gtin_distinto."""
    rules = load_rules()
    rec1 = {
        "retailer": "metro",
        "sku_id": "m1",
        "raw_name": "Arroz Extra Costeño Bolsa 750g",
        "brand": "COSTEÑO",
        "category_path": "Abarrotes",
        "gtin": "07750000000011",
        "gtin_interno": False,
        "measurement_unit": "un",
        "mkt": False,
    }
    rec2 = dict(rec1, retailer="plazavea", sku_id="p1", gtin="07750000000028")
    plan = plan_identity_updates([rec1, rec2], active_bridges={}, existing_trade_items={}, existing_gtins={}, rules=rules)
    reasons = [q["reason"] for q in plan.new_review_items]
    assert "colision_gtin_distinto" in reasons


def test_fix5_numeric_overflow_dates_and_eans_rejected():
    """Hallazgo #5: códigos o fechas antes de talla L/U/G no producen overflow en Postgres NUMERIC/INT4."""
    compiled = CompiledRules(load_rules())
    ext1 = extract_record_v1("Polo Deportivo 20260415 L", "NIKE", "un", compiled)
    assert ext1["contenido_total"] is None
    ext2 = extract_record_v1("Item 7750123456789 U", "GENERICO", "un", compiled)
    assert ext2["unidades"] == 1


def test_fix6_trade_item_to_ext_normalizes_text_spaced_brand_and_head():
    """Hallazgo #6: _trade_item_to_ext normaliza tildes/apóstrofes, recupera marca multipalabra y head del título."""
    ext = _trade_item_to_ext({
        "commercial_description": "Fideo Spaghetti Don Vittorio Bolsa 500g",
        "brand": "donvittorio",
        "marca_madre": "donvittorio",
        "pack_units": 1,
        "contenido_total": 500.0,
        "contenido_unidad_base": "g",
        "presentation": "bolsa",
        "core_key": "fideo spaghetti",
        "combo": False,
        "al_peso": False,
    })
    assert ext["name_norm"] == "fideo spaghetti don vittorio bolsa 500g"
    assert ext["brand_norm"] == "don vittorio"
    assert ext["head"] == "fideo"


def test_fix7_build_fichas_preserves_archived_bimonthly_skus(tmp_path):
    """Hallazgo #7: al archivar/borrar un bimestre anterior, fichas.parquet conserva los SKUs históricos."""
    repo = tmp_path
    dt1 = date(2026, 11, 15)
    dt2 = date(2027, 1, 5)
    p1 = productos_path(repo, "2026-11_2026-12")
    p1.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_arrays(
            [
                pa.array(["metro"], type=pa.string()),
                pa.array(["old_sku"], type=pa.string()),
                pa.array(["old_sku"], type=pa.string()),
                pa.array([None], type=pa.string()),
                pa.array(["Arroz Extra Costeño 750g"], type=pa.string()),
                pa.array(["COSTEÑO"], type=pa.string()),
                pa.array(["Abarrotes"], type=pa.string()),
                pa.array(["un"], type=pa.string()),
                pa.array([1.0], type=pa.float64()),
                pa.array(["http://x"], type=pa.string()),
                pa.array([dt1], type=pa.date32()),
                pa.array([dt1], type=pa.date32()),
                pa.array([None], type=pa.string()),
                pa.array([None], type=pa.bool_()),
                pa.array([None], type=pa.string()),
                pa.array([None], type=pa.bool_()),
                pa.array([None], type=pa.string()),
            ],
            schema=PRODUCTOS_SCHEMA,
        ),
        p1,
    )
    build_fichas(repo)

    # Simular mark_uploaded del primer bimestre y llegada del nuevo bimestre
    p1.unlink()
    p2 = productos_path(repo, "2027-01_2027-02")
    pq.write_table(
        pa.Table.from_arrays(
            [
                pa.array(["metro"], type=pa.string()),
                pa.array(["new_sku"], type=pa.string()),
                pa.array(["new_sku"], type=pa.string()),
                pa.array([None], type=pa.string()),
                pa.array(["Aceite Vegetal Primor 900ml"], type=pa.string()),
                pa.array(["PRIMOR"], type=pa.string()),
                pa.array(["Abarrotes"], type=pa.string()),
                pa.array(["un"], type=pa.string()),
                pa.array([1.0], type=pa.float64()),
                pa.array(["http://y"], type=pa.string()),
                pa.array([dt2], type=pa.date32()),
                pa.array([dt2], type=pa.date32()),
                pa.array([None], type=pa.string()),
                pa.array([None], type=pa.bool_()),
                pa.array([None], type=pa.string()),
                pa.array([None], type=pa.bool_()),
                pa.array([None], type=pa.string()),
            ],
            schema=PRODUCTOS_SCHEMA,
        ),
        p2,
    )
    res = build_fichas(repo)
    assert res["total"] == 2
    df = pl.read_parquet(repo / "data" / "tablas" / "fichas" / "fichas.parquet")
    assert set(df["sku_id"].to_list()) == {"old_sku", "new_sku"}


def test_fix9_probabilistic_all_retailers_breaks_provisional_symmetry():
    """Hallazgo #9: con retailer_filter=None, dos provisionales idénticos generan 1 sola dirección (sin ciclo A<->B)."""
    rules = load_rules()
    ti_a = det_uuid("prov:metro:m1")
    ti_b = det_uuid("prov:tottus:t1")
    recs = [
        {"retailer": "metro", "sku_id": "m1", "raw_name": "Leche Evaporada Gloria Entera Lata 390g", "brand": "GLORIA", "category_path": "Lácteos", "measurement_unit": "un", "mkt": False},
        {"retailer": "tottus", "sku_id": "t1", "raw_name": "Leche Evaporada Gloria Entera Lata 390g", "brand": "GLORIA", "category_path": "Lácteos", "measurement_unit": "un", "mkt": False},
    ]
    bridges = {
        ("metro", "m1"): {"trade_item_id": ti_a, "match_method": "PROVISIONAL", "sku_fingerprint": "h1"},
        ("tottus", "t1"): {"trade_item_id": ti_b, "match_method": "PROVISIONAL", "sku_fingerprint": "h2"},
    }
    tis = {
        ti_a: {"trade_item_id": ti_a, "brand": "gloria", "marca_madre": "gloria", "commercial_description": "Leche Evaporada Gloria Entera Lata 390g", "pack_units": 1, "contenido_total": 390.0, "contenido_unidad_base": "g", "presentation": "lata", "core_key": "entera evaporada leche", "estado": "provisional", "combo": False, "al_peso": False},
        ti_b: {"trade_item_id": ti_b, "brand": "gloria", "marca_madre": "gloria", "commercial_description": "Leche Evaporada Gloria Entera Lata 390g", "pack_units": 1, "contenido_total": 390.0, "contenido_unidad_base": "g", "presentation": "lata", "core_key": "entera evaporada leche", "estado": "provisional", "combo": False, "al_peso": False},
    }
    cands = generate_probabilistic_candidates(
        recs,
        active_bridges=bridges,
        existing_trade_items=tis,
        existing_gtins={},
        rejected_pairs=set(),
        idf={},
        rules=rules,
        retailer_filter=None,
        min_score=0.0,
    )
    assert len(cands) == 1
    assert cands[0]["retailer"] == "tottus" and cands[0]["candidate_trade_item_id"] == ti_a
