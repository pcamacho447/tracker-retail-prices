from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.ml.export_human_labels import export_human_labels
from scripts.ml.features import FORBIDDEN_FEATURES, assert_no_entity_leakage, build_entity_groups


def test_forbidden_features_blocks_prices_ids_hashes_and_scores() -> None:
    for col in ("selling_price", "list_price", "sku_id", "trade_item_id", "sku_fingerprint", "ml_score", "fs_score", "queue_id"):
        assert col in FORBIDDEN_FEATURES


def test_entity_and_cluster_leakage_detected_across_sku_gtin_and_trade_item() -> None:
    splits_ok = {
        "train": [{"a": {"retailer": "metro", "sku_id": "m1", "gtin": "111"}, "b": {"retailer": "wong", "sku_id": "w1"}}],
        "test": [{"a": {"retailer": "tottus", "sku_id": "t1", "gtin": "222"}, "b": {"retailer": "plazavea", "sku_id": "p1"}}],
    }
    assert_no_entity_leakage(splits_ok)

    splits_bad_sku = {
        "train": [{"a": {"retailer": "metro", "sku_id": "m1"}, "b": {"retailer": "wong", "sku_id": "w1"}}],
        "test": [{"a": {"retailer": "metro", "sku_id": "m1"}, "b": {"retailer": "tottus", "sku_id": "t2"}}],
    }
    with pytest.raises(ValueError, match="Entity leakage"):
        assert_no_entity_leakage(splits_bad_sku)

    groups = build_entity_groups([
        {"a": {"retailer": "metro", "sku_id": "m1"}, "b": {"retailer": "wong", "sku_id": "w1"}},
        {"a": {"retailer": "wong", "sku_id": "w1"}, "b": {"retailer": "tottus", "sku_id": "t1"}},
        {"a": {"retailer": "plazavea", "sku_id": "p9"}, "b": {"retailer": "tottus", "sku_id": "t9"}},
    ])
    assert groups[0] == groups[1]
    assert groups[0] != groups[2]


def test_export_human_labels_filters_dedupes_and_blocks_test_leakage(tmp_path: Path, monkeypatch) -> None:
    fix_dir = tmp_path / "fixtures"
    fix_dir.mkdir()
    (fix_dir / "pares_test.jsonl").write_text(
        json.dumps({"item_id": "T1", "a": {"retailer": "metro", "sku_id": "m_test"}, "b": {"retailer": "wong", "sku_id": "w_test"}}) + "\n",
        encoding="utf-8",
    )

    fake_rows = [
        # Duplicado más reciente (debe ganar MATCH)
        {
            "review_id": 10,
            "cand_a_json": json.dumps({"retailer": "tottus", "sku_id": "t1", "raw_name": "Arroz 1kg", "brand": "Costeño"}),
            "cand_b_json": json.dumps({"retailer": "metro", "sku_id": "m1", "trade_item_id": "ti1", "raw_name": "Arroz 1kg"}),
            "suggested_match": "abstencion_n3",
            "final_decision": "MATCH",
            "model_version": "catboost-v2.0.0",
            "reviewed_at": "2026-12-03T12:00:00-05:00",
            "queue_id": "100",
            "queue_ev_json": json.dumps({"ml_score": 0.88, "sampling_stratum": "b2_70_85", "sampling_prob": 0.25}),
        },
        # Duplicado antiguo del mismo par (debe descartarse)
        {
            "review_id": 9,
            "cand_a_json": json.dumps({"retailer": "tottus", "sku_id": "t1", "raw_name": "Arroz 1kg", "brand": "Costeño"}),
            "cand_b_json": json.dumps({"retailer": "metro", "sku_id": "m1", "trade_item_id": "ti1", "raw_name": "Arroz 1kg"}),
            "suggested_match": "abstencion_n3",
            "final_decision": "NON_MATCH",
            "model_version": "catboost-v2.0.0",
            "reviewed_at": "2026-12-02T12:00:00-05:00",
            "queue_id": "99",
            "queue_ev_json": "{}",
        },
        # UNCERTAIN (excluido)
        {
            "review_id": 11,
            "cand_a_json": json.dumps({"retailer": "tottus", "sku_id": "t2"}),
            "cand_b_json": json.dumps({"retailer": "metro", "sku_id": "m2", "trade_item_id": "ti2"}),
            "suggested_match": "abstencion_n3",
            "final_decision": "UNCERTAIN",
            "model_version": "catboost-v2.0.0",
            "reviewed_at": "2026-12-03T12:05:00-05:00",
            "queue_id": "101",
            "queue_ev_json": "{}",
        },
        # Leakage contra test (debe bloquearse)
        {
            "review_id": 12,
            "cand_a_json": json.dumps({"retailer": "metro", "sku_id": "m_test"}),
            "cand_b_json": json.dumps({"retailer": "tottus", "sku_id": "t3", "trade_item_id": "ti3"}),
            "suggested_match": "abstencion_n3",
            "final_decision": "MATCH",
            "model_version": "catboost-v2.0.0",
            "reviewed_at": "2026-12-03T12:10:00-05:00",
            "queue_id": "102",
            "queue_ev_json": "{}",
        },
    ]
    monkeypatch.setattr("scripts.ml.export_human_labels.query_csv", lambda *a, **k: fake_rows)
    out_fp = tmp_path / "human.jsonl"
    manifest = export_human_labels(tmp_path, out_fp, fixtures_dir=fix_dir)
    assert manifest["n_exported"] == 1
    assert manifest["n_uncertain_excluded"] == 1
    assert manifest["n_leakage_blocked"] == 1
    assert manifest["by_class"] == {"MATCH": 1}


