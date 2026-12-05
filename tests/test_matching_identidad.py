import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching import load_rules
from scripts.matching.identidad import plan_identity_updates


def _sku(
    retailer: str,
    sku_id: str,
    raw_name: str,
    brand: str,
    gtin: str | None = None,
    gtin_interno: bool = False,
    mkt: bool = False,
):
    return {
        "retailer": retailer,
        "sku_id": sku_id,
        "raw_name": raw_name,
        "brand": brand,
        "category_path": "/Abarrotes",
        "gtin": gtin,
        "gtin_interno": gtin_interno,
        "measurement_unit": "un",
        "mkt": mkt,
    }


def _apply_plan_in_memory(plan, active_bridges, tis, gtins):
    """Simula la aplicación del plan en memoria para probar incrementalidad, SCD2 y A5 sin Postgres."""
    next_bid = max((int(b["bridge_id"]) for b in active_bridges.values()), default=0) + 1
    for ti in plan.new_trade_items:
        tis[ti["trade_item_id"]] = dict(ti)
    for upd in plan.updated_trade_items:
        tis[upd["trade_item_id"]]["estado"] = upd["estado"]
    for g in plan.new_gtins:
        gtins[(g["gtin"], g["gtin_interno"], g["retailer_scope"])] = g["trade_item_id"]
    dec_by_id = {d["decision_id"]: d for d in plan.new_decisions}
    for bid in plan.close_bridge_ids:
        for k in list(active_bridges.keys()):
            if int(active_bridges[k]["bridge_id"]) == bid:
                del active_bridges[k]
    for rb in plan.refresh_bridges:
        for b in active_bridges.values():
            if int(b["bridge_id"]) == rb["bridge_id"]:
                b["sku_fingerprint"] = rb["sku_fingerprint"]
                b["rule_version"] = rb["rule_version"]
                b["decision_id"] = rb["decision_id"]
    for nb in plan.new_bridges:
        ev = dec_by_id[nb["decision_id"]]["evidence"]
        active_bridges[(nb["retailer"], nb["sku_id"])] = {
            **nb,
            "bridge_id": next_bid,
            "critical_sig": ev.get("critical_sig"),
        }
        next_bid += 1


def test_n1_n1b_n2_y_duplicado_en_tienda():
    rules = load_rules()
    skus = [
        # N1 global: Metro + Plaza Vea + duplicado en Metro
        _sku("metro", "m1", "Leche Gloria Lata 390g", "GLORIA", gtin="07750000000011"),
        _sku("plazavea", "p1", "Leche Evaporada Gloria Lata 390g", "Gloria", gtin="07750000000011"),
        _sku("metro", "m1_dup", "Leche Gloria Lata 390g", "GLORIA", gtin="07750000000011"),
        # N1b interno: solo entre Metro y Wong (Plaza Vea no debe unirse por código interno)
        _sku("metro", "m_int", "Pan Integral Artesanal Bolsa 500g", "Metro", gtin="02000000000015", gtin_interno=True),
        _sku("wong", "w_int", "Pan Integral Artesanal Bolsa 500g", "Metro", gtin="02000000000015", gtin_interno=True),
        _sku("plazavea", "p_int", "Pan Integral Artesanal Bolsa 500g", "Metro", gtin="02000000000015", gtin_interno=True),
        # N2 llave exacta: Tottus (sin GTIN) se une al Trade Item creado por Metro (con GTIN)
        _sku("tottus", "t1", "Leche Gloria Lata 390g", "GLORIA", gtin=None),
    ]
    plan = plan_identity_updates(
        skus,
        active_bridges={},
        existing_trade_items={},
        existing_gtins={},
        rules=rules,
        now_iso="2026-11-25T19:00:00-05:00",
    )
    br_by_sku = {(b["retailer"], b["sku_id"]): b for b in plan.new_bridges}

    # N1 une m1, p1 y m1_dup (m1_dup marcado como duplicado en tienda)
    assert br_by_sku[("metro", "m1")]["match_method"] == "N1"
    assert br_by_sku[("plazavea", "p1")]["match_method"] == "N1"
    assert br_by_sku[("metro", "m1")]["trade_item_id"] == br_by_sku[("plazavea", "p1")]["trade_item_id"]
    assert br_by_sku[("metro", "m1_dup")]["is_store_duplicate"] is True

    # N1b une metro y wong; plazavea entra por N2 (misma exact_key sin GTIN global) y NO por N1b
    assert br_by_sku[("metro", "m_int")]["match_method"] == "N1b"
    assert br_by_sku[("wong", "w_int")]["match_method"] == "N1b"
    assert br_by_sku[("metro", "m_int")]["trade_item_id"] == br_by_sku[("wong", "w_int")]["trade_item_id"]
    assert br_by_sku[("plazavea", "p_int")]["match_method"] != "N1b"

    # N2 une Tottus sin GTIN al mismo Trade Item de Leche Gloria 390g
    assert br_by_sku[("tottus", "t1")]["match_method"] == "N2"
    assert br_by_sku[("tottus", "t1")]["trade_item_id"] == br_by_sku[("metro", "m1")]["trade_item_id"]


