from __future__ import annotations

from pathlib import Path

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
