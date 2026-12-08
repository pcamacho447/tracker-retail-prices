"""Idempotent post-daily serving publish orchestrator."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import time
from typing import Any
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
    data_dir: Path = Path("data")
    out_dir: Path = Path("data/serving")
    config_dir: Path = Path("config")
    log_dir: Path = Path("data/logs")
    explicit_dt: str | None = None
    retention_n: int = 3
    force: bool = False
    require_typesense: bool = True
    typesense_url: str = "http://127.0.0.1:8108"
    typesense_api_key: str = "retail-serving-dev-key"
    alias_name: str = "trade_items_current"
    catalog_health_url: str = "http://127.0.0.1:8080/api/v1/health"
    basket_health_url: str = "http://127.0.0.1:8080/api/v1/basket/health"
    reload_timeout_s: float = 15.0
    reload_poll_s: float = 0.5
    skip_reload_check: bool = False
    notify_enabled: bool = True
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
    try:
        from scripts.notificador import send_notification
    except ImportError:
        notificador_path = Path(__file__).resolve().parents[4] / "scripts" / "notificador.py"
        spec = importlib.util.spec_from_file_location("scripts.notificador", notificador_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"Cannot load notificador from {notificador_path}") from None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        send_notification = mod.send_notification

    send_notification(title, message, severity=severity)


def _safe_notify(
    notify_fn: Callable[..., Any],
    title: str,
    message: str,
    *,
    severity: str = "INFO",
    enabled: bool = True,
) -> None:
    if not enabled:
        return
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
    catalog_health_url: str | None = None,
    basket_health_url: str | None = None,
    require_typesense: bool = False,
    timeout_s: float = 15.0,
    poll_s: float = 0.5,
    fetch_json_fn: Callable[[str, float], dict[str, Any]] | None = None,
) -> tuple[bool, dict[str, Any]]:
    """Polls catalog and basket health endpoints until both report `snapshot_id` or timeout."""
    targets: dict[str, str] = {}
    if catalog_health_url:
        targets["catalog"] = catalog_health_url
    if basket_health_url:
        targets["basket"] = basket_health_url
    if not targets:
        return True, {}

    fetcher = fetch_json_fn or _default_fetch_json
    deadline = time.monotonic() + max(timeout_s, 0.0)
    last_seen: dict[str, Any] = {k: None for k in targets}
    passed: dict[str, bool] = {k: False for k in targets}

    while True:
        for name, url in targets.items():
            try:
                payload = fetcher(url, 2.0)
                snap = payload.get("snapshot_id")
                last_seen[name] = snap
                if name == "catalog":
                    ts_ok = (not require_typesense) or (payload.get("typesense_ok") is True)
                    passed[name] = (snap == snapshot_id) and ts_ok
                else:
                    passed[name] = snap == snapshot_id
            except Exception as exc:
                last_seen[name] = f"error:{exc}"
                passed[name] = False

        if all(passed.values()):
            return True, last_seen

        if time.monotonic() >= deadline:
            return False, last_seen
        time.sleep(min(poll_s, max(deadline - time.monotonic(), 0.0)))


def _write_jsonl_log(cfg: PublishConfig, result: PublishResult) -> None:
    try:
        cfg.log_dir.mkdir(parents=True, exist_ok=True)
        now_lima = datetime.now(_LIMA_TZ)
        log_path = cfg.log_dir / f"serving-export-{now_lima.strftime('%Y-%m-%d')}.jsonl"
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

    with lock_path.open("a", encoding="utf-8") as lock_file:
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
                    if cfg.require_typesense:
                        ts_meta = manifest.get("typesense") or {}
                        expected_col = (
                            ts_meta.get("collection_name") if isinstance(ts_meta, dict) else None
                        )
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
                retention_n=cfg.retention_n,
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
                enabled=cfg.notify_enabled,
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
                enabled=cfg.notify_enabled,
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
                enabled=cfg.notify_enabled,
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
            if cfg.skip_reload_check:
                ok = True
                reload_details: dict[str, Any] = {"skipped": True}
            else:
                ok, reload_details = reload_fn(
                    exp_res.snapshot_id,
                    catalog_health_url=cfg.catalog_health_url,
                    basket_health_url=cfg.basket_health_url,
                    require_typesense=cfg.require_typesense,
                    timeout_s=cfg.reload_timeout_s,
                    poll_s=cfg.reload_poll_s,
                )
            if not ok:
                _safe_notify(
                    notify_fn,
                    "Serving Hot-Reload Timeout",
                    f"snapshot={exp_res.snapshot_id} details={reload_details}",
                    severity="CRITICAL",
                    enabled=cfg.notify_enabled,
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

            _safe_notify(
                notify_fn,
                "retail-intel-pe serving publish",
                f"Published snapshot={exp_res.snapshot_id} dt={exp_res.data_dt}",
                severity="INFO",
                enabled=cfg.notify_enabled,
            )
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Idempotent serving snapshot publisher")
    parser.add_argument(
        "--data-dir", type=Path, default=Path(os.environ.get("SERVING_DATA_DIR", "data"))
    )
    parser.add_argument(
        "--out-dir", type=Path, default=Path(os.environ.get("SERVING_OUT_DIR", "data/serving"))
    )
    parser.add_argument(
        "--config-dir", type=Path, default=Path(os.environ.get("SERVING_CONFIG_DIR", "config"))
    )
    parser.add_argument(
        "--log-dir", type=Path, default=Path(os.environ.get("SERVING_LOG_DIR", "data/logs"))
    )
    parser.add_argument("--dt", default=None)
    parser.add_argument("--retention-n", type=int, default=3)
    parser.add_argument("--force", action="store_true")
    parser.add_argument(
        "--require-typesense",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    parser.add_argument("--skip-typesense", action="store_true")
    parser.add_argument(
        "--typesense-url", default=os.environ.get("TYPESENSE_URL", "http://127.0.0.1:8108")
    )
    parser.add_argument(
        "--typesense-api-key",
        default=os.environ.get("TYPESENSE_API_KEY", "retail-serving-dev-key"),
    )
    parser.add_argument(
        "--typesense-alias",
        default=os.environ.get("TYPESENSE_ALIAS", "trade_items_current"),
    )
    parser.add_argument(
        "--catalog-health-url",
        default=os.environ.get(
            "SERVING_CATALOG_HEALTH_URL", "http://127.0.0.1:8080/api/v1/health"
        ),
    )
    parser.add_argument(
        "--basket-health-url",
        default=os.environ.get(
            "SERVING_BASKET_HEALTH_URL", "http://127.0.0.1:8080/api/v1/basket/health"
        ),
    )
    parser.add_argument("--reload-timeout-s", type=float, default=15.0)
    parser.add_argument("--reload-poll-s", type=float, default=0.5)
    parser.add_argument("--skip-reload-check", action="store_true")
    parser.add_argument("--no-notify", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    require_ts = False if args.skip_typesense else args.require_typesense

    cfg = PublishConfig(
        data_dir=args.data_dir,
        out_dir=args.out_dir,
        config_dir=args.config_dir,
        log_dir=args.log_dir,
        explicit_dt=args.dt,
        retention_n=args.retention_n,
        force=args.force,
        require_typesense=require_ts,
        typesense_url=args.typesense_url,
        typesense_api_key=args.typesense_api_key,
        alias_name=args.typesense_alias,
        catalog_health_url=args.catalog_health_url,
        basket_health_url=args.basket_health_url,
        reload_timeout_s=args.reload_timeout_s,
        reload_poll_s=args.reload_poll_s,
        skip_reload_check=args.skip_reload_check,
        notify_enabled=not args.no_notify,
    )
    res = publish_snapshot(cfg)
    print(json.dumps({"status": res.status, "snapshot_id": res.snapshot_id, "data_dt": res.data_dt}))
    return res.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