def test_recalibration_gates_fail_closed() -> None:
    from scripts.ml.recalibrate_matcher import check_recalibration_gates
    ok, fails = check_recalibration_gates(
        {"pr_auc": 0.985, "ece": 0.030},
        {"logloss": 0.250},
    )
    assert ok is True and fails == []

    bad, fails_bad = check_recalibration_gates(
        {"pr_auc": 0.970, "ece": 0.060},
        {"logloss": 0.400},
    )
    assert bad is False
    assert len(fails_bad) == 3


def test_featurize_human_rows_computes_real_features(tmp_path: Path) -> None:
    from scripts.ml.recalibrate_matcher import _featurize_human_rows

    h_path = tmp_path / "human.jsonl"
    row = {
        "item_id": "H_1",
        "etiqueta": "MATCH",
        "departamento": "Abarrotes",
        "other_retailers": ["metro", "wong"],
        "sampling_prob": 0.5,
        "a": {"retailer": "tottus", "sku_id": "t1", "raw_name": "Arroz Extra Costeño 1kg", "brand": "Costeño"},
        "b": {"retailer": "metro", "sku_id": "m1", "raw_name": "Arroz Costeño Extra 1 kg", "brand": "Costeño"},
    }
    h_path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    idf = {"arroz": 1.5, "costeno": 2.0, "extra": 1.2, "1kg": 1.0}
    feats = _featurize_human_rows(h_path, idf_map=idf)
    assert len(feats) == 1
    f = feats[0]
    assert f["y"] == 1
    assert f["sample_weight_ipw"] == 2.0
    assert f["categoria"] == "alimentos"
    assert f["pareja_tiendas"] != "otras"
    assert "text_a" in f and "text_b" in f
    assert "g_combo" in f and "g_al_peso" in f and "has_a3_conflict" in f
    assert f["tfidf"] > 0.0


def test_verify_sello_integrity_fail_closed(tmp_path: Path) -> None:
    import hashlib
    from scripts.ml.recalibrate_matcher import verify_sello_integrity

    fdir = tmp_path / "fixtures"
    fdir.mkdir()
    sample = fdir / "pares_test.jsonl"
    sample.write_text('{"id": 1}\n', encoding="utf-8")
    sha = hashlib.sha256(sample.read_bytes()).hexdigest()
    (fdir / "sello.json").write_text(json.dumps({"archivos": {"pares_test.jsonl": sha}}), encoding="utf-8")

    verify_sello_integrity(fdir)

    # Tamper file -> must fail closed
    sample.write_text('{"id": 2}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        verify_sello_integrity(fdir)


def test_export_human_labels_enriches_metadata(tmp_path: Path, monkeypatch) -> None:
    fix_dir = tmp_path / "fixtures"
    fix_dir.mkdir()
    (fix_dir / "pares_test.jsonl").write_text("", encoding="utf-8")

    monkeypatch.setattr(
        "scripts.ml.export_human_labels._load_sku_metadata_map",
        lambda _repo: {("tottus", "t1"): {"departamento": "Lácteos", "retailers": ["tottus"]}, ("metro", "m1"): {"departamento": "Lácteos", "retailers": ["metro", "wong"]}},
    )
    fake_rows = [
        {
            "review_id": 20,
            "cand_a_json": json.dumps({"retailer": "tottus", "sku_id": "t1", "raw_name": "Leche 1L"}),
            "cand_b_json": json.dumps({"retailer": "metro", "sku_id": "m1", "trade_item_id": "ti1", "raw_name": "Leche 1L"}),
            "suggested_match": "abstencion_n3",
            "final_decision": "MATCH",
            "model_version": "catboost-v2.0.0",
            "reviewed_at": "2026-12-03T12:00:00-05:00",
            "queue_id": "200",
            "queue_ev_json": json.dumps({"ml_score": 0.9}),
        }
    ]
    monkeypatch.setattr("scripts.ml.export_human_labels.query_csv", lambda *a, **k: fake_rows)
    out_fp = tmp_path / "human.jsonl"
    export_human_labels(tmp_path, out_fp, fixtures_dir=fix_dir)
    exported = json.loads(out_fp.read_text(encoding="utf-8").splitlines()[0])
    assert exported["departamento"] == "Lácteos"
    assert exported["categoria"] == "alimentos"
    assert exported["other_retailers"] == ["metro", "wong"]


@pytest.mark.ml
def test_recalibrate_and_retrain_modes_ml(tmp_path: Path) -> None:
    from scripts.ml.recalibrate_matcher import run_recalibration

    # Retrain must fail closed when human labels < min_human_retrain
    h_path = tmp_path / "small_human.jsonl"
    h_path.write_text("", encoding="utf-8")
    res = run_recalibration(
        base_model_dir=Path("models/catboost_v2"),
        fixtures_dir=Path("tests/fixtures/matching"),
        human_labels_path=h_path,
        out_dir=tmp_path / "out_retrain",
        mode="retrain",
        min_human_retrain=200,
        min_class_retrain=25,
    )
    assert res["promoted"] is False
    assert res["mode"] == "retrain"
    assert res["gates_passed"] is False