def test_a3_codigo_con_conflicto_va_a_cola_y_no_une():
    rules = load_rules()
    skus = [
        _sku("plazavea", "p1", "Shampoo Fructis Crece Fuerte Dry Frasco 350ml", "FRUCTIS", gtin="07509552800014"),
        _sku("metro", "m1", "Shampoo Fructis Stop Caída 350ml", "Fructis", gtin="07509552800014"),
    ]
    plan = plan_identity_updates(skus, active_bridges={}, existing_trade_items={}, existing_gtins={}, rules=rules)
    br = {(b["retailer"], b["sku_id"]): b for b in plan.new_bridges}
    assert br[("metro", "m1")]["trade_item_id"] != br[("plazavea", "p1")]["trade_item_id"]
    assert plan.queued_review == 1
    assert plan.new_review_items[0]["reason"] == "codigo_con_conflicto"


def test_colision_gtin_distinto_nunca_une_automaticamente():
    rules = load_rules()
    skus = [
        _sku("metro", "m1", "Arroz Costeño Extra Bolsa 1kg", "COSTEÑO", gtin="07750000000110"),
        _sku("wong", "w1", "Arroz Costeño Extra Bolsa 1kg", "COSTEÑO", gtin="07750000000226"),
    ]
    plan = plan_identity_updates(skus, active_bridges={}, existing_trade_items={}, existing_gtins={}, rules=rules)
    br = {(b["retailer"], b["sku_id"]): b for b in plan.new_bridges}
    assert br[("metro", "m1")]["trade_item_id"] != br[("wong", "w1")]["trade_item_id"]


def test_scd2_idempotencia_d3_d4_y_inviolabilidad_humana_a5():
    rules = load_rules()
    active_bridges, tis, gtins = {}, {}, {}

    # Corrida 1: arranque en frío
    skus1 = [
        _sku("metro", "m1", "Arroz Extra Costeño Bolsa 1kg", "COSTEÑO", gtin="07750000000110"),
        _sku("wong", "w1", "Aceite Primor Botella 1L", "PRIMOR", gtin="07750000000226"),
    ]
    p1 = plan_identity_updates(skus1, active_bridges=active_bridges, existing_trade_items=tis, existing_gtins=gtins, rules=rules, now_iso="2026-11-25T10:00:00-05:00")
    assert p1.skus_processed == 2
    _apply_plan_in_memory(p1, active_bridges, tis, gtins)

    # Corrida 2 (D3 / C2): exactamente igual -> 0 procesados, 0 escrituras
    p2 = plan_identity_updates(skus1, active_bridges=active_bridges, existing_trade_items=tis, existing_gtins=gtins, rules=rules, now_iso="2026-11-25T11:00:00-05:00")
    assert p2.skus_processed == 0
    assert p2.skus_skipped == 2
    assert len(p2.new_bridges) == 0

    # Corrida 3: solo espacios extra -> misma huella -> 0 procesados (§ 7.5)
    skus3 = [
        _sku("metro", "m1", "Arroz  Extra   Costeño Bolsa 1kg ", " COSTEÑO ", gtin="07750000000110"),
        _sku("wong", "w1", "Aceite Primor Botella 1L", "PRIMOR", gtin="07750000000226"),
    ]
    p3 = plan_identity_updates(skus3, active_bridges=active_bridges, existing_trade_items=tis, existing_gtins=gtins, rules=rules, now_iso="2026-11-25T12:00:00-05:00")
    assert p3.skus_processed == 0

    # Corrida 4 (D4): cambia atributo crítico de m1 (1kg -> 5kg) -> solo reprocesa m1 y cierra su SCD2
    skus4 = [
        _sku("metro", "m1", "Arroz Extra Costeño Bolsa 5kg", "COSTEÑO", gtin="07750000000110"),
        _sku("wong", "w1", "Aceite Primor Botella 1L", "PRIMOR", gtin="07750000000226"),
    ]
    p4 = plan_identity_updates(skus4, active_bridges=active_bridges, existing_trade_items=tis, existing_gtins=gtins, rules=rules, now_iso="2026-11-25T13:00:00-05:00")
    assert p4.skus_processed == 1
    assert p4.skus_skipped == 1
    assert len(p4.close_bridge_ids) == 1
    _apply_plan_in_memory(p4, active_bridges, tis, gtins)

    # Corrida 5 (A5): marcar vínculo de w1 como humano ('H') y cambiar su contenido -> NO se toca el vínculo y entra a cola
    active_bridges[("wong", "w1")]["match_method"] = "H"
    orig_w1_ti = active_bridges[("wong", "w1")]["trade_item_id"]
    skus5 = [
        _sku("metro", "m1", "Arroz Extra Costeño Bolsa 5kg", "COSTEÑO", gtin="07750000000110"),
        _sku("wong", "w1", "Aceite Primor Botella 900ml", "PRIMOR", gtin="07750000000226"),
    ]
    p5 = plan_identity_updates(skus5, active_bridges=active_bridges, existing_trade_items=tis, existing_gtins=gtins, rules=rules, now_iso="2026-11-25T14:00:00-05:00")
    assert p5.decisions_keep_human == 1
    assert len(p5.close_bridge_ids) == 0
    assert len(p5.new_bridges) == 0
    assert p5.queued_review == 1
    assert p5.new_review_items[0]["reason"] == "cambio_sku_humano"
    assert active_bridges[("wong", "w1")]["trade_item_id"] == orig_w1_ti


