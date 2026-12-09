"""Notificador remoto fail-safe ($0/mes) vía ntfy, Telegram o notify-send local."""

# NOTA: Mantener compatible con Python 3.10+ y stdlib pura;
# retail-intel-fail-notify@.service lo ejecuta con /usr/bin/python3 para sobrevivir a fallos de .venv.

from __future__ import annotations

import argparse
from collections.abc import Iterable, Sequence
import json
import os
import shutil
import subprocess
import sys
import urllib.request

CRITICAL_PREFIXES: tuple[str, ...] = (
    "D1_RETAILER_FAILED",
    "D6_GATE",
    "D12_BLOCKED",
    "D13_IDENTIDAD_FAILED",
)

_NTFY_PRIORITY = {
    "CRITICAL": "urgent",
    "WARN": "high",
    "INFO": "default",
}


def classify_violation_severity(violations: Iterable[str]) -> str:
    """Devuelve 'CRITICAL', 'WARN' o 'INFO' según las violaciones detectadas."""
    vlist = [str(v) for v in violations if v]
    if not vlist:
        return "INFO"
    for v in vlist:
        if any(v == prefix or v.startswith(f"{prefix}:") for prefix in CRITICAL_PREFIXES):
            return "CRITICAL"
    return "WARN"


def _send_ntfy(url: str, title: str, message: str, severity: str, timeout: float) -> bool:
    priority = _NTFY_PRIORITY.get(severity.upper(), "default")
    req = urllib.request.Request(
        url,
        data=message.encode("utf-8"),
        method="POST",
        headers={
            "Title": title,
            "Priority": priority,
            "Content-Type": "text/plain; charset=utf-8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return 200 <= getattr(resp, "status", 200) < 300


def _send_telegram(token: str, chat_id: str, title: str, message: str, severity: str, timeout: float) -> bool:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    text = f"[{severity.upper()}] {title}\n{message}"
    payload = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return 200 <= getattr(resp, "status", 200) < 300


def send_notification(
    title: str,
    message: str,
    *,
    severity: str = "INFO",
    timeout: float = 5.0,
) -> dict[str, bool]:
    """Envía alertas por ntfy/Telegram si están configurados y usa notify-send como fallback local.

    Nunca lanza excepciones para no interrumpir la corrida diaria.
    """
    sev = severity.upper()
    results: dict[str, bool] = {"ntfy": False, "telegram": False, "local": False}

    ntfy_url = os.environ.get("RETAIL_NOTIFY_NTFY_URL", "").strip()
    if ntfy_url:
        try:
            results["ntfy"] = _send_ntfy(ntfy_url, title, message, sev, timeout)
        except Exception:
            results["ntfy"] = False

    tg_token = os.environ.get("RETAIL_NOTIFY_TELEGRAM_TOKEN", "").strip()
    tg_chat = os.environ.get("RETAIL_NOTIFY_TELEGRAM_CHAT_ID", "").strip()
    if tg_token and tg_chat:
        try:
            results["telegram"] = _send_telegram(tg_token, tg_chat, title, message, sev, timeout)
        except Exception:
            results["telegram"] = False

    if shutil.which("notify-send"):
        try:
            subprocess.run(["notify-send", f"[{sev}] {title}", message], check=False)
            results["local"] = True
        except Exception:
            results["local"] = False

    return results


def _run_readonly_cmd(cmd: list[str], *, timeout: float, fallback: str) -> str:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except Exception:
        return fallback
    output = (proc.stdout or "").strip()
    if output:
        return output
    err = (proc.stderr or "").strip()
    return err if err else fallback


def collect_unit_failure_context(
    unit_name: str,
    *,
    lines: int = 20,
    max_chars: int = 3500,
    cmd_timeout: float = 5.0,
) -> str:
    """Recopila estado systemd y cola del journal de una unidad fallida, acotado a max_chars."""
    state_text = _run_readonly_cmd(
        [
            "systemctl",
            "--user",
            "show",
            unit_name,
            "--property=Result,ExecMainCode,ExecMainStatus,ActiveState,SubState",
        ],
        timeout=cmd_timeout,
        fallback="(estado systemd no disponible)",
    )
    journal_text = _run_readonly_cmd(
        ["journalctl", "--user", "-u", unit_name, "-n", str(lines), "--no-pager", "-o", "cat"],
        timeout=cmd_timeout,
        fallback="(journal no disponible)",
    )

    header = f"Unit: {unit_name}\n{state_text}\n\nJournal (ultimas {lines} lineas):\n"
    if len(header) + len(journal_text) <= max_chars:
        return header + journal_text

    marker = "... [truncado] ...\n"
    remaining = max_chars - len(header) - len(marker)
    if remaining <= 0:
        return (header + journal_text)[:max_chars]
    return header + marker + journal_text[-remaining:]


def notify_unit_failure(
    unit_name: str,
    *,
    lines: int = 20,
    max_chars: int = 3500,
) -> dict[str, bool]:
    """Envía notificación CRITICAL tras fallo de unidad systemd."""
    body = collect_unit_failure_context(unit_name, lines=lines, max_chars=max_chars)
    return send_notification(f"systemd unit failed: {unit_name}", body, severity="CRITICAL")


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada CLI fail-safe para notificaciones operativas."""
    parser = argparse.ArgumentParser(description="Notificador operativo retail-intel-pe")
    sub = parser.add_subparsers(dest="command", required=True)

    p_unit = sub.add_parser("unit-failure", help="Notificar fallo de una unidad systemd --user")
    p_unit.add_argument("unit", help="Nombre de la unidad systemd fallida (e.g. %i)")
    p_unit.add_argument("--lines", type=int, default=20, help="Líneas finales de journalctl (default: 20)")

    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.command == "unit-failure":
        try:
            notify_unit_failure(args.unit, lines=max(1, int(args.lines)))
        except Exception as exc:
            print(f"[notificador] WARN: no se pudo despachar unit-failure: {exc}", file=sys.stderr)
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
