#!/usr/bin/env python3
"""Summarize KPIs from structured JSONL logs under data/logs/dt=YYYY-MM-DD/."""

from __future__ import annotations

import argparse
import json
import re
import statistics
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

_TRANSPORT_URL_RE = re.compile(
    r"^transport error:.*?\((https?://[^)\s]+)\)",
    re.IGNORECASE,
)


def parse_ts(ts: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp string, returning None if malformed."""
    if not isinstance(ts, str) or not ts.strip():
        return None
    try:
        dt = datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def compute_active_duration(
    events: list[tuple[datetime, str | None]],
    session_gap_s: float = 600.0,
) -> tuple[float, int]:
    """Compute active duration in seconds and session count.

    If every timestamped event has a run_id, group by run_id and sum
    (max - min) per session. Otherwise sort timestamps and split sessions
    whenever the gap between consecutive lines exceeds session_gap_s.
    """
    if not events:
        return 0.0, 0

    if all(run_id is not None for _, run_id in events):
        groups: dict[str, list[datetime]] = {}
        for ts, run_id in events:
            assert run_id is not None
            groups.setdefault(run_id, []).append(ts)
        total_s = sum((max(grp) - min(grp)).total_seconds() for grp in groups.values())
        return total_s, len(groups)

    timestamps = sorted(ts for ts, _ in events)
    sessions: list[list[datetime]] = [[timestamps[0]]]
    for ts in timestamps[1:]:
        if (ts - sessions[-1][-1]).total_seconds() > session_gap_s:
            sessions.append([ts])
        else:
            sessions[-1].append(ts)

    total_s = sum((sess[-1] - sess[0]).total_seconds() for sess in sessions)
    return total_s, len(sessions)


def normalize_reason(reason: str) -> str:
    """Normalize verbose error reasons (e.g. transport error URLs) for grouping."""
    cleaned = " ".join(reason.split())
    match = _TRANSPORT_URL_RE.match(cleaned)
    if match:
        host = urlsplit(match.group(1)).netloc
        if host:
            return f"transport error ({host})"
        return "transport error"
    return cleaned


def compute_recovery_rate(
    retries: int,
    retry_episodes: int,
    errors: int,
) -> float | None:
    """Compute retry recovery percentage.

    Uses retry_episodes (attempt == 1) when available; otherwise returns
    100.0% only when retries > 0 and errors == 0, or None when indeterminate.
    """
    if retries <= 0:
        return None
    if retry_episodes > 0:
        recovered = max(0, retry_episodes - errors)
        return (recovered / retry_episodes) * 100.0
    if errors == 0:
        return 100.0
    return None


def _extract_run_id(entry: dict[str, Any], fields: dict[str, Any]) -> str | None:
    run_id = fields.get("run_id")
    if run_id:
        return str(run_id)
    span = entry.get("span")
    if isinstance(span, dict) and span.get("run_id"):
        return str(span["run_id"])
    return None


def analyze_log_file(path: Path, session_gap_s: float = 600.0) -> dict[str, Any]:
    """Parse a JSONL log file and compute session duration, counts, and resilience KPIs."""
    events: list[tuple[datetime, str | None]] = []
    lines = 0
    warns = 0
    errors = 0
    retries = 0
    retry_episodes = 0
    backoff_ms = 0
    reasons: Counter[str] = Counter()

    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            raw = raw.strip()
            if not raw:
                continue
            try:
                entry = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict):
                continue

            lines += 1
            fields = entry.get("fields")
            if not isinstance(fields, dict):
                fields = {}

            ts = parse_ts(entry.get("timestamp"))
            if ts is not None:
                events.append((ts, _extract_run_id(entry, fields)))

            level = entry.get("level", "")
            if level == "WARN":
                warns += 1
            elif level == "ERROR":
                errors += 1

            if "backoff_ms" in fields:
                retries += 1
                try:
                    backoff_ms += int(fields["backoff_ms"])
                except (TypeError, ValueError):
                    pass
                try:
                    if int(fields.get("attempt", 0)) == 1:
                        retry_episodes += 1
                except (TypeError, ValueError):
                    pass

            if fields.get("reason"):
                reasons[normalize_reason(str(fields["reason"]))] += 1

    duration_s, runs = compute_active_duration(events, session_gap_s=session_gap_s)
    backoff_s = backoff_ms / 1000.0
    avg_backoff_s = (backoff_s / retries) if retries > 0 else 0.0
    recovery_rate = compute_recovery_rate(retries, retry_episodes, errors)

    return {
        "file": path.name,
        "runs": runs,
        "lines": lines,
        "duration_s": duration_s,
        "warns": warns,
        "errors": errors,
        "retries": retries,
        "retry_episodes": retry_episodes,
        "backoff_s": backoff_s,
        "avg_backoff_s": avg_backoff_s,
        "recovery_rate": recovery_rate,
        "reasons": reasons,
    }


def load_bronze_metrics(
    bronze_dir: Path,
    dt_str: str,
    retailer: str,
) -> dict[str, Any] | None:
    """Load non-empty bronze metrics-*.json for a given date and retailer."""
    target = bronze_dir / f"dt={dt_str}" / f"retailer={retailer}"
    if not target.is_dir():
        return None
    files = sorted(target.glob("metrics-*.json"))
    if not files:
        return None

    total_skus = 0
    total_duration_secs = 0.0
    for mf in files:
        try:
            data = json.loads(mf.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        pages = int(data.get("pages_fetched") or 0)
        skus = int(data.get("skus_recovered") or 0)
        if pages == 0 and skus == 0:
            continue
        total_skus += skus
        try:
            total_duration_secs += float(data.get("total_duration_secs") or 0.0)
        except (TypeError, ValueError):
            pass

    return {
        "skus": total_skus,
        "bronze_duration_s": total_duration_secs,
    }


def fmt_duration(seconds: float) -> str:
    mins, secs = divmod(int(round(seconds)), 60)
    hours, mins = divmod(mins, 60)
    if hours:
        return f"{hours}h {mins:02d}m {secs:02d}s"
    return f"{mins}m {secs:02d}s"


def _fmt_opt_pct(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value:.0f}%"


def _fmt_opt_int(value: int | None) -> str:
    if value is None:
        return "-"
    return str(value)


def _fmt_opt_rate(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value:.0f}"


def _analyze_date_raw(
    dt_dir: Path,
    *,
    session_gap_s: float,
    bronze_dir: Path,
    use_bronze: bool,
) -> list[dict[str, Any]]:
    dt_str = dt_dir.name.removeprefix("dt=")
    rows: list[dict[str, Any]] = []
    for lf in sorted(dt_dir.glob("*.log")):
        stats = analyze_log_file(lf, session_gap_s=session_gap_s)
        skus: int | None = None
        items_per_min: float | None = None
        bronze_present = False

        if use_bronze and lf.name.endswith("-collect.log"):
            retailer = lf.name.removesuffix("-collect.log")
            bronze = load_bronze_metrics(bronze_dir, dt_str, retailer)
            if bronze is not None:
                bronze_present = True
                skus = int(bronze["skus"])
                eff_dur = (
                    stats["duration_s"]
                    if stats["duration_s"] > 0
                    else float(bronze["bronze_duration_s"])
                )
                if eff_dur > 0:
                    items_per_min = skus / (eff_dur / 60.0)

        stats["bronze_present"] = bronze_present
        stats["skus"] = skus
        stats["items_per_min"] = items_per_min
        rows.append(stats)
    return rows


def _classify_row(
    row: dict[str, Any],
    prior_rows: list[dict[str, Any]],
) -> tuple[str, list[str]]:
    anomalies: list[str] = []
    if row["retries"] >= 20:
        anomalies.append(f"reintentos elevados ({row['retries']})")

    prior_skus = [r["skus"] for r in prior_rows if r["skus"] is not None and r["skus"] > 0]
    if prior_skus and row["skus"] is not None and row["skus"] > 0:
        med_skus = statistics.median(prior_skus)
        if row["skus"] < 0.8 * med_skus:
            anomalies.append(f"caída SKUs ({row['skus']} vs mediana {med_skus:.0f})")

    prior_durs = [r["duration_s"] for r in prior_rows if r["duration_s"] > 0]
    if prior_durs and row["duration_s"] > 0:
        med_dur = statistics.median(prior_durs)
        if row["duration_s"] > 2.0 * med_dur:
            anomalies.append(
                f"duración >2x ({fmt_duration(row['duration_s'])} vs mediana {fmt_duration(med_dur)})"
            )

    if row["errors"] > 0:
        anomalies.insert(0, f"ERR={row['errors']}")
        return "FAIL", anomalies
    if row["file"].endswith("-collect.log") and row["bronze_present"] and row["skus"] == 0:
        anomalies.insert(0, "0 SKUs en bronze")
        return "FAIL", anomalies
    if anomalies:
        return "WARN", anomalies
    return "OK", anomalies


def build_report_payload(
    *,
    logs_dir: Path,
    bronze_dir: Path = Path("data/bronze"),
    use_bronze: bool = True,
    date: str | None = None,
    all_dates: bool = False,
    last_n: int | None = None,
    session_gap_s: float = 600.0,
) -> dict[str, Any]:
    """Build structured KPI payload for selected dates and SLA trend summary."""
    dt_dirs = sorted(p for p in logs_dir.glob("dt=*") if p.is_dir())
    if not dt_dirs:
        raise FileNotFoundError(f"No dt=* directories found in {logs_dir}")

    if all_dates:
        targets = dt_dirs
    elif last_n is not None:
        targets = dt_dirs[-last_n:] if last_n > 0 else []
    elif date:
        target = logs_dir / f"dt={date}"
        if not target.exists():
            raise FileNotFoundError(f"Date directory not found: {target}")
        targets = [target]
    else:
        targets = [dt_dirs[-1]]

    # Pre-analyze targets and up to 7 prior days before the earliest target.
    earliest_idx = dt_dirs.index(targets[0])
    window_start = max(0, earliest_idx - 7)
    eval_dirs = dt_dirs[window_start:]
    raw_by_dt: dict[str, list[dict[str, Any]]] = {}
    for d in eval_dirs:
        if d in targets or dt_dirs.index(d) < dt_dirs.index(targets[-1]):
            raw_by_dt[d.name] = _analyze_date_raw(
                d,
                session_gap_s=session_gap_s,
                bronze_dir=bronze_dir,
                use_bronze=use_bronze,
            )

    dates_payload: list[dict[str, Any]] = []
    all_anomalies: list[dict[str, str]] = []
    has_fail = False

    for dt_dir in targets:
        idx = dt_dirs.index(dt_dir)
        prior_dirs = dt_dirs[max(0, idx - 7) : idx]
        rows = raw_by_dt[dt_dir.name]

        enriched_rows: list[dict[str, Any]] = []
        for row in rows:
            prior_same_file: list[dict[str, Any]] = []
            for pd in prior_dirs:
                for pr in raw_by_dt.get(pd.name, []):
                    if pr["file"] == row["file"]:
                        prior_same_file.append(pr)
            status, anomalies = _classify_row(row, prior_same_file)
            if status == "FAIL":
                has_fail = True
            if anomalies:
                all_anomalies.append(
                    {
                        "date": dt_dir.name.removeprefix("dt="),
                        "file": row["file"],
                        "status": status,
                        "detail": "; ".join(anomalies),
                    }
                )
            enriched = dict(row)
            enriched["reasons"] = dict(row["reasons"])
            enriched["top_reasons"] = [
                {"reason": k, "count": v} for k, v in row["reasons"].most_common(3)
            ]
            enriched["status"] = status
            enriched["anomalies"] = anomalies
            enriched_rows.append(enriched)

        total_dur = sum(r["duration_s"] for r in enriched_rows)
        total_err = sum(r["errors"] for r in enriched_rows)
        total_ret = sum(r["retries"] for r in enriched_rows)
        total_ep = sum(r["retry_episodes"] for r in enriched_rows)
        total_bkoff = sum(r["backoff_s"] for r in enriched_rows)
        skus_vals = [r["skus"] for r in enriched_rows if r["skus"] is not None]
        total_skus = sum(skus_vals) if skus_vals else None
        total_rate = (total_skus / (total_dur / 60.0)) if (total_skus is not None and total_dur > 0) else None
        date_status = (
            "FAIL"
            if any(r["status"] == "FAIL" for r in enriched_rows)
            else ("WARN" if any(r["status"] == "WARN" for r in enriched_rows) else "OK")
        )
        collect_count = sum(1 for r in enriched_rows if r["file"].endswith("-collect.log"))

        dates_payload.append(
            {
                "date": dt_dir.name.removeprefix("dt="),
                "rows": enriched_rows,
                "totals": {
                    "duration_s": total_dur,
                    "errors": total_err,
                    "retries": total_ret,
                    "retry_episodes": total_ep,
                    "backoff_s": total_bkoff,
                    "avg_backoff_s": (total_bkoff / total_ret) if total_ret > 0 else 0.0,
                    "recovery_rate": compute_recovery_rate(total_ret, total_ep, total_err),
                    "skus": total_skus,
                    "items_per_min": total_rate,
                    "status": date_status,
                    "collect_count": collect_count,
                },
            }
        )

    days_analyzed = len(dates_payload)
    days_zero_err = sum(1 for d in dates_payload if d["totals"]["errors"] == 0)
    max_collect = max((d["totals"]["collect_count"] for d in dates_payload), default=0)
    full_day_durs = [
        d["totals"]["duration_s"]
        for d in dates_payload
        if d["totals"]["collect_count"] == max_collect and d["totals"]["duration_s"] > 0
    ]
    median_dur_s = statistics.median(full_day_durs) if full_day_durs else 0.0
    sum_ret = sum(d["totals"]["retries"] for d in dates_payload)
    sum_ep = sum(d["totals"]["retry_episodes"] for d in dates_payload)
    sum_err = sum(d["totals"]["errors"] for d in dates_payload)
    sum_bkoff = sum(d["totals"]["backoff_s"] for d in dates_payload)

    summary = {
        "days_analyzed": days_analyzed,
        "days_zero_err": days_zero_err,
        "sla_pct": (days_zero_err / days_analyzed * 100.0) if days_analyzed else 0.0,
        "median_daily_duration_s": median_dur_s,
        "total_retries": sum_ret,
        "avg_backoff_s": (sum_bkoff / sum_ret) if sum_ret > 0 else 0.0,
        "global_recovery_rate": compute_recovery_rate(sum_ret, sum_ep, sum_err),
        "anomalies": all_anomalies,
    }

    return {
        "has_fail": has_fail,
        "dates": dates_payload,
        "summary": summary,
    }


def _render_table(payload: dict[str, Any]) -> str:
    lines: list[str] = []
    for day in payload["dates"]:
        lines.append(f"\n=== dt={day['date']} ===")
        rows = day["rows"]
        if not rows:
            lines.append(f"dt={day['date']}: (no .log files)")
            continue
        header = (
            f"{'Log':<24} {'Runs':>4} {'Duration':>10} {'Lines':>7} "
            f"{'WARN':>5} {'ERR':>4} {'Retries':>7} {'AvgBkoff':>8} "
            f"{'Recov':>6} {'SKUs':>7} {'Rate':>6}  {'Status':<6}  Top Reasons"
        )
        lines.append(header)
        lines.append("-" * len(header))

        for r in rows:
            top_reasons = ", ".join(f"{t['reason']}:{t['count']}" for t in r["top_reasons"])
            avg_bk = f"{r['avg_backoff_s']:.1f}s" if r["retries"] > 0 else "-"
            lines.append(
                f"{r['file']:<24} {r['runs']:>4} {fmt_duration(r['duration_s']):>10} "
                f"{r['lines']:>7} {r['warns']:>5} {r['errors']:>4} "
                f"{r['retries']:>7} {avg_bk:>8} "
                f"{_fmt_opt_pct(r['recovery_rate']):>6} {_fmt_opt_int(r['skus']):>7} "
                f"{_fmt_opt_rate(r['items_per_min']):>6}  {r['status']:<6}  {top_reasons}"
            )

        tot = day["totals"]
        tot_bk = f"{tot['avg_backoff_s']:.1f}s" if tot["retries"] > 0 else "-"
        lines.append("-" * len(header))
        lines.append(
            f"{'TOTAL':<24} {'':>4} {fmt_duration(tot['duration_s']):>10} "
            f"{'':>7} {'':>5} {tot['errors']:>4} "
            f"{tot['retries']:>7} {tot_bk:>8} "
            f"{_fmt_opt_pct(tot['recovery_rate']):>6} {_fmt_opt_int(tot['skus']):>7} "
            f"{_fmt_opt_rate(tot['items_per_min']):>6}  {tot['status']:<6}"
        )

    if len(payload["dates"]) >= 2:
        s = payload["summary"]
        lines.append("\n=== SLA & Trend Summary ===")
        lines.append(
            f"Days: {s['days_analyzed']} | 0-ERR SLA: {s['days_zero_err']}/{s['days_analyzed']} "
            f"({s['sla_pct']:.1f}%) | Median daily duration: {fmt_duration(s['median_daily_duration_s'])}"
        )
        lines.append(
            f"Retries: {s['total_retries']} | Avg backoff: {s['avg_backoff_s']:.1f}s | "
            f"Global recovery: {_fmt_opt_pct(s['global_recovery_rate'])}"
        )
        if s["anomalies"]:
            lines.append("Anomalies:")
            for a in s["anomalies"]:
                lines.append(f"  - dt={a['date']} {a['file']} [{a['status']}]: {a['detail']}")
        else:
            lines.append("Anomalies: none")

    return "\n".join(lines)


def _render_markdown(payload: dict[str, Any]) -> str:
    lines: list[str] = []
    for day in payload["dates"]:
        lines.append(f"### dt={day['date']}")
        lines.append(
            "| Log | Runs | Duration | Lines | WARN | ERR | Retries | AvgBkoff | Recov | SKUs | Rate | Status | Top Reasons |"
        )
        lines.append(
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |"
        )
        for r in day["rows"]:
            top_reasons = ", ".join(f"{t['reason']}:{t['count']}" for t in r["top_reasons"])
            avg_bk = f"{r['avg_backoff_s']:.1f}s" if r["retries"] > 0 else "-"
            lines.append(
                f"| {r['file']} | {r['runs']} | {fmt_duration(r['duration_s'])} | {r['lines']} | "
                f"{r['warns']} | {r['errors']} | {r['retries']} | {avg_bk} | "
                f"{_fmt_opt_pct(r['recovery_rate'])} | {_fmt_opt_int(r['skus'])} | "
                f"{_fmt_opt_rate(r['items_per_min'])} | {r['status']} | {top_reasons} |"
            )
        tot = day["totals"]
        tot_bk = f"{tot['avg_backoff_s']:.1f}s" if tot["retries"] > 0 else "-"
        lines.append(
            f"| **TOTAL** | | **{fmt_duration(tot['duration_s'])}** | | | **{tot['errors']}** | "
            f"**{tot['retries']}** | **{tot_bk}** | **{_fmt_opt_pct(tot['recovery_rate'])}** | "
            f"**{_fmt_opt_int(tot['skus'])}** | **{_fmt_opt_rate(tot['items_per_min'])}** | **{tot['status']}** | |"
        )
        lines.append("")

    if len(payload["dates"]) >= 2:
        s = payload["summary"]
        lines.append("### SLA & Trend Summary")
        lines.append(
            f"- **Days analyzed**: {s['days_analyzed']} ({s['days_zero_err']} with 0 ERR, {s['sla_pct']:.1f}% SLA)"
        )
        lines.append(f"- **Median daily duration**: {fmt_duration(s['median_daily_duration_s'])}")
        lines.append(
            f"- **Retries**: {s['total_retries']} (avg backoff {s['avg_backoff_s']:.1f}s, "
            f"global recovery {_fmt_opt_pct(s['global_recovery_rate'])})"
        )
        if s["anomalies"]:
            lines.append("- **Anomalies**:")
            for a in s["anomalies"]:
                lines.append(f"  - `dt={a['date']}` `{a['file']}` **{a['status']}**: {a['detail']}")

    return "\n".join(lines).rstrip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Summarize daily_run JSONL log KPIs.")
    parser.add_argument("--logs-dir", type=Path, default=Path("data/logs"))
    parser.add_argument("--bronze-dir", type=Path, default=Path("data/bronze"))
    parser.add_argument("--no-bronze", action="store_true", help="Disable Bronze metrics enrichment")
    parser.add_argument("--date", help="Specific date YYYY-MM-DD (default: latest)")
    parser.add_argument("--all", action="store_true", help="Show all available dates")
    parser.add_argument("--last", type=int, default=None, help="Show last N available dates")
    parser.add_argument(
        "--session-gap-s",
        type=float,
        default=600.0,
        help="Gap in seconds to split sessions when run_id is absent (default: 600.0)",
    )
    parser.add_argument(
        "--format",
        choices=("table", "markdown", "json"),
        default="table",
        help="Output format (default: table)",
    )
    parser.add_argument(
        "--fail-on-error",
        action="store_true",
        help="Exit with code 2 if any evaluated date has FAIL status",
    )
    args = parser.parse_args(argv)

    if not args.logs_dir.exists():
        print(f"Logs directory not found: {args.logs_dir}")
        return 1

    try:
        payload = build_report_payload(
            logs_dir=args.logs_dir,
            bronze_dir=args.bronze_dir,
            use_bronze=not args.no_bronze,
            date=args.date,
            all_dates=args.all,
            last_n=args.last,
            session_gap_s=args.session_gap_s,
        )
    except FileNotFoundError as exc:
        print(str(exc))
        return 1

    if args.format == "json":
        print(json.dumps(payload, indent=2))
    elif args.format == "markdown":
        print(_render_markdown(payload))
    else:
        print(_render_table(payload))

    if args.fail_on_error and payload["has_fail"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
