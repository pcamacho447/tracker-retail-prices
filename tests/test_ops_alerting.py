from __future__ import annotations

from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent


def test_systemd_services_wire_on_failure_and_env_file() -> None:
    for unit_name in (
        "retail-intel-daily.service",
        "retail-intel-serving-export.service",
        "retail-intel-weekly.service",
    ):
        unit_path = ROOT_DIR / "ops" / "systemd" / unit_name
        text = unit_path.read_text(encoding="utf-8")
        assert "OnFailure=retail-intel-fail-notify@%n.service" in text, f"Falta OnFailure en {unit_name}"
        assert "EnvironmentFile=-%h/.config/retail-intel-pe/env" in text, f"Falta EnvironmentFile en {unit_name}"


def test_systemd_fail_notify_template_unit_is_safe() -> None:
    unit_path = ROOT_DIR / "ops" / "systemd" / "retail-intel-fail-notify@.service"
    assert unit_path.exists(), f"Falta {unit_path}"
    text = unit_path.read_text(encoding="utf-8")
    for expected in (
        "Type=oneshot",
        "EnvironmentFile=-%h/.config/retail-intel-pe/env",
        "WorkingDirectory=%h/projects/tracker_retail_prices",
        "ExecStart=/usr/bin/python3 -m scripts.notificador unit-failure %i",
    ):
        assert expected in text, f"Falta '{expected}' en retail-intel-fail-notify@.service"

    assert "OnFailure=" not in text, "La unidad de notificación no debe tener OnFailure= para evitar recursión"
    assert "[Install]" not in text
    assert "WantedBy=" not in text


def test_makefile_install_timer_includes_fail_notify_template() -> None:
    makefile = (ROOT_DIR / "Makefile").read_text(encoding="utf-8")
    install_block = makefile.split("install-timer:", 1)[1].split("\n\n", 1)[0]
    assert (
        "install -D -m644 ops/systemd/retail-intel-fail-notify@.service "
        "$(HOME)/.config/systemd/user/retail-intel-fail-notify@.service"
    ) in install_block
    assert "systemctl --user daemon-reload" in install_block
    assert "enable" not in install_block


def test_prometheus_and_alertmanager_yaml_wiring() -> None:
    yaml = pytest.importorskip("yaml")

    prom_cfg = yaml.safe_load((ROOT_DIR / "ops" / "serving" / "prometheus.yml").read_text(encoding="utf-8"))
    assert "/etc/prometheus/alert_rules.yml" in prom_cfg.get("rule_files", [])
    alerting_cfgs = prom_cfg.get("alerting", {}).get("alertmanagers", [])
    targets = [
        target
        for am in alerting_cfgs
        for sc in am.get("static_configs", [])
        for target in sc.get("targets", [])
    ]
    assert "alertmanager:9093" in targets

    am_path = ROOT_DIR / "ops" / "serving" / "alertmanager.yml"
    assert am_path.exists(), f"Falta {am_path}"
    am_text = am_path.read_text(encoding="utf-8")
    assert "ntfy.sh" not in am_text
    assert "api.telegram.org" not in am_text

    am_cfg = yaml.safe_load(am_text)
    assert am_cfg["route"]["receiver"] == "retail-alert-bridge"
    receivers = {r["name"]: r for r in am_cfg.get("receivers", [])}
    webhooks = receivers["retail-alert-bridge"].get("webhook_configs", [])
    assert any(
        w.get("url") == "http://alert-bridge:9095/alertmanager" and w.get("send_resolved") is True
        for w in webhooks
    )
    inhibit = am_cfg.get("inhibit_rules", [])
    assert any("job" in rule.get("equal", []) for rule in inhibit)


