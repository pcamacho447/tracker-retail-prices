"""Idempotent post-daily serving publish orchestrator."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
import time
from typing import Any
import urllib.error
import urllib.request

from serving_exporter.config import ExporterConfig, QualityGateConfig
from serving_exporter.exporter import ExportResult, export_snapshot, resolve_target_dt
from serving_exporter.gates import QualityGateError
from serving_exporter.typesense_sync import TypesenseSyncError, get_typesense_alias_collection

EXIT_OK = 0
EXIT_UNEXPECTED = 1
EXIT_QUALITY_GATE = 2
EXIT_LOCKED = 3
EXIT_TYPESENSE = 4
EXIT_RELOAD_TIMEOUT = 5

_LIMA_TZ = timezone(timedelta(hours=-5))


@dataclass(frozen=True)
class PublishConfig:
    data_dir: Path
    out_dir: Path
    config_dir: Path
    typesense_url: str = ""
    typesense_api_key: str = ""
    require_typesense: bool = True
    explicit_dt: str | None = None
    force: bool = False
    api_health_url: str | None = None
    web_health_url: str | None = None
    reload_timeout_s: float = 30.0
    reload_poll_s: float = 1.0
    alias_name: str = "trade_items_current"
    log_dir: Path | None = None
    gates: QualityGateConfig | None = None


@dataclass(frozen=True)
class PublishResult:
    exit_code: int
    status: str
    data_dt: str | None = None
    snapshot_id: str | None = None
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)


def _default_notify(title: str, message: str, *, severity: str = "INFO") -> None:
    from scripts.notificador import send_notification

    send_notification(title, message, severity=severity)


def _safe_notify(
    notify_fn: Callable[..., Any],
    title: str,
    message: str,
    *,
    severity: str = "INFO",
) -> None:
    try:
        notify_fn(title, message, severity=severity)
    except Exception:
        pass


def _default_fetch_json(url: str, timeout: float = 2.0) -> dict[str, Any]:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    data = json.loads(raw)
    return data if isinstance(data, dict) else {}


def verify_hot_reload(
    snapshot_id: str,
    *,
    api_health_url: str | None = None,
    web_health_url: str | None = None,
    timeout_s: float = 30.0,
    poll_s: float = 1.0,
    fetch_json_fn: Callable[[str, float], dict[str, Any]] | None = None,
) -> tuple[bool, dict[str, Any]]:
    """Polls API and Web health endpoints until both report `snapshot_id` or timeout expires."""
    targets: dict[str, str] = {}
    if api_health_url:
        targets["api"] = api_health_url
    if web_health_url:
        targets["web"] = web_health_url
    if not targets:
        return True, {}

    fetcher = fetch_json_fn or _default_fetch_json
    deadline = time.monotonic() + max(timeout_s, 0.0)
    last_seen: dict[str, Any] = {k: None for k in targets}

    while True:
        for name, url in targets.items():
            try:
                payload = fetcher(url, 2.0)
                last_seen[name] = payload.get("snapshot_id")
            except Exception as exc:
                last_seen[name] = f"error:{exc}"

        if all(last_seen[k] == snapshot_id for k in targets):
            return True, last_seen

        if time.monotonic() >= deadline:
            return False, last_seen
        time.sleep(min(poll_s, max(deadline - time.monotonic(), 0.0)))


def _write_jsonl_log(cfg: PublishConfig, result: PublishResult) -> None:
    log_dir = cfg.log_dir or (cfg.data_dir / "logs")
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        now_lima = datetime.now(_LIMA_TZ)
        log_path = log_dir / f"serving-export-{now_lima.strftime('%Y-%m-%d')}.jsonl"
        entry = {
            "ts": now_lima.isoformat(),
            "status": result.status,
            "exit_code": result.exit_code,
            "data_dt": result.data_dt,
            "snapshot_id": result.snapshot_id,
            "message": result.message,
            "details": result.details,
        }
        with log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _read_current_manifest(out_dir: Path) -> dict[str, Any] | None:
    manifest_path = out_dir / "current" / "manifest.json"
    if not manifest_path.is_file():
        return None
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def publish_snapshot(
    cfg: PublishConfig,
    *,
    export_fn: Callable[[ExporterConfig], ExportResult] = export_snapshot,
    resolve_dt_fn: Callable[[Path, str | None], str] = resolve_target_dt,
    alias_fn: Callable[..., str | None] = get_typesense_alias_collection,
    reload_fn: Callable[..., tuple[bool, dict[str, Any]]] = verify_hot_reload,
    notify_fn: Callable[..., Any] = _default_notify,
) -> PublishResult:
    """Acquires lock, checks idempotency, exports snapshot, verifies hot-reload, and logs."""
    cfg.out_dir.mkdir(parents=True, exist_ok=True)
    lock_path = cfg.out_dir / ".export.lock"

    with lock_path.open("w", encoding="utf-8") as lock_file:
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            res = PublishResult(
                exit_code=EXIT_LOCKED,
                status="locked",
                message="Another serving publish process holds .export.lock",
            )
            _write_jsonl_log(cfg, res)
            return res

        target_dt: str | None = None
        try:
            target_dt = resolve_dt_fn(cfg.data_dir, cfg.explicit_dt)

            if not cfg.force:
                manifest = _read_current_manifest(cfg.out_dir)
                if manifest and manifest.get("data_dt") == target_dt:
                    ts_ok = True
                    if cfg.typesense_url:
                        ts_meta = manifest.get("typesense") or {}
                        expected_col = ts_meta.get("collection_name") if isinstance(ts_meta, dict) else None
                        actual_col = alias_fn(
                            cfg.typesense_url,
                            cfg.typesense_api_key,
                            cfg.alias_name,
                        )
                        ts_ok = bool(expected_col) and actual_col == expected_col
                    if ts_ok:
                        res = PublishResult(
                            exit_code=EXIT_OK,
                            status="skipped",
                            data_dt=target_dt,
                            snapshot_id=manifest.get("snapshot_id"),
                            message="Snapshot and Typesense alias already up to date",
                        )
                        _write_jsonl_log(cfg, res)
                        return res

            exp_cfg = ExporterConfig(
                data_dir=cfg.data_dir,
                out_dir=cfg.out_dir,
                config_dir=cfg.config_dir,
                dt=target_dt,
                typesense_url=cfg.typesense_url,
                typesense_api_key=cfg.typesense_api_key,
                skip_typesense=not cfg.require_typesense,
                gates=cfg.gates or QualityGateConfig(),
            )

            exp_res = export_fn(exp_cfg)
        except QualityGateError as exc:
            _safe_notify(
                notify_fn,
                "Serving Export Quality Gate Failed",
                f"dt={target_dt}: {exc}",
                severity="CRITICAL",
            )
            res = PublishResult(
                exit_code=EXIT_QUALITY_GATE,
                status="quality_gate_failed",
                data_dt=target_dt,
                message=str(exc),
            )
            _write_jsonl_log(cfg, res)
            return res
        except TypesenseSyncError as exc:
            _safe_notify(
                notify_fn,
                "Serving Export Typesense Failed",
                f"dt={target_dt}: {exc}",
                severity="CRITICAL",
            )
            res = PublishResult(
                exit_code=EXIT_TYPESENSE,
                status="typesense_failed",
                data_dt=target_dt,
                message=str(exc),
            )
            _write_jsonl_log(cfg, res)
            return res
        except Exception as exc:
            _safe_notify(
                notify_fn,
                "Serving Export Unexpected Error",
                f"dt={target_dt}: {exc}",
                severity="CRITICAL",
            )
            res = PublishResult(
                exit_code=EXIT_UNEXPECTED,
                status="unexpected_error",
                data_dt=target_dt,
                message=str(exc),
            )
            _write_jsonl_log(cfg, res)
            return res

        try:
            ok, reload_details = reload_fn(
                exp_res.snapshot_id,
                api_health_url=cfg.api_health_url,
                web_health_url=cfg.web_health_url,
                timeout_s=cfg.reload_timeout_s,
                poll_s=cfg.reload_poll_s,
            )
            if not ok:
                _safe_notify(
                    notify_fn,
                    "Serving Hot-Reload Timeout",
                    f"snapshot={exp_res.snapshot_id} details={reload_details}",
                    severity="CRITICAL",
                )
                res = PublishResult(
                    exit_code=EXIT_RELOAD_TIMEOUT,
                    status="reload_timeout",
                    data_dt=exp_res.data_dt,
                    snapshot_id=exp_res.snapshot_id,
                    message="Services did not reload to new snapshot before timeout",
                    details=reload_details,
                )
                _write_jsonl_log(cfg, res)
                return res

            res = PublishResult(
                exit_code=EXIT_OK,
                status="published",
                data_dt=exp_res.data_dt,
                snapshot_id=exp_res.snapshot_id,
                message="Published serving snapshot",
                details=reload_details,
            )
            _write_jsonl_log(cfg, res)
            return res
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Idempotent serving snapshot publisher")
    parser.add_argument("--data-dir", type=Path, default=Path(os.environ.get("SERVING_DATA_DIR", "data")))
    parser.add_argument("--out-dir", type=Path, default=Path(os.environ.get("SERVING_OUT_DIR", "data/serving")))
    parser.add_argument("--config-dir", type=Path, default=Path(os.environ.get("SERVING_CONFIG_DIR", "config")))
    parser.add_argument("--dt", default=None)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--typesense-url", default=os.environ.get("TYPESENSE_URL", ""))
    parser.add_argument("--typesense-api-key", default=os.environ.get("TYPESENSE_API_KEY", ""))
    parser.add_argument("--api-health-url", default=os.environ.get("SERVING_API_HEALTH_URL"))
    parser.add_argument("--web-health-url", default=os.environ.get("SERVING_WEB_HEALTH_URL"))
    parser.add_argument("--reload-timeout-s", type=float, default=30.0)
    args = parser.parse_args(argv)

    cfg = PublishConfig(
        data_dir=args.data_dir,
        out_dir=args.out_dir,
        config_dir=args.config_dir,
        explicit_dt=args.dt,
        force=args.force,
        typesense_url=args.typesense_url,
        typesense_api_key=args.typesense_api_key,
        api_health_url=args.api_health_url,
        web_health_url=args.web_health_url,
        reload_timeout_s=args.reload_timeout_s,
    )
    res = publish_snapshot(cfg)
    print(json.dumps({"status": res.status, "snapshot_id": res.snapshot_id, "data_dt": res.data_dt}))
    return res.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
