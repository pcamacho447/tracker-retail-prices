"""Notificador remoto fail-safe ($0/mes) vía ntfy, Telegram o notify-send local."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Iterable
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