def test_compose_obs_profile_alertmanager_and_bridge_have_no_secrets() -> None:
    yaml = pytest.importorskip("yaml")

    compose_path = ROOT_DIR / "docker-compose.serving.yml"
    compose_cfg = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    services = compose_cfg["services"]

    am_svc = services["alertmanager"]
    assert am_svc["image"] == "prom/alertmanager:v0.35.1"
    assert am_svc["profiles"] == ["obs"]
    assert "127.0.0.1:9093:9093" in am_svc["ports"]
    assert "./ops/serving/alertmanager.yml:/etc/alertmanager/alertmanager.yml:ro" in am_svc["volumes"]
    assert "alertmanager_data" in compose_cfg["volumes"]

    bridge_svc = services["alert-bridge"]
    assert bridge_svc["image"] == "python:3.12-slim"
    assert bridge_svc["profiles"] == ["obs"]
    assert "ports" not in bridge_svc
    assert "env_file" not in bridge_svc
    assert "./scripts:/app/scripts:ro" in bridge_svc["volumes"]

    env = bridge_svc["environment"]
    for key in ("RETAIL_NOTIFY_NTFY_URL", "RETAIL_NOTIFY_TELEGRAM_TOKEN", "RETAIL_NOTIFY_TELEGRAM_CHAT_ID"):
        assert env[key] == f"${{{key}:-}}"


def test_makefile_obs_targets_and_serving_mypy() -> None:
    makefile = (ROOT_DIR / "Makefile").read_text(encoding="utf-8")

    assert "serving-obs-validate" in makefile
    validate_block = makefile.split("serving-obs-validate:", 1)[1].split("\n\n", 1)[0]
    assert "promtool" in validate_block
    assert "amtool" in validate_block

    obs_up_block = makefile.split("serving-obs-up:", 1)[1].split("\n\n", 1)[0]
    assert ".config/retail-intel-pe/env" in obs_up_block
    assert "docker compose -f docker-compose.serving.yml --profile obs up -d" in obs_up_block

    serving_up_block = makefile.split("serving-up:", 1)[1].split("\n\n", 1)[0]
    assert ".config/retail-intel-pe/env" in serving_up_block

    obs_down_block = makefile.split("serving-obs-down:", 1)[1].split("\n\n", 1)[0]
    assert "docker compose -f docker-compose.serving.yml --profile obs stop grafana prometheus alertmanager alert-bridge" in obs_down_block

    verify_block = makefile.split("verify-serving:", 1)[1].split("\n\n", 1)[0]
    for token in (
        "tests/test_notificador.py",
        "tests/test_alert_bridge.py",
        "tests/test_ops_alerting.py",
        "mypy packages/ services/",
    ):
        assert token in verify_block, f"Falta '{token}' en verify-serving"


def test_ci_workflow_yaml_contains_all_expected_jobs() -> None:
    yaml = pytest.importorskip("yaml")

    ci_cfg = yaml.safe_load((ROOT_DIR / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    jobs = set(ci_cfg.get("jobs", {}).keys())
    assert {"lint-py", "pytest", "pg-integration", "rust", "serving", "web"}.issubset(jobs)


def test_account_compose_persists_database_without_publishing_account_port() -> None:
    yaml = pytest.importorskip("yaml")

    compose = yaml.safe_load((ROOT_DIR / "docker-compose.serving.yml").read_text(encoding="utf-8"))
    services = compose["services"]
    account = services["user-account-service"]
    assert "ports" not in account
    assert "user_data:/data" in account["volumes"]
    assert "user_data" in compose["volumes"]
    assert account["environment"]["ACCOUNT_DB_PATH"] == "/data/accounts.sqlite"
    assert account["environment"]["JWT_SECRET"] == "${JWT_SECRET:-}"
    assert account["environment"]["COOKIE_SECURE"] == "${COOKIE_SECURE:-true}"
    for service in ("nginx", "prometheus"):
        assert services[service]["depends_on"]["user-account-service"]["condition"] == "service_healthy"


def test_nginx_account_routes_disable_cache_and_throttle_credentials() -> None:
    nginx = (ROOT_DIR / "ops/serving/nginx.conf").read_text(encoding="utf-8")
    public_proxy = nginx.index("location ^~ /api/v1/ {")
    for location in ("= /api/v1/account/health", "^~ /api/v1/auth/", "^~ /api/v1/account/"):
        declaration = f"location {location} {{"
        assert nginx.index(declaration) < public_proxy
        block = nginx.split(declaration, 1)[1].split("}", 1)[0]
        assert "proxy_cache off;" in block
        assert 'add_header Cache-Control "no-store, private" always;' in block
        assert "proxy_pass http://account_api;" in block
    assert "/api/v1/auth/login" in nginx and "/api/v1/auth/register" in nginx
    assert "zone=auth_limit:10m rate=2r/s;" in nginx
    assert "limit_req zone=auth_limit" in nginx
