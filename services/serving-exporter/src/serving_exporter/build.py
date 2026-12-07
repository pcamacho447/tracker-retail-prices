"""CLI entrypoint for serving-exporter."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from serving_exporter.config import ExporterConfig
from serving_exporter.exporter import export_snapshot
from serving_exporter.gates import QualityGateError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export immutable SQLite & Typesense serving snapshots.")
    parser.add_argument("--data-dir", type=Path, default=Path("data"), help="Root lakehouse data directory")
    parser.add_argument("--out-dir", type=Path, default=Path("data/serving"), help="Serving output directory")
    parser.add_argument("--config-dir", type=Path, default=Path("config"), help="Config directory")
    parser.add_argument("--dt", default=None, help="Target date YYYY-MM-DD (default: latest common dt)")
    parser.add_argument("--retention-n", type=int, default=3, help="Number of releases to retain")
    parser.add_argument("--skip-typesense", action="store_true", help="Skip Typesense sync")
    parser.add_argument("--typesense-url", default=os.environ.get("TYPESENSE_URL", "http://localhost:8108"))
    parser.add_argument("--typesense-api-key", default=os.environ.get("TYPESENSE_API_KEY", ""))
    args = parser.parse_args(argv)

    cfg = ExporterConfig(
        data_dir=args.data_dir,
        out_dir=args.out_dir,
        config_dir=args.config_dir,
        dt=args.dt,
        retention_n=args.retention_n,
        skip_typesense=args.skip_typesense,
        typesense_url=args.typesense_url,
        typesense_api_key=args.typesense_api_key,
    )

    try:
        res = export_snapshot(cfg)
    except QualityGateError as exc:
        print(json.dumps({"event": "serving_export_failed", "reason": "quality_gate", "error": str(exc)}), file=sys.stderr)
        return 2
    except Exception as exc:
        print(json.dumps({"event": "serving_export_failed", "reason": "unexpected", "error": str(exc)}), file=sys.stderr)
        return 1

    print(
        json.dumps(
            {
                "event": "serving_export_ok",
                "snapshot_id": res.snapshot_id,
                "data_dt": res.data_dt,
                "release_dir": str(res.release_dir),
                "counts": res.manifest["counts"],
                "sanitization": res.manifest["sanitization"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
