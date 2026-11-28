from __future__ import annotations

import os
from pathlib import Path
import sys
import time

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching.db import rotate_backups
from scripts.matching.identidad import main as identidad_main


def test_rotate_backups_keeps_latest_four_dumps_and_sha256(tmp_path: Path) -> None:
    for i in range(1, 7):
        dump = tmp_path / f"retail_intel_2026-11-0{i}.dump"
        sha = tmp_path / f"retail_intel_2026-11-0{i}.dump.sha256"
        dump.write_bytes(b"dump")
        sha.write_text("abc\n", encoding="utf-8")
        # Assign deterministic mtimes
        ts = 1_700_000_000 + i * 100
        os.utime(dump, (ts, ts))
        os.utime(sha, (ts, ts))

    deleted = rotate_backups(tmp_path, keep=4)
    remaining = sorted(p.name for p in tmp_path.glob("retail_intel_*.dump"))
    assert len(remaining) == 4
    assert remaining == [
        "retail_intel_2026-11-03.dump",
        "retail_intel_2026-11-04.dump",
        "retail_intel_2026-11-05.dump",
        "retail_intel_2026-11-06.dump",
    ]
    assert not (tmp_path / "retail_intel_2026-11-01.dump").exists()
    assert not (tmp_path / "retail_intel_2026-11-01.dump.sha256").exists()
    assert not (tmp_path / "retail_intel_2026-11-02.dump.sha256").exists()
    assert len(deleted) == 2


def test_identidad_backup_if_configured_skips_when_pgdatabase_unset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("PGDATABASE", raising=False)
    rc = identidad_main(["--repo", str(tmp_path), "--backup", "--if-configured"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "omitido" in out.lower() or "skipped" in out.lower()
