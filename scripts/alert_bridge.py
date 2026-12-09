"""Puente HTTP stdlib entre Alertmanager webhook y scripts.notificador."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.notificador import send_notification  # noqa: E402

NotifyFn = Callable[..., dict[str, bool]]
MAX_BODY_BYTES = 1024 * 1024


def configured_remote_channels() -> dict[str, bool]:
    """Devuelve qué canales remotos están configurados vía RETAIL_NOTIFY_*."""
    ntfy_ok = bool(os.environ.get("RETAIL_NOTIFY_NTFY_URL", "").strip())
    tg_ok = bool(
        os.environ.get("RETAIL_NOTIFY_TELEGRAM_TOKEN", "").strip()
        and os.environ.get("RETAIL_NOTIFY_TELEGRAM_CHAT_ID", "").strip()
    )
    return {"ntfy": ntfy_ok, "telegram": tg_ok}


def format_alert_notification(
    payload: dict[str, Any],
    *,
    max_chars: int = 3500,
) -> tuple[str, str, str]:
    """Formatea un webhook de Alertmanager en (title, message, severity)."""
    alerts_raw = payload.get("alerts")
    alerts: list[dict[str, Any]] = [a for a in alerts_raw if isinstance(a, dict)] if isinstance(alerts_raw, list) else []

    payload_status = str(payload.get("status", "")).lower()
    all_resolved = bool(alerts) and all(str(a.get("status", "")).lower() == "resolved" for a in alerts)
    is_resolved = payload_status == "resolved" or all_resolved

    if is_resolved:
        severity = "INFO"
    else:
        severities = {
            str(a.get("labels", {}).get("severity", "")).lower()
            for a in alerts
            if isinstance(a.get("labels"), dict) and str(a.get("status", "firing")).lower() != "resolved"
        }
        if "critical" in severities:
            severity = "CRITICAL"
        elif "warning" in severities or "warn" in severities:
            severity = "WARN"
        else:
            severity = "INFO"

    raw_common = payload.get("commonLabels")
    common_labels: dict[str, Any] = raw_common if isinstance(raw_common, dict) else {}
    raw_first = alerts[0].get("labels") if alerts else None
    first_labels: dict[str, Any] = raw_first if isinstance(raw_first, dict) else {}
    alertname = str(common_labels.get("alertname") or first_labels.get("alertname") or "Alertmanager")
    prefix = "[RESOLVED] " if is_resolved else ""
    extra = f" (+{len(alerts) - 1})" if len(alerts) > 1 else ""
    title = f"{prefix}{alertname}{extra}"

    lines: list[str] = []
    for alert in alerts:
        raw_labels = alert.get("labels")
        labels: dict[str, Any] = raw_labels if isinstance(raw_labels, dict) else {}
        raw_annotations = alert.get("annotations")
        annotations: dict[str, Any] = raw_annotations if isinstance(raw_annotations, dict) else {}
        a_name = str(labels.get("alertname") or alertname)
        target = str(labels.get("job") or labels.get("service") or "-")
        a_status = str(alert.get("status") or payload_status or "firing")
        summary = str(annotations.get("summary") or "").strip()
        desc = str(annotations.get("description") or "").strip()
        starts_at = str(alert.get("startsAt") or "").strip()

        parts = [f"- {a_name} [{a_status}] ({target})"]
        if summary:
            parts.append(f"  summary: {summary}")
        if desc:
            parts.append(f"  detail: {desc}")
        if starts_at:
            parts.append(f"  startsAt: {starts_at}")
        lines.append("\n".join(parts))

    body = "\n".join(lines) if lines else "Alerta recibida sin detalle."
    if len(body) > max_chars:
        body = body[: max(0, max_chars - 18)] + "\n... [truncado]"
    return title, body, severity


class AlertBridgeServer(ThreadingHTTPServer):
    """Servidor HTTP con función de notificación inyectable."""

    def __init__(
        self,
        server_address: tuple[str, int],
        notify_fn: NotifyFn | None = None,
    ) -> None:
        self.notify_fn: NotifyFn = notify_fn or send_notification
        super().__init__(server_address, AlertBridgeHandler)


class AlertBridgeHandler(BaseHTTPRequestHandler):
    """Handler HTTP para /healthz y /alertmanager."""

    server: AlertBridgeServer

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _send_json(self, status_code: int, body: dict[str, Any]) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path == "/healthz":
            self._send_json(200, {"status": "ok", "channels": configured_remote_channels()})
            return
        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:
        if self.path != "/alertmanager":
            self._send_json(404, {"error": "not_found"})
            return

        length_hdr = self.headers.get("Content-Length", "0")
        try:
            content_length = int(length_hdr)
        except ValueError:
            self._send_json(400, {"error": "invalid_content_length"})
            return

        if content_length < 0 or content_length > MAX_BODY_BYTES:
            self._send_json(413, {"error": "payload_too_large"})
            return

        raw_body = self.rfile.read(content_length)
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except Exception:
            self._send_json(400, {"error": "invalid_json"})
            return

        if not isinstance(payload, dict):
            self._send_json(400, {"error": "invalid_json"})
            return

        alerts = payload.get("alerts")
        if not isinstance(alerts, list) or not alerts:
            self._send_json(200, {"status": "ok", "processed": 0, "delivered": False})
            return

        title, message, severity = format_alert_notification(payload)
        channels = configured_remote_channels()
        if not any(channels.values()):
            print(
                f"[alert-bridge] WARN: alerta recibida sin canales RETAIL_NOTIFY_* configurados; "
                f"descartando con HTTP 200: {title}",
                file=sys.stderr,
                flush=True,
            )
            self._send_json(
                200,
                {
                    "status": "ok",
                    "processed": len(alerts),
                    "delivered": False,
                    "reason": "no_channels_configured",
                },
            )
            return

        try:
            res = self.server.notify_fn(title, message, severity=severity)
        except Exception as exc:
            print(f"[alert-bridge] ERROR al despachar alerta '{title}': {exc}", file=sys.stderr, flush=True)
            res = {"ntfy": False, "telegram": False, "local": False}

        self._send_json(
            200,
            {
                "status": "ok",
                "processed": len(alerts),
                "delivered": any(res.values()),
                "channels": res,
            },
        )


def create_bridge_server(
    host: str = "0.0.0.0",
    port: int = 9095,
    *,
    notify_fn: NotifyFn | None = None,
) -> AlertBridgeServer:
    """Crea el servidor HTTP del puente de alertas."""
    return AlertBridgeServer((host, port), notify_fn=notify_fn)


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada CLI para ejecutar el puente Alertmanager -> notificador."""
    parser = argparse.ArgumentParser(description="Alertmanager webhook bridge hacia scripts.notificador")
    parser.add_argument("--host", default="0.0.0.0", help="Host de escucha (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=9095, help="Puerto de escucha (default: 9095)")
    args = parser.parse_args(list(argv) if argv is not None else None)

    server = create_bridge_server(args.host, args.port)
    print(f"[alert-bridge] escuchando en {args.host}:{args.port}", file=sys.stderr, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
