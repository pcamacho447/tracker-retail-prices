#!/usr/bin/env python3
"""Run the Phase 4 local replay benchmark ladder (250 -> 5k -> 25k -> 100k SKUs)."""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pyarrow.parquet as pq

REPLAY_BIN = Path("rust-ingestor/target/release/bench_replay")
INGESTOR_BIN = Path("rust-ingestor/target/release/bench_ingestor")
INSPECT_SCRIPT = Path("scripts/inspect_bronze.py")
RUNS_DIR = Path("data/bench/runs")
RESULTS_PATH = Path("data/bench/results-2026-12-03.json")
BASE_URL = "http://127.0.0.1:18080"


def parse_time_v_rss_mb(stderr: str) -> float:
    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", stderr)
    if not m:
        return 0.0
    return int(m.group(1)) / 1024.0


def run_step(
    label: str,
    retailer: str,
    target_skus: int,
    categories: str,
    page_size: int,
    max_pages: int,
) -> dict:
    run_dir = RUNS_DIR / f"{label}_{target_skus}"
    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        "/usr/bin/time",
        "-v",
        str(INGESTOR_BIN),
        "--base-url",
        BASE_URL,
        "--retailer",
        retailer,
        "--categories",
        categories,
        "--page-size",
        str(page_size),
        "--max-pages",
        str(max_pages),
        "--output-dir",
        str(run_dir),
        "--rps",
        "10000",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    time_v_rss_mb = parse_time_v_rss_mb(proc.stderr)
    metrics = json.loads(proc.stdout)

    # Validate with inspect_bronze.py --gate
    audit_json = run_dir / "audit.json"
    gate_cmd = [
        sys.executable,
        str(INSPECT_SCRIPT),
        "--bronze-dir",
        str(run_dir),
        "--allow-truncated",
        "--output-json",
        str(audit_json),
    ]
    gate_proc = subprocess.run(gate_cmd, capture_output=True, text=True)
    if gate_proc.returncode != 0:
        raise RuntimeError(
            f"inspect_bronze failed ({gate_proc.returncode}):\nSTDOUT:\n{gate_proc.stdout}\nSTDERR:\n{gate_proc.stderr}"
        )
    audit = json.loads(audit_json.read_text(encoding="utf-8"))
    gate_inputs = audit.get("gate_inputs", {})
    assert gate_inputs.get("ean_without_source_rows", -1) == 0, gate_inputs
    assert gate_inputs.get("seed_ean_source_rows", -1) == 0, gate_inputs
    assert gate_inputs.get("availability_invalid_rows", -1) == 0, gate_inputs

    parquet_files = sorted(run_dir.rglob("*.parquet"))
    zstd_bytes = sum(p.stat().st_size for p in parquet_files)
    total_rows = sum(pq.ParquetFile(p).metadata.num_rows for p in parquet_files)

    skus = metrics["skus_recovered"]
    dur = max(metrics["total_duration_secs"], 1e-6)
    peak_ram_mb = metrics["peak_ram_mb"]
    zstd_mb = zstd_bytes / (1024 * 1024)
    kb_per_row = (zstd_bytes / 1024) / max(total_rows, 1)
    mb_per_1k = peak_ram_mb / max(total_rows / 1000.0, 1e-6)

    result = {
        "corpus": label,
        "retailer": retailer,
        "target_skus": target_skus,
        "skus_recovered": skus,
        "total_rows": total_rows,
        "duration_secs": round(dur, 3),
        "throughput_sku_s": round(skus / dur, 1),
        "vmhwm_mb": round(peak_ram_mb, 2),
        "time_v_rss_mb": round(time_v_rss_mb, 2),
        "mb_per_1k_rows": round(mb_per_1k, 2),
        "parquet_write_secs": round(metrics.get("parquet_write_secs", 0.0), 3),
        "parquet_finish_secs": round(metrics.get("parquet_finish_secs", 0.0), 3),
        "dedup_persist_secs": round(metrics.get("dedup_persist_secs", 0.0), 3),
        "zstd_mb": round(zstd_mb, 2),
        "kb_per_row": round(kb_per_row, 2),
        "flushed_row_groups": metrics.get("flushed_row_groups", 0),
        "chunks_written": metrics.get("chunks_written", 1),
        "gate_exit": 0,
    }
    print(json.dumps(result))
    return result


def main() -> None:
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    replay_proc = subprocess.Popen(
        [
            str(REPLAY_BIN),
            "--listen",
            "127.0.0.1:18080",
            "--vtex-corpus",
            "data/bench/corpus/vtex-heavy.jsonl",
            "--tottus-corpus",
            "data/bench/corpus/tottus-ssr.jsonl",
            "--vtex-query-total",
            "2500",
            "--tottus-total",
            "25000",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        time.sleep(1.5)
        if replay_proc.poll() is not None:
            err = replay_proc.stderr.read() if replay_proc.stderr is not None else ""
            raise RuntimeError(f"bench_replay exited early: {err}")

        results = []
        # vtex-heavy ladder: 250 -> 5,000 -> 25,000 -> 100,000
        vtex_rungs = [
            (250, "bench-0", 50, 5),
            (5_000, "bench-0,bench-1", 50, 50),
            (25_000, ",".join(f"bench-{i}" for i in range(10)), 50, 50),
            (100_000, ",".join(f"bench-{i}" for i in range(40)), 50, 50),
        ]
        for target, cats, ps, mp in vtex_rungs:
            results.append(run_step("vtex-heavy", "wong", target, cats, ps, mp))

        # tottus-ssr ladder: 250 -> 5,000 -> 25,000
        tottus_rungs = [
            (250, "bench-0", 48, math.ceil(250 / 48)),
            (5_000, "bench-0", 48, math.ceil(5000 / 48)),
            (25_000, "bench-0", 48, math.ceil(25000 / 48)),
        ]
        for target, cats, ps, mp in tottus_rungs:
            results.append(run_step("tottus-ssr", "tottus", target, cats, ps, mp))

        RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
        RESULTS_PATH.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        print(f"Saved {len(results)} benchmark results to {RESULTS_PATH}")
    finally:
        replay_proc.terminate()
        replay_proc.wait(timeout=5)
        if RUNS_DIR.exists():
            shutil.rmtree(RUNS_DIR)


if __name__ == "__main__":
    main()
