from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import log_kpis  # noqa: E402


def _write_jsonl(path: Path, entries: list[dict | str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [e if isinstance(e, str) else json.dumps(e) for e in entries]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_metrics(
    bronze_dir: Path,
    dt: str,
    retailer: str,
    name: str,
    *,
    skus: int,
    pages: int,
    duration_secs: float = 100.0,
) -> None:
    target = bronze_dir / f"dt={dt}" / f"retailer={retailer}" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "retailer": retailer,
        "business_date": dt,
        "status": "success",
        "products_recovered": skus,
        "skus_recovered": skus,
        "pages_fetched": pages,
        "total_duration_secs": duration_secs,
    }
    target.write_text(json.dumps(payload), encoding="utf-8")


def test_compute_active_duration_single_vs_multi_session(tmp_path: Path) -> None:
    log_path = tmp_path / "metro-collect.log"
    # 3 sessions separated by > 600s, each lasting 10m (600s) -> total 30m (1800s)
    entries = [
        {"timestamp": "2026-11-30T10:00:00Z", "level": "INFO", "fields": {"message": "s1 start"}},
        {"timestamp": "2026-11-30T10:10:00Z", "level": "INFO", "fields": {"message": "s1 end"}},
        {"timestamp": "2026-11-30T15:00:00Z", "level": "INFO", "fields": {"message": "s2 start"}},
        {"timestamp": "2026-11-30T15:10:00Z", "level": "INFO", "fields": {"message": "s2 end"}},
        {"timestamp": "2026-11-30T22:00:00Z", "level": "INFO", "fields": {"message": "s3 start"}},
        {"timestamp": "2026-11-30T22:10:00Z", "level": "INFO", "fields": {"message": "s3 end"}},
        {"timestamp": "not-a-timestamp", "level": "INFO", "fields": {"message": "bad ts"}},
        "not json at all",
    ]
    _write_jsonl(log_path, entries)

    stats = log_kpis.analyze_log_file(log_path, session_gap_s=600.0)
    assert stats["runs"] == 3
    assert stats["duration_s"] == pytest.approx(1800.0)
    assert stats["lines"] == 7


def test_compute_active_duration_with_run_id_grouping(tmp_path: Path) -> None:
    log_path = tmp_path / "wong-collect.log"
    # Two interleaved or close runs distinguished by run_id (in fields and span)
    entries = [
        {"timestamp": "2026-11-30T10:00:00Z", "level": "INFO", "fields": {"run_id": "r1"}},
        {"timestamp": "2026-11-30T10:05:00Z", "level": "INFO", "span": {"run_id": "r2"}},
        {"timestamp": "2026-11-30T10:12:00Z", "level": "INFO", "fields": {"run_id": "r1"}},
        {"timestamp": "2026-11-30T10:15:00Z", "level": "INFO", "span": {"run_id": "r2"}},
    ]
    _write_jsonl(log_path, entries)

    stats = log_kpis.analyze_log_file(log_path, session_gap_s=600.0)
    assert stats["runs"] == 2
    # r1: 12m (720s), r2: 10m (600s) -> 1320s
    assert stats["duration_s"] == pytest.approx(1320.0)


def test_normalize_reason_and_episode_recovery_rate(tmp_path: Path) -> None:
    log_path = tmp_path / "plazavea-collect.log"
    # 4 episodes (attempt == 1), 12 retries total, 4 errors -> 0% recovery
    entries = []
    for i in range(4):
        url = f"https://www.plazavea.com.pe/api/catalog_system/pub/products/search?fq=C:/{i}/&_from=0"
        for attempt, backoff in [(1, 500), (2, 1000), (3, 2000)]:
            entries.append(
                {
                    "timestamp": f"2026-11-25T10:0{i}:0{attempt}Z",
                    "level": "WARN",
                    "fields": {
                        "attempt": attempt,
                        "backoff_ms": backoff,
                        "reason": f"transport error: error sending request for url ({url})",
                    },
                }
            )
        entries.append(
            {
                "timestamp": f"2026-11-25T10:0{i}:10Z",
                "level": "ERROR",
                "fields": {"message": "exhausted retries"},
            }
        )
    _write_jsonl(log_path, entries)

    stats = log_kpis.analyze_log_file(log_path)
    assert stats["retries"] == 12
    assert stats["retry_episodes"] == 4
    assert stats["errors"] == 4
    assert stats["avg_backoff_s"] == pytest.approx((14000 / 1000.0) / 12)
    assert stats["recovery_rate"] == pytest.approx(0.0)
    assert stats["reasons"]["transport error (www.plazavea.com.pe)"] == 12


def test_recovery_rate_without_attempt_field(tmp_path: Path) -> None:
    ok_log = tmp_path / "a-collect.log"
    _write_jsonl(
        ok_log,
        [
            {"timestamp": "2026-11-25T10:00:00Z", "level": "WARN", "fields": {"backoff_ms": 1000}},
        ],
    )
    assert log_kpis.analyze_log_file(ok_log)["recovery_rate"] == pytest.approx(100.0)

    err_log = tmp_path / "b-collect.log"
    _write_jsonl(
        err_log,
        [
            {"timestamp": "2026-11-25T10:00:00Z", "level": "WARN", "fields": {"backoff_ms": 1000}},
            {"timestamp": "2026-11-25T10:00:05Z", "level": "ERROR", "fields": {}},
        ],
    )
    assert log_kpis.analyze_log_file(err_log)["recovery_rate"] is None


def test_bronze_enrichment_ignores_empty_resume_and_degrades_gracefully(tmp_path: Path) -> None:
    logs_dir = tmp_path / "logs"
    bronze_dir = tmp_path / "bronze"

    _write_jsonl(
        logs_dir / "dt=2026-11-30" / "wong-collect.log",
        [
            {"timestamp": "2026-11-30T10:00:00Z", "level": "INFO", "fields": {}},
            {"timestamp": "2026-11-30T10:05:00Z", "level": "INFO", "fields": {}},
        ],
    )
    _write_jsonl(
        logs_dir / "dt=2026-11-30" / "metro-collect.log",
        [
            {"timestamp": "2026-11-30T10:00:00Z", "level": "INFO", "fields": {}},
        ],
    )

    # Wong: 1 real part (1000 skus) + 1 empty resume part (0 pages, 0 skus)
    _write_metrics(bronze_dir, "2026-11-30", "wong", "metrics-1.json", skus=1000, pages=20, duration_secs=300.0)
    _write_metrics(bronze_dir, "2026-11-30", "wong", "metrics-2.json", skus=0, pages=0, duration_secs=0.1)

    # Metro: single log line -> duration_s == 0.0, fallback to bronze total_duration_secs (120s -> 2m)
    _write_metrics(bronze_dir, "2026-11-30", "metro", "metrics-1.json", skus=600, pages=12, duration_secs=120.0)

    payload = log_kpis.build_report_payload(
        logs_dir=logs_dir,
        bronze_dir=bronze_dir,
        use_bronze=True,
        date="2026-11-30",
    )
    rows = {r["file"]: r for r in payload["dates"][0]["rows"]}
    assert rows["wong-collect.log"]["skus"] == 1000
    assert rows["wong-collect.log"]["items_per_min"] == pytest.approx(200.0)
    assert rows["metro-collect.log"]["skus"] == 600
    assert rows["metro-collect.log"]["items_per_min"] == pytest.approx(300.0)

    # Degrade cleanly with --no-bronze
    payload_no_bronze = log_kpis.build_report_payload(
        logs_dir=logs_dir,
        bronze_dir=bronze_dir,
        use_bronze=False,
        date="2026-11-30",
    )
    rows_nb = {r["file"]: r for r in payload_no_bronze["dates"][0]["rows"]}
    assert rows_nb["wong-collect.log"]["skus"] is None
    assert rows_nb["wong-collect.log"]["items_per_min"] is None


def test_anomaly_detection_uses_7_prior_days_even_with_date_filter(tmp_path: Path) -> None:
    logs_dir = tmp_path / "logs"
    bronze_dir = tmp_path / "bronze"

    # 3 baseline days: ~100s duration, 1000 SKUs
    for day in ["2026-11-27", "2026-11-28", "2026-11-29"]:
        _write_jsonl(
            logs_dir / f"dt={day}" / "tottus-collect.log",
            [
                {"timestamp": f"{day}T10:00:00Z", "level": "INFO", "fields": {}},
                {"timestamp": f"{day}T10:01:40Z", "level": "INFO", "fields": {}},
            ],
        )
        _write_metrics(bronze_dir, day, "tottus", "metrics-1.json", skus=1000, pages=20, duration_secs=100.0)

    # Target day: duration 250s (>2x) and SKUs 700 (>20% drop)
    _write_jsonl(
        logs_dir / "dt=2026-11-30" / "tottus-collect.log",
        [
            {"timestamp": "2026-11-30T10:00:00Z", "level": "INFO", "fields": {}},
            {"timestamp": "2026-11-30T10:04:10Z", "level": "INFO", "fields": {}},
        ],
    )
    _write_metrics(bronze_dir, "2026-11-30", "tottus", "metrics-1.json", skus=700, pages=14, duration_secs=250.0)

    payload = log_kpis.build_report_payload(
        logs_dir=logs_dir,
        bronze_dir=bronze_dir,
        use_bronze=True,
        date="2026-11-30",
    )
    row = payload["dates"][0]["rows"][0]
    assert row["status"] == "WARN"
    assert any("SKU" in a for a in row["anomalies"])
    assert any("duración" in a.lower() or "duration" in a.lower() for a in row["anomalies"])


def test_output_formats_and_fail_on_error_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    logs_dir = tmp_path / "logs"
    bronze_dir = tmp_path / "bronze"

    _write_jsonl(
        logs_dir / "dt=2026-11-29" / "wong-collect.log",
        [
            {"timestamp": "2026-11-29T10:00:00Z", "level": "INFO", "fields": {}},
            {"timestamp": "2026-11-29T10:02:00Z", "level": "INFO", "fields": {}},
        ],
    )
    _write_jsonl(
        logs_dir / "dt=2026-11-30" / "wong-collect.log",
        [
            {"timestamp": "2026-11-30T10:00:00Z", "level": "ERROR", "fields": {"message": "boom"}},
        ],
    )

    # Table with --last 2 includes SLA & Trend Summary and returns 2 with --fail-on-error
    rc = log_kpis.main(
        [
            "--logs-dir",
            str(logs_dir),
            "--bronze-dir",
            str(bronze_dir),
            "--last",
            "2",
            "--format",
            "table",
            "--fail-on-error",
        ]
    )
    assert rc == 2
    out_table = capsys.readouterr().out
    assert "=== dt=2026-11-29 ===" in out_table
    assert "=== SLA & Trend Summary ===" in out_table

    # Markdown format
    rc_md = log_kpis.main(
        [
            "--logs-dir",
            str(logs_dir),
            "--bronze-dir",
            str(bronze_dir),
            "--date",
            "2026-11-29",
            "--format",
            "markdown",
            "--fail-on-error",
        ]
    )
    assert rc_md == 0
    out_md = capsys.readouterr().out
    assert "| Log | Runs |" in out_md

    # JSON format
    rc_json = log_kpis.main(
        [
            "--logs-dir",
            str(logs_dir),
            "--bronze-dir",
            str(bronze_dir),
            "--all",
            "--format",
            "json",
        ]
    )
    assert rc_json == 0
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["summary"]["days_analyzed"] == 2
    assert parsed["summary"]["days_zero_err"] == 1