def test_d2_determinismo_exacto():
    rules = load_rules()
    skus = [
        _sku("tottus", "t1", "Leche Gloria Lata 390g", "GLORIA", gtin=None),
        _sku("metro", "m1", "Leche Gloria Lata 390g", "GLORIA", gtin="07750000000011"),
    ]
    p_a = plan_identity_updates(skus, active_bridges={}, existing_trade_items={}, existing_gtins={}, rules=rules, now_iso="2026-11-25T10:00:00-05:00")
    p_b = plan_identity_updates(list(reversed(skus)), active_bridges={}, existing_trade_items={}, existing_gtins={}, rules=rules, now_iso="2026-11-25T10:00:00-05:00")
    assert [(b["retailer"], b["sku_id"], b["trade_item_id"], b["match_method"]) for b in p_a.new_bridges] == [
        (b["retailer"], b["sku_id"], b["trade_item_id"], b["match_method"]) for b in p_b.new_bridges
    ]


def test_human_match_unchanged_fingerprint_survives_rule_version_bump():
    rules = load_rules()
    sku = _sku("tottus", "t_h1", "Leche Gloria Lata 390g", "GLORIA", gtin=None)
    p1 = plan_identity_updates([sku], active_bridges={}, existing_trade_items={}, existing_gtins={}, rules=rules, now_iso="2026-11-25T10:00:00-05:00")
    active_bridges, tis, gtins = {}, {}, {}
    _apply_plan_in_memory(p1, active_bridges, tis, gtins)

    # Simular vínculo humano H creado con una versión de reglas anterior
    active_bridges[("tottus", "t_h1")]["match_method"] = "H"
    active_bridges[("tottus", "t_h1")]["rule_version"] = "v1.0.0+oldhash00000"

    p2 = plan_identity_updates([sku], active_bridges=active_bridges, existing_trade_items=tis, existing_gtins=gtins, rules=rules, now_iso="2026-12-03T10:00:00-05:00")
    assert p2.skus_skipped == 1
    assert p2.skus_processed == 0
    assert p2.decisions_keep_human == 0
    assert p2.queued_review == 0


def test_human_match_non_critical_change_refreshes_without_queue():
    rules = load_rules()
    sku1 = _sku("tottus", "t_h2", "Leche Gloria Lata 390g", "GLORIA", gtin=None)
    p1 = plan_identity_updates([sku1], active_bridges={}, existing_trade_items={}, existing_gtins={}, rules=rules, now_iso="2026-11-25T10:00:00-05:00")
    active_bridges, tis, gtins = {}, {}, {}
    _apply_plan_in_memory(p1, active_bridges, tis, gtins)

    # Guardar critical_sig vigente en el bridge pero con rule_version vieja y match_method='H'
    active_bridges[("tottus", "t_h2")]["match_method"] = "H"
    active_bridges[("tottus", "t_h2")]["rule_version"] = "v1.0.0+oldhash00000"
    active_bridges[("tottus", "t_h2")]["critical_sig"] = p1.new_decisions[0]["evidence"]["critical_sig"]

    # Cambio no crítico (solo category_path cambia la huella, critical_sig queda igual)
    sku2 = dict(sku1, category_path="/Abarrotes/Lacteos")
    p2 = plan_identity_updates([sku2], active_bridges=active_bridges, existing_trade_items=tis, existing_gtins=gtins, rules=rules, now_iso="2026-12-03T10:00:00-05:00")
    assert p2.decisions_fingerprint_refresh == 1
    assert p2.decisions_keep_human == 0
    assert p2.queued_review == 0


