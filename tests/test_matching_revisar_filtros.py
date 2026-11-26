from __future__ import annotations

import inspect
from pathlib import Path
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching.revisar import fetch_pending_queue, main as revisar_main


def test_fetch_pending_queue_accepts_retailer_and_reason_filters() -> None:
    sig = inspect.signature(fetch_pending_queue)
    assert "retailer" in sig.parameters
    assert "reason" in sig.parameters


def test_revisar_cli_passes_retailer_and_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def fake_session(repo, **kwargs):
        captured.update(kwargs)
        return {"reviewed": 0}

    monkeypatch.setattr("scripts.matching.revisar.run_review_session", fake_session)
    rc = revisar_main(["--retailer", "tottus", "--reason", "abstencion_n3", "--limite", "25"])
    assert rc == 0
    assert captured["retailer"] == "tottus"
    assert captured["motivo"] == "abstencion_n3"
    assert captured["limit"] == 25


def test_auditar_conflictos_formats_brand_divergences(monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts.matching.auditar_conflictos import format_conflicts_report, summarize_conflicts

    rows = [
        {
            "queue_id": "101",
            "retailer": "plazavea",
            "sku_id": "pv1",
            "sku_brand": "MARCA_A",
            "cand_brand": "marca_b",
            "gtin": "07750000000011",
            "cand_description": "Producto B 500g",
            "priority": "0.85",
        },
        {
            "queue_id": "102",
            "retailer": "wong",
            "sku_id": "w1",
            "sku_brand": "MARCA_C",
            "cand_brand": "marca_c",
            "gtin": "07750000000028",
            "cand_description": "Producto C 500g",
            "priority": "0.50",
        },
    ]
    summary = summarize_conflicts(rows)
    assert summary["total"] == 2
    assert summary["brand_divergences"] == 1
    assert summary["by_retailer"]["plazavea"] == 1
    report = format_conflicts_report(rows)
    assert "MARCA_A" in report
    assert "marca_b" in report
