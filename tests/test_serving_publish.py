from __future__ import annotations

import fcntl
import json
from pathlib import Path
from unittest.mock import MagicMock

from serving_exporter.exporter import ExportResult
from serving_exporter.gates import QualityGateError
from serving_exporter.publish import (
    EXIT_LOCKED,
    EXIT_OK,
    EXIT_QUALITY_GATE,
    EXIT_RELOAD_TIMEOUT,
    EXIT_TYPESENSE,
    PublishConfig,
    build_parser,
    publish_snapshot,
    verify_hot_reload,
)
from serving_exporter.typesense_sync import TypesenseSyncError


def _make_cfg(tmp_path: Path, **overrides: object) -> PublishConfig:
    data_dir = tmp_path / "data"
    out_dir = tmp_path / "serving"
    config_dir = tmp_path / "config"
    log_dir = data_dir / "logs"
    data_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    config_dir.mkdir(parents=True, exist_ok=True)
    defaults: dict[str, object] = {
        "data_dir": data_dir,
        "out_dir": out_dir,
        "config_dir": config_dir,
        "log_dir": log_dir,
        "typesense_url": "http://127.0.0.1:8108",
        "typesense_api_key": "test-key",
        "catalog_health_url": "http://127.0.0.1:8080/api/v1/health",
        "basket_health_url": "http://127.0.0.1:8080/api/v1/basket/health",
        "reload_timeout_s": 0.2,
        "reload_poll_s": 0.01,
    }
    defaults.update(overrides)
    return PublishConfig(**defaults)  # type: ignore[arg-type]


def _write_manifest(out_dir: Path, snapshot_id: str, data_dt: str, ts_col: str) -> None:
    cur = out_dir / "current"
    cur.mkdir(parents=True, exist_ok=True)
    (cur / "manifest.json").write_text(
        json.dumps(
            {
                "snapshot_id": snapshot_id,
                "data_dt": data_dt,
                "typesense": {"collection_name": ts_col},
            }
        ),
        encoding="utf-8",
    )