def test_dismiss_marketplace_queue_fails_fast_without_004(monkeypatch):
    import pytest
    from scripts.matching.db import PostgresError
    from scripts.matching.identidad import dismiss_marketplace_queue

    monkeypatch.setattr("scripts.matching.identidad.has_columns", lambda *a, **k: False)
    with pytest.raises(PostgresError, match="make identidad-migrate"):
        dismiss_marketplace_queue()


def test_plan_identity_updates_channel_flip_provisional_backfill_and_no_mutation():
    from scripts.matching.fichas import compute_fingerprint
    from scripts.matching.identidad import plan_identity_updates

    rules = load_rules()
    raw_name = "Leche Gloria Entera 400g"
    huella = compute_fingerprint(raw_name, "Gloria", "lacteos", None, False, None, None, None, None)

    active_bridges = {
        ("falabella", "f1"): {
            "bridge_id": 10,
            "retailer": "falabella",
            "sku_id": "f1",
            "trade_item_id": "ti-1",
            "match_method": "PROVISIONAL",
            "confidence_score": 0.5,
            "match_status": "provisional",
            "rule_version": rules.version,
            "sku_fingerprint": huella,
            "is_store_duplicate": False,
            "channel": "own",
            "provisional_reason": "sin_gtin",
            "critical_sig": "sig-1",
        },
        ("plazavea", "p1"): {
            "bridge_id": 11,
            "retailer": "plazavea",
            "sku_id": "p1",
            "trade_item_id": "ti-2",
            "match_method": "PROVISIONAL",
            "confidence_score": 0.5,
            "match_status": "provisional",
            "rule_version": rules.version,
            "sku_fingerprint": huella,
            "is_store_duplicate": False,
            "channel": "own",
            "provisional_reason": None,
            "critical_sig": "sig-2",
        },
    }
    snapshot = {k: dict(v) for k, v in active_bridges.items()}
    existing_tis = {
        "ti-1": {
            "trade_item_id": "ti-1", "gtin": None, "brand": "GLORIA", "marca_madre": "GLORIA",
            "commercial_description": raw_name, "net_quantity": "400", "net_quantity_unit": "g",
            "pack_units": 1, "presentation": "lata", "product_type": "leche", "variant": "entera",
            "estado": "provisional", "rule_version": rules.version, "exact_key": "k1",
            "combo": False, "al_peso": False, "contenido_total": 400.0, "contenido_unidad_base": "g",
            "core_key": "c1", "is_marketplace_only": False, "es_marca_propia": False,
        },
        "ti-2": {
            "trade_item_id": "ti-2", "gtin": None, "brand": "GLORIA", "marca_madre": "GLORIA",
            "commercial_description": raw_name, "net_quantity": "400", "net_quantity_unit": "g",
            "pack_units": 1, "presentation": "lata", "product_type": "leche", "variant": "entera",
            "estado": "provisional", "rule_version": rules.version, "exact_key": "k2",
            "combo": False, "al_peso": False, "contenido_total": 400.0, "contenido_unidad_base": "g",
            "core_key": "c2", "is_marketplace_only": False, "es_marca_propia": False,
        },
    }

    sku_records = [
        {
            "retailer": "falabella", "sku_id": "f1", "raw_name": raw_name,
            "brand": "Gloria", "category_path": "lacteos", "mkt": True, "huella": huella,
        },
        {
            "retailer": "plazavea", "sku_id": "p1", "raw_name": raw_name,
            "brand": "Gloria", "category_path": "lacteos", "mkt": False, "huella": huella,
        },
    ]

    plan = plan_identity_updates(
        sku_records,
        active_bridges=active_bridges,
        existing_trade_items=existing_tis,
        existing_gtins={},
        rules=rules,
    )
    assert active_bridges == snapshot
    assert plan.skus_skipped == 0
    assert 10 in plan.close_bridge_ids


def test_apply_identity_plan_does_not_skip_when_only_promote_bridges(monkeypatch):
    from scripts.matching.identidad import IdentityPlan, apply_identity_plan

    called = {"count": 0}
    monkeypatch.setattr(
        "scripts.matching.identidad.execute_transaction_with_csv",
        lambda *a, **k: called.__setitem__("count", called["count"] + 1) or "OK",
    )

    plan = IdentityPlan(
        run_id="r1",
        rule_version="v1",
        rules_semver="1.0.0",
        rules_hash="abc",
        now_iso="2026-12-05T00:00:00-05:00",
        skus_total=1,
        promote_bridges=[{"bridge_id": 1, "decision_id": "d1"}],
    )
    apply_identity_plan(plan)
    assert called["count"] == 1
