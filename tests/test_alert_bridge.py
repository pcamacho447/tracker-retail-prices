from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from typing import Any

import pytest

from scripts.alert_bridge import (
    create_bridge_server,
    format_alert_notification,
)


def test_format_and_severity_mapping() -> None:
    crit_payload: dict[str, Any] = {
        "status": "firing",
        "alerts": [
            {
                "status": "firing",
                "labels": {
                    "alertname": "ServingHighErrorRate",
                    "severity": "critical",
                    "job": "catalog-deals-service",
                },
                "annotations": {
                    "summary": "High 5xx error rate on catalog-deals-service",
                    "description": "HTTP 5xx error rate exceeded 5% over 5 minutes.",
                },
                "startsAt": "2026-12-08T19:00:00Z",
            }
        ],
    }
    title, msg, sev = format_alert_notification(crit_payload)
    assert sev == "CRITICAL"
    assert "ServingHighErrorRate" in title
    assert "catalog-deals-service" in msg
    assert "HTTP 5xx error rate exceeded 5%" in msg

    warn_payload: dict[str, Any] = {
        "status": "firing",
        "alerts": [
            {
                "status": "firing",
                "labels": {
                    "alertname": "ServingSnapshotStale",
                    "severity": "warning",
                    "service": "basket-optimizer-service",
                },
                "annotations": {
                    "summary": "Serving snapshot is stale",
                    "description": "Snapshot age > 36h.",
                },
                "startsAt": "2026-12-08T19:05:00Z",
            }
        ],
    }
    title_w, msg_w, sev_w = format_alert_notification(warn_payload)
    assert sev_w == "WARN"
    assert "ServingSnapshotStale" in title_w
    assert "basket-optimizer-service" in msg_w

    resolved_payload: dict[str, Any] = {
        "status": "resolved",
        "alerts": [
            {
                "status": "resolved",
                "labels": {
                    "alertname": "ServingHighErrorRate",
                    "severity": "critical",
                    "job": "catalog-deals-service",
                },
                "annotations": {
                    "summary": "High 5xx error rate resolved",
                    "description": "Back to normal.",
                },
                "startsAt": "2026-12-08T19:00:00Z",
                "endsAt": "2026-12-08T19:10:00Z",
            }
        ],
    }
    title_r, _, sev_r = format_alert_notification(resolved_payload)
    assert sev_r == "INFO"
    assert title_r.startswith("[RESOLVED]")


def _http_call(url: str, *, method: str = "GET", body: bytes | None = None) -> tuple[int, dict[str, Any]]:
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return int(resp.status), json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return int(exc.code), json.loads(exc.read().decode("utf-8"))


def test_http_bridge_dispatches_to_notifier_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RETAIL_NOTIFY_NTFY_URL", "https://ntfy.example.com/topic")
    monkeypatch.delenv("RETAIL_NOTIFY_TELEGRAM_TOKEN", raising=False)
    monkeypatch.delenv("RETAIL_NOTIFY_TELEGRAM_CHAT_ID", raising=False)

    calls: list[tuple[str, str, str]] = []

    def fake_notify(title: str, message: str, *, severity: str = "INFO", timeout: float = 5.0) -> dict[str, bool]:
        calls.append((title, message, severity))
        return {"ntfy": True, "telegram": False, "local": False}

    server = create_bridge_server("127.0.0.1", 0, notify_fn=fake_notify)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"

        status_h, health = _http_call(f"{base}/healthz")
        assert status_h == 200
        assert health["status"] == "ok"
        assert health["channels"] == {"ntfy": True, "telegram": False}
        assert "ntfy.example.com" not in json.dumps(health)

        payload = json.dumps(
            {
                "status": "firing",
                "alerts": [
                    {
                        "status": "firing",
                        "labels": {"alertname": "ServingHighErrorRate", "severity": "critical", "job": "catalog"},
                        "annotations": {"summary": "5xx spike", "description": "Rate > 5%"},
                    }
                ],
            }
        ).encode("utf-8")
        status_p, resp_p = _http_call(f"{base}/alertmanager", method="POST", body=payload)
        assert status_p == 200
        assert resp_p["delivered"] is True
        assert resp_p["processed"] == 1
        assert len(calls) == 1
        assert calls[0][2] == "CRITICAL"
        assert "ServingHighErrorRate" in calls[0][0]
    finally:
        server.shutdown()
        server.server_close()


def test_http_bridge_degrades_gracefully_without_credentials_and_rejects_bad_json(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("RETAIL_NOTIFY_NTFY_URL", raising=False)
    monkeypatch.delenv("RETAIL_NOTIFY_TELEGRAM_TOKEN", raising=False)
    monkeypatch.delenv("RETAIL_NOTIFY_TELEGRAM_CHAT_ID", raising=False)

    calls: list[tuple[str, str, str]] = []

    def fake_notify(title: str, message: str, *, severity: str = "INFO", timeout: float = 5.0) -> dict[str, bool]:
        calls.append((title, message, severity))
        return {"ntfy": False, "telegram": False, "local": False}

    server = create_bridge_server("127.0.0.1", 0, notify_fn=fake_notify)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"

        payload = json.dumps(
            {
                "status": "firing",
                "alerts": [
                    {
                        "status": "firing",
                        "labels": {"alertname": "SmokeTest", "severity": "warning", "job": "obs-smoke"},
                        "annotations": {"summary": "Smoke test"},
                    }
                ],
            }
        ).encode("utf-8")
        status_p, resp_p = _http_call(f"{base}/alertmanager", method="POST", body=payload)
        assert status_p == 200
        assert resp_p["delivered"] is False
        assert resp_p["reason"] == "no_channels_configured"
        assert calls == []
        captured = capsys.readouterr()
        assert "no_channels" in captured.err.lower() or "sin canales" in captured.err.lower()

        status_bad, resp_bad = _http_call(f"{base}/alertmanager", method="POST", body=b"{not-json")
        assert status_bad == 400
        assert resp_bad["error"] == "invalid_json"

        status_404, _ = _http_call(f"{base}/unknown")
        assert status_404 == 404
    finally:
        server.shutdown()
        server.server_close()
