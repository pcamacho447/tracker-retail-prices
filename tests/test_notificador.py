from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import urllib.error

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts import notificador  # noqa: E402
from scripts.notificador import classify_violation_severity, send_notification  # noqa: E402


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


def test_cli_unit_failure_sends_critical_with_journal_tail(monkeypatch: pytest.MonkeyPatch) -> None:
    seen_cmds: list[list[str]] = []
    sent: list[tuple[str, str, str]] = []

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        seen_cmds.append(cmd)
        if cmd[:2] == ["systemctl", "--user"]:
            return subprocess.CompletedProcess(
                args=cmd,
                returncode=0,
                stdout="Result=exit-code\nExecMainCode=1\nExecMainStatus=1\nActiveState=failed\nSubState=failed\n",
                stderr="",
            )
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=0,
            stdout="step 1 ok\nERROR: bronze gate failed\n",
            stderr="",
        )

    def fake_send(title: str, message: str, *, severity: str = "INFO", timeout: float = 5.0) -> dict[str, bool]:
        sent.append((title, message, severity))
        return {"ntfy": True, "telegram": False, "local": False}

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(notificador, "send_notification", fake_send)

    rc = notificador.main(["unit-failure", "retail-intel-daily.service"])
    assert rc == 0
    assert len(sent) == 1
    title, body, sev = sent[0]
    assert sev == "CRITICAL"
    assert "retail-intel-daily.service" in title
    assert "Result=exit-code" in body
    assert "ERROR: bronze gate failed" in body
    assert any(cmd[:3] == ["journalctl", "--user", "-u"] and "retail-intel-daily.service" in cmd for cmd in seen_cmds)


def test_cli_unit_failure_truncates_and_degrades_when_journal_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[tuple[str, str, str]] = []

    def fake_send(title: str, message: str, *, severity: str = "INFO", timeout: float = 5.0) -> dict[str, bool]:
        sent.append((title, message, severity))
        return {"ntfy": False, "telegram": False, "local": False}

    monkeypatch.setattr(notificador, "send_notification", fake_send)

    # Caso 1: salida enorme -> truncada a <= 3500 chars conservando encabezado y cola
    def huge_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["systemctl", "--user"]:
            return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="Result=oom-kill\n", stderr="")
        lines = [f"line-{idx:04d} " + ("x" * 60) for idx in range(120)]
        lines.append("TAIL_FINAL_MARKER")
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="\n".join(lines), stderr="")

    monkeypatch.setattr(subprocess, "run", huge_run)
    rc = notificador.main(["unit-failure", "retail-intel-weekly.service"])
    assert rc == 0
    assert len(sent) == 1
    _, huge_body, huge_sev = sent[0]
    assert huge_sev == "CRITICAL"
    assert len(huge_body) <= 3500
    assert "Result=oom-kill" in huge_body
    assert "TAIL_FINAL_MARKER" in huge_body

    # Caso 2: fallo de subproceso (OSError / TimeoutExpired) -> fallback seguro y exit 0
    sent.clear()

    def broken_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["systemctl", "--user"]:
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=5.0)
        raise OSError("journald unavailable")

    monkeypatch.setattr(subprocess, "run", broken_run)
    rc2 = notificador.main(["unit-failure", "retail-intel-weekly.service"])
    assert rc2 == 0
    assert len(sent) == 1
    _, err_body, err_sev = sent[0]
    assert err_sev == "CRITICAL"
    assert "journal no disponible" in err_body.lower()
