import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching.revisar import apply_human_decision, render_review_card, run_review_session


def test_render_review_card_shows_guards_and_links():
    item = {
        "queue_id": 42,
        "retailer": "tottus",
        "sku_id": "t1",
        "candidate_trade_item_id": "11111111-1111-1111-1111-111111111111",
        "reason": "abstencion_n3",
        "priority": 0.91,
        "cand_description": "Leche Gloria Lata 390g",
        "cand_brand": "gloria",
        "cand_pack_units": 1,
        "cand_contenido_total": 390.0,
        "cand_contenido_unit": "g",
        "cand_envase": "lata",
        "cand_estado": "confirmado",
        "cand_rep_retailer": "metro",
        "cand_rep_sku_id": "m1",
        "evidence": {
            "fs_score": 7.5,
            "guards": {"g_marca": "e", "g_contenido": "e", "g_residuo": "u"},
            "solo_a": ["evaporada"],
            "solo_b": [],
        },
    }
    sku_info = {"raw_name": "Leche Evaporada Gloria 390g", "brand": "GLORIA", "gtin": None, "category_path": "/Lacteos", "product_url": "https://tottus.example/1"}
    cand_info = {"raw_name": "Leche Gloria Lata 390g", "brand": "Gloria", "gtin": "07750000000011", "category_path": "/Lacteos", "product_url": "https://metro.example/1"}

    card_no_links = render_review_card(item, sku_info, cand_info, 1, 10, show_links=False)
    assert "https://tottus.example/1" not in card_no_links
    assert "g_marca=e" in card_no_links
    assert "FS=7.50" in card_no_links

    card_links = render_review_card(item, sku_info, cand_info, 1, 10, show_links=True)
    assert "https://tottus.example/1" in card_links
    assert "https://metro.example/1" in card_links


def test_apply_human_decision_match_builds_atomic_scd2_payload(monkeypatch):
    captured = {}

    def fake_exec(sql, payloads, *, database=None, env=None):
        captured["sql"] = sql
        captured["payloads"] = payloads
        return ""

    monkeypatch.setattr("scripts.matching.revisar.execute_transaction_with_csv", fake_exec)

    item = {
        "queue_id": 7,
        "retailer": "tottus",
        "sku_id": "t1",
        "candidate_trade_item_id": "11111111-1111-1111-1111-111111111111",
        "own_bridge_id": 99,
        "own_trade_item_id": "22222222-2222-2222-2222-222222222222",
        "own_fingerprint": "abc123",
        "reason": "abstencion_n3",
        "evidence": {"model_version": "fs-v1.0.0+test"},
    }
    did = apply_human_decision(
        item,
        "MATCH",
        sku_info={"raw_name": "Leche 390g", "brand": "Gloria", "gtin": None},
        cand_info={"raw_name": "Leche Gloria 390g", "brand": "Gloria"},
        note="mismo producto",
        rule_version="v1.0.0+test",
    )
    assert did
    assert len(captured["payloads"]["close_sku"]) == 1
    assert captured["payloads"]["close_sku"][0][:2] == ["tottus", "t1"]
    assert len(captured["payloads"]["new_b"]) == 1
    assert captured["payloads"]["new_b"][0][4] == "H"  # match_method = 'H'
    assert captured["payloads"]["queue_upd"][0][1] == "resolved"
    assert len(captured["payloads"]["dismiss_sib"]) == 1
    dec_ev = json.loads(captured["payloads"]["decision"][0][8])
    assert dec_ev["critical_sig"]
    assert dec_ev["sku_fingerprint"] == "abc123"


def test_apply_human_decision_cambio_sku_humano_match_and_detach(monkeypatch):
    captured = {}

    def fake_exec(sql, payloads, *, database=None, env=None):
        captured["sql"] = sql
        captured["payloads"] = payloads
        return ""

    monkeypatch.setattr("scripts.matching.revisar.execute_transaction_with_csv", fake_exec)

    item = {
        "queue_id": 11,
        "retailer": "tottus",
        "sku_id": "t1",
        "candidate_trade_item_id": "11111111-1111-1111-1111-111111111111",
        "own_bridge_id": 99,
        "own_trade_item_id": "11111111-1111-1111-1111-111111111111",
        "own_fingerprint": "old_fp",
        "reason": "cambio_sku_humano",
        "evidence": {"sku_fingerprint": "new_fp_999", "critical_sig": "crit_sig_999"},
    }
    # Caso MATCH: debe escribir la huella NUEVA (no old_fp) para evitar bucle diario
    apply_human_decision(
        item,
        "MATCH",
        sku_info={"raw_name": "Leche Gloria 390g", "brand": "Gloria", "gtin": None},
        cand_info={"raw_name": "Leche Gloria 390g", "brand": "Gloria"},
        rule_version="v1.0.0+test",
    )
    assert captured["payloads"]["new_b"][0][12] == "new_fp_999"
    assert json.loads(captured["payloads"]["decision"][0][8])["critical_sig"] == "crit_sig_999"

    # Caso NON_MATCH: el SKU reciclado debe desligarse del Trade Item previo hacia un provisional propio
    apply_human_decision(
        item,
        "NON_MATCH",
        sku_info={"raw_name": "Otro Producto 500g", "brand": "Otra", "gtin": None},
        cand_info={"raw_name": "Leche Gloria 390g", "brand": "Gloria"},
        rule_version="v1.0.0+test",
    )
    assert len(captured["payloads"]["close_sku"]) == 1
    assert len(captured["payloads"]["new_ti"]) == 1
    assert captured["payloads"]["new_b"][0][4] == "PROVISIONAL"
    assert captured["payloads"]["new_b"][0][3] != "11111111-1111-1111-1111-111111111111"
    assert captured["payloads"]["new_b"][0][12] == "new_fp_999"


def test_run_review_session_quit_without_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "scripts.matching.revisar.fetch_pending_queue",
        lambda **k: [{
            "queue_id": 1, "retailer": "tottus", "sku_id": "t1",
            "candidate_trade_item_id": "11111111-1111-1111-1111-111111111111",
            "cand_rep_retailer": "metro", "cand_rep_sku_id": "m1",
            "reason": "abstencion_n3", "priority": 0.9, "evidence": {"fs_score": 5.0},
        }],
    )
    called = []
    monkeypatch.setattr("scripts.matching.revisar.apply_human_decision", lambda *a, **k: called.append(a))

    counts = run_review_session(tmp_path, input_fn=lambda _: "q")
    assert counts["reviewed"] == 0
    assert called == []