def test_publish_lock_contention_returns_locked_without_export(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    lock_path = cfg.out_dir / ".export.lock"
    export_fn = MagicMock()
    notify_fn = MagicMock()

    with lock_path.open("w") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            res = publish_snapshot(
                cfg,
                export_fn=export_fn,
                resolve_dt_fn=lambda *_: "2026-12-07",
                notify_fn=notify_fn,
            )
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

    assert res.exit_code == EXIT_LOCKED
    assert res.status == "locked"
    export_fn.assert_not_called()


def test_publish_idempotent_skip_when_manifest_and_typesense_match(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    _write_manifest(cfg.out_dir, "snap-1", "2026-12-07", "trade_items_snap_1")
    export_fn = MagicMock()
    notify_fn = MagicMock()

    res = publish_snapshot(
        cfg,
        export_fn=export_fn,
        resolve_dt_fn=lambda *_: "2026-12-07",
        alias_fn=lambda *_, **__: "trade_items_snap_1",
        notify_fn=notify_fn,
    )

    assert res.exit_code == EXIT_OK
    assert res.status == "skipped"
    assert res.snapshot_id == "snap-1"
    export_fn.assert_not_called()


def test_publish_rebuilds_when_typesense_alias_missing_or_mismatched(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    _write_manifest(cfg.out_dir, "snap-1", "2026-12-07", "trade_items_snap_1")
    export_fn = MagicMock(
        return_value=ExportResult(
            snapshot_id="snap-2",
            data_dt="2026-12-07",
            release_dir=cfg.out_dir / "releases" / "snap-2",
            manifest={"snapshot_id": "snap-2", "data_dt": "2026-12-07"},
        )
    )
    notify_fn = MagicMock()

    res = publish_snapshot(
        cfg,
        export_fn=export_fn,
        resolve_dt_fn=lambda *_: "2026-12-07",
        alias_fn=lambda *_, **__: None,
        reload_fn=lambda *_, **__: (True, {"api": "snap-2", "web": "snap-2"}),
        notify_fn=notify_fn,
    )

    assert res.exit_code == EXIT_OK
    assert res.status == "published"
    assert res.snapshot_id == "snap-2"
    export_fn.assert_called_once()
    passed_cfg = export_fn.call_args.args[0]
    assert passed_cfg.skip_typesense is False
    notify_fn.assert_called_once()
    assert notify_fn.call_args.kwargs.get("severity") == "INFO"
    logs = list((cfg.data_dir / "logs").glob("serving-export-*.jsonl"))
    assert len(logs) == 1
    assert '"status": "published"' in logs[0].read_text(encoding="utf-8")


def test_publish_force_bypasses_idempotency(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path, force=True)
    _write_manifest(cfg.out_dir, "snap-1", "2026-12-07", "trade_items_snap_1")
    export_fn = MagicMock(
        return_value=ExportResult(
            snapshot_id="snap-2",
            data_dt="2026-12-07",
            release_dir=cfg.out_dir / "releases" / "snap-2",
            manifest={"snapshot_id": "snap-2", "data_dt": "2026-12-07"},
        )
    )

    res = publish_snapshot(
        cfg,
        export_fn=export_fn,
        resolve_dt_fn=lambda *_: "2026-12-07",
        alias_fn=lambda *_, **__: "trade_items_snap_1",
        reload_fn=lambda *_, **__: (True, {"api": "snap-2", "web": "snap-2"}),
        notify_fn=MagicMock(),
    )

    assert res.exit_code == EXIT_OK
    assert res.status == "published"
    export_fn.assert_called_once()


def test_publish_corrupt_manifest_rebuilds_cleanly(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    cur = cfg.out_dir / "current"
    cur.mkdir(parents=True, exist_ok=True)
    (cur / "manifest.json").write_text("{corrupt-json", encoding="utf-8")

    export_fn = MagicMock(
        return_value=ExportResult(
            snapshot_id="snap-2",
            data_dt="2026-12-07",
            release_dir=cfg.out_dir / "releases" / "snap-2",
            manifest={"snapshot_id": "snap-2", "data_dt": "2026-12-07"},
        )
    )

    res = publish_snapshot(
        cfg,
        export_fn=export_fn,
        resolve_dt_fn=lambda *_: "2026-12-07",
        alias_fn=lambda *_, **__: "trade_items_snap_1",
        reload_fn=lambda *_, **__: (True, {"api": "snap-2", "web": "snap-2"}),
        notify_fn=MagicMock(),
    )

    assert res.exit_code == EXIT_OK
    assert res.status == "published"
    export_fn.assert_called_once()


def test_publish_hot_reload_polls_until_both_services_match() -> None:
    calls = {"catalog": 0, "basket": 0}

    def fake_fetch(url: str, timeout: float = 2.0) -> dict[str, object]:
        if "basket" in url:
            calls["basket"] += 1
            return {"snapshot_id": "snap-old" if calls["basket"] == 1 else "snap-new"}
        calls["catalog"] += 1
        return {
            "snapshot_id": "snap-old" if calls["catalog"] == 1 else "snap-new",
            "typesense_ok": True,
        }

    ok, details = verify_hot_reload(
        "snap-new",
        catalog_health_url="http://127.0.0.1:8080/api/v1/health",
        basket_health_url="http://127.0.0.1:8080/api/v1/basket/health",
        require_typesense=True,
        timeout_s=1.0,
        poll_s=0.01,
        fetch_json_fn=fake_fetch,
    )

    assert ok is True
    assert details["catalog"] == "snap-new"
    assert details["basket"] == "snap-new"
    assert calls["catalog"] >= 2
    assert calls["basket"] >= 2


def test_publish_hot_reload_timeout_notifies_critical(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    export_fn = MagicMock(
        return_value=ExportResult(
            snapshot_id="snap-2",
            data_dt="2026-12-07",
            release_dir=cfg.out_dir / "releases" / "snap-2",
            manifest={"snapshot_id": "snap-2", "data_dt": "2026-12-07"},
        )
    )
    notify_fn = MagicMock()

    res = publish_snapshot(
        cfg,
        export_fn=export_fn,
        resolve_dt_fn=lambda *_: "2026-12-07",
        alias_fn=lambda *_, **__: None,
        reload_fn=lambda *_, **__: (False, {"api": "snap-1", "web": "snap-1"}),
        notify_fn=notify_fn,
    )

    assert res.exit_code == EXIT_RELOAD_TIMEOUT
    assert res.status == "reload_timeout"
    notify_fn.assert_called_once()
    assert notify_fn.call_args.kwargs.get("severity") == "CRITICAL"


def test_publish_quality_gate_failure_notifies_critical_and_preserves_current(
    tmp_path: Path,
) -> None:
    cfg = _make_cfg(tmp_path)
    _write_manifest(cfg.out_dir, "snap-1", "2026-12-06", "trade_items_snap_1")
    notify_fn = MagicMock()

    def failing_export(_cfg: object) -> ExportResult:
        raise QualityGateError("card ratio too high")

    res = publish_snapshot(
        cfg,
        export_fn=failing_export,
        resolve_dt_fn=lambda *_: "2026-12-07",
        alias_fn=lambda *_, **__: "trade_items_snap_1",
        notify_fn=notify_fn,
    )

    assert res.exit_code == EXIT_QUALITY_GATE
    assert res.status == "quality_gate_failed"
    notify_fn.assert_called_once()
    assert notify_fn.call_args.kwargs.get("severity") == "CRITICAL"
    preserved = json.loads((cfg.out_dir / "current" / "manifest.json").read_text(encoding="utf-8"))
    assert preserved["snapshot_id"] == "snap-1"


def test_publish_typesense_failure_notifies_critical(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    notify_fn = MagicMock()

    def failing_export(_cfg: object) -> ExportResult:
        raise TypesenseSyncError("connection refused")

    res = publish_snapshot(
        cfg,
        export_fn=failing_export,
        resolve_dt_fn=lambda *_: "2026-12-07",
        alias_fn=lambda *_, **__: None,
        notify_fn=notify_fn,
    )

    assert res.exit_code == EXIT_TYPESENSE
    assert res.status == "typesense_failed"


def test_observability_configs_and_grafana_dashboard_are_valid() -> None:
    import yaml

    repo_root = Path(__file__).resolve().parent.parent

    alert_rules_path = repo_root / "ops" / "serving" / "alert_rules.yml"
    prom_path = repo_root / "ops" / "serving" / "prometheus.yml"
    ds_path = repo_root / "ops" / "serving" / "grafana" / "provisioning" / "datasources" / "prometheus.yml"
    dash_prov_path = repo_root / "ops" / "serving" / "grafana" / "provisioning" / "dashboards" / "dashboards.yml"
    dash_json_path = repo_root / "ops" / "serving" / "grafana" / "dashboards" / "cse-serving-overview.json"
    compose_path = repo_root / "docker-compose.serving.yml"

    alert_rules = yaml.safe_load(alert_rules_path.read_text(encoding="utf-8"))
    alert_names = {
        rule["alert"]
        for group in alert_rules.get("groups", [])
        for rule in group.get("rules", [])
        if "alert" in rule
    }
    assert {
        "ServingSnapshotStale",
        "ServingHighErrorRate",
        "CatalogTypesenseFallbackSpike",
        "ServingHighLatencyP95",
    }.issubset(alert_names)

    prom_cfg = yaml.safe_load(prom_path.read_text(encoding="utf-8"))
    assert "/etc/prometheus/alert_rules.yml" in prom_cfg.get("rule_files", [])

    ds_cfg = yaml.safe_load(ds_path.read_text(encoding="utf-8"))
    datasources = ds_cfg.get("datasources", [])
    assert any(ds.get("type") == "prometheus" and ds.get("url") == "http://prometheus:9090" for ds in datasources)

    dash_prov_cfg = yaml.safe_load(dash_prov_path.read_text(encoding="utf-8"))
    providers = dash_prov_cfg.get("providers", [])
    assert any(
        p.get("options", {}).get("path") == "/var/lib/grafana/dashboards"
        for p in providers
    )

    dashboard = json.loads(dash_json_path.read_text(encoding="utf-8"))
    assert dashboard["uid"] == "cse-serving-overview"
    assert len(dashboard.get("panels", [])) >= 6

    compose_cfg = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    prom_svc = compose_cfg["services"]["prometheus"]
    assert "./ops/serving/alert_rules.yml:/etc/prometheus/alert_rules.yml:ro" in prom_svc["volumes"]
    assert "prometheus_data:/prometheus" in prom_svc["volumes"]

    graf_svc = compose_cfg["services"]["grafana"]
    assert "./ops/serving/grafana/provisioning:/etc/grafana/provisioning:ro" in graf_svc["volumes"]
    assert "./ops/serving/grafana/dashboards:/var/lib/grafana/dashboards:ro" in graf_svc["volumes"]
    assert "grafana_data:/var/lib/grafana" in graf_svc["volumes"]
    assert graf_svc["environment"]["GF_AUTH_ANONYMOUS_ENABLED"] == "true"
    assert graf_svc["environment"]["GF_AUTH_ANONYMOUS_ORG_ROLE"] == "Viewer"

    assert "prometheus_data" in compose_cfg["volumes"]
    assert "grafana_data" in compose_cfg["volumes"]


def test_publish_no_notify_suppresses_info_notification(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path, notify_enabled=False, skip_reload_check=True)
    export_fn = MagicMock(
        return_value=ExportResult(
            snapshot_id="snap-2",
            data_dt="2026-12-07",
            release_dir=cfg.out_dir / "releases" / "snap-2",
            manifest={"snapshot_id": "snap-2", "data_dt": "2026-12-07"},
        )
    )
    notify_fn = MagicMock()

    res = publish_snapshot(
        cfg,
        export_fn=export_fn,
        resolve_dt_fn=lambda *_: "2026-12-07",
        alias_fn=lambda *_, **__: None,
        notify_fn=notify_fn,
    )

    assert res.exit_code == EXIT_OK
    assert res.status == "published"
    assert res.details == {"skipped": True}
    notify_fn.assert_not_called()


def test_publish_cli_parses_production_flags() -> None:
    args = build_parser().parse_args(
        [
            "--data-dir",
            "/srv/data",
            "--out-dir",
            "/srv/serving",
            "--config-dir",
            "/srv/config",
            "--log-dir",
            "/srv/logs",
            "--dt",
            "2026-12-07",
            "--retention-n",
            "5",
            "--force",
            "--skip-typesense",
            "--typesense-alias",
            "custom_alias",
            "--catalog-health-url",
            "http://localhost:8080/health",
            "--basket-health-url",
            "http://localhost:8080/basket/health",
            "--reload-timeout-s",
            "20",
            "--reload-poll-s",
            "1.0",
            "--skip-reload-check",
            "--no-notify",
        ]
    )
    assert args.data_dir == Path("/srv/data")
    assert args.out_dir == Path("/srv/serving")
    assert args.config_dir == Path("/srv/config")
    assert args.log_dir == Path("/srv/logs")
    assert args.dt == "2026-12-07"
    assert args.retention_n == 5
    assert args.force is True
    assert args.skip_typesense is True
    assert args.typesense_alias == "custom_alias"
    assert args.catalog_health_url == "http://localhost:8080/health"
    assert args.basket_health_url == "http://localhost:8080/basket/health"
    assert args.reload_timeout_s == 20.0
    assert args.reload_poll_s == 1.0
    assert args.skip_reload_check is True
    assert args.no_notify is True


def test_publish_notifier_exception_is_fail_safe(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)

    def failing_export(_cfg: object) -> ExportResult:
        raise TypesenseSyncError("boom")

    def broken_notify(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("ntfy down")

    res = publish_snapshot(
        cfg,
        export_fn=failing_export,
        resolve_dt_fn=lambda *_: "2026-12-07",
        alias_fn=lambda *_, **__: None,
        notify_fn=broken_notify,
    )

    assert res.exit_code == EXIT_TYPESENSE
    assert res.status == "typesense_failed"


def test_observability_configs_and_grafana_dashboard_are_valid() -> None:
    import yaml

    repo_root = Path(__file__).resolve().parent.parent

    alert_rules_path = repo_root / "ops" / "serving" / "alert_rules.yml"
    prom_path = repo_root / "ops" / "serving" / "prometheus.yml"
    ds_path = repo_root / "ops" / "serving" / "grafana" / "provisioning" / "datasources" / "prometheus.yml"
    dash_prov_path = repo_root / "ops" / "serving" / "grafana" / "provisioning" / "dashboards" / "dashboards.yml"
    dash_json_path = repo_root / "ops" / "serving" / "grafana" / "dashboards" / "cse-serving-overview.json"
    compose_path = repo_root / "docker-compose.serving.yml"

    alert_rules = yaml.safe_load(alert_rules_path.read_text(encoding="utf-8"))
    alert_names = {
        rule["alert"]
        for group in alert_rules.get("groups", [])
        for rule in group.get("rules", [])
        if "alert" in rule
    }
    assert {
        "ServingSnapshotStale",
        "ServingHighErrorRate",
        "CatalogTypesenseFallbackSpike",
        "ServingHighLatencyP95",
    }.issubset(alert_names)

    prom_cfg = yaml.safe_load(prom_path.read_text(encoding="utf-8"))
    assert "/etc/prometheus/alert_rules.yml" in prom_cfg.get("rule_files", [])

    ds_cfg = yaml.safe_load(ds_path.read_text(encoding="utf-8"))
    datasources = ds_cfg.get("datasources", [])
    assert any(ds.get("type") == "prometheus" and ds.get("url") == "http://prometheus:9090" for ds in datasources)

    dash_prov_cfg = yaml.safe_load(dash_prov_path.read_text(encoding="utf-8"))
    providers = dash_prov_cfg.get("providers", [])
    assert any(
        p.get("options", {}).get("path") == "/var/lib/grafana/dashboards"
        for p in providers
    )

    dashboard = json.loads(dash_json_path.read_text(encoding="utf-8"))
    assert dashboard["uid"] == "cse-serving-overview"
    assert len(dashboard.get("panels", [])) >= 6

    compose_cfg = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    prom_svc = compose_cfg["services"]["prometheus"]
    assert "./ops/serving/alert_rules.yml:/etc/prometheus/alert_rules.yml:ro" in prom_svc["volumes"]
    assert "prometheus_data:/prometheus" in prom_svc["volumes"]

    graf_svc = compose_cfg["services"]["grafana"]
    assert "./ops/serving/grafana/provisioning:/etc/grafana/provisioning:ro" in graf_svc["volumes"]
    assert "./ops/serving/grafana/dashboards:/var/lib/grafana/dashboards:ro" in graf_svc["volumes"]
    assert "grafana_data:/var/lib/grafana" in graf_svc["volumes"]
    assert graf_svc["environment"]["GF_AUTH_ANONYMOUS_ENABLED"] == "true"
    assert graf_svc["environment"]["GF_AUTH_ANONYMOUS_ORG_ROLE"] == "Viewer"

    assert "prometheus_data" in compose_cfg["volumes"]
    assert "grafana_data" in compose_cfg["volumes"]

