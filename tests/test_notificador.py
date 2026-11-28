from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import urllib.error
from unittest.mock import MagicMock

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.notificador import classify_violation_severity, send_notification


def test_classify_violation_severity() -> None:
    assert classify_violation_severity(["D0_MISSING_DAYS", "D3_LOW_COVERAGE:tottus"]) == "WARN"
    assert classify_violation_severity(["D1_RETAILER_FAILED:plazavea", "D0_MISSING_DAYS"]) == "CRITICAL"
    assert classify_violation_severity(["D6_GATE"]) == "CRITICAL"
    assert classify_violation_severity(["D12_BLOCKED:wong"]) == "CRITICAL"
    assert classify_violation_severity(["D13_IDENTIDAD_FAILED"]) == "CRITICAL"
    assert classify_violation_severity([]) == "INFO"


def test_send_notification_ntfy_and_telegram(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, dict[str, str], bytes]] = []

    class FakeResp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self) -> bytes:
            return b"ok"

    def fake_urlopen(req, timeout=5.0):
        headers = {k.lower(): v for k, v in req.header_items()}
        calls.append((req.full_url, headers, req.data or b""))
        return FakeResp()

    monkeypatch.setenv("RETAIL_NOTIFY_NTFY_URL", "https://ntfy.example.com/retail-alerts")
    monkeypatch.setenv("RETAIL_NOTIFY_TELEGRAM_TOKEN", "123:ABC")
    monkeypatch.setenv("RETAIL_NOTIFY_TELEGRAM_CHAT_ID", "-100999")
    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    monkeypatch.setattr("shutil.which", lambda _: None)

    res = send_notification("Alerta diaria", "Fallo en wong", severity="CRITICAL")
    assert res["ntfy"] is True
    assert res["telegram"] is True
    assert len(calls) == 2

    ntfy_url, ntfy_headers, ntfy_body = calls[0]
    assert ntfy_url == "https://ntfy.example.com/retail-alerts"
    assert ntfy_headers.get("priority") == "urgent"
    assert "Alerta diaria" in ntfy_headers.get("title", "")
    assert "Fallo en wong" in ntfy_body.decode("utf-8")

    tg_url, tg_headers, tg_body = calls[1]
    assert tg_url == "https://api.telegram.org/bot123:ABC/sendMessage"
    assert tg_headers.get("content-type") == "application/json"
    payload = json.loads(tg_body.decode("utf-8"))
    assert payload["chat_id"] == "-100999"
    assert "[CRITICAL]" in payload["text"]
    assert "Fallo en wong" in payload["text"]


def test_send_notification_falls_back_to_notify_send_and_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RETAIL_NOTIFY_NTFY_URL", "https://ntfy.example.com/retail-alerts")
    monkeypatch.delenv("RETAIL_NOTIFY_TELEGRAM_TOKEN", raising=False)
    monkeypatch.delenv("RETAIL_NOTIFY_TELEGRAM_CHAT_ID", raising=False)

    def broken_urlopen(req, timeout=5.0):
        raise urllib.error.URLError("network down")

    local_calls: list[list[str]] = []
    monkeypatch.setattr("urllib.request.urlopen", broken_urlopen)
    monkeypatch.setattr("shutil.which", lambda cmd: "/usr/bin/notify-send" if cmd == "notify-send" else None)
    monkeypatch.setattr("subprocess.run", lambda cmd, check=False: local_calls.append(cmd))

    res = send_notification("Aviso", "Falta un día", severity="WARN")
    assert res["ntfy"] is False
    assert res["local"] is True
    assert len(local_calls) == 1
    assert local_calls[0][0] == "notify-send"
