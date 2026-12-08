"""Pure-Python configuration and DuckDB path resolution for 7-day price-drop ML."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class Regime(StrEnum):
    """Temporal validation regime determined by available history length."""

    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    BOOTSTRAP = "BOOTSTRAP"
    WALK_FORWARD_READY = "WALK_FORWARD_READY"


FORBIDDEN_SOURCES: tuple[str, ...] = ("campana_bf_resumen", "productos.last_seen")


@dataclass(frozen=True)
class PriceDropConfig:
    """Configuration for dataset extraction, temporal splits, simulator, and models."""

    horizon_days: int = 7
    drop_threshold: float = 0.10
    max_valid_drop_pct: float = 0.85
    min_retailer_window_days: int = 3
    price_basis: str = "selling_price"
    stockout_penalty: float = 0.10
    c_wait: float = 0.0
    c_wait_sensitivity: tuple[float, ...] = (0.0, 0.005, 0.01)
    min_bootstrap_days: int = 9
    min_wf_days: int = 30
    min_wf_folds: int = 3
    val_window_days: int = 3
    nn_seq_len: int = 14
    max_nn_rows: int = 50000
    nn_epochs: int = 8
    shap_sample: int = 2000
    seed: int = 42
    duckdb_memory_limit: str = "4GB"


def resolve_duckdb_path(
    cli_path: str | None = None,
    repo_root: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> Path:
    """Resolve DuckDB path with precedence: CLI arg > RETAIL_DUCKDB_PATH > <repo>/data/historial.duckdb."""
    if cli_path:
        return Path(cli_path).expanduser()
    env_map = os.environ if env is None else env
    env_path = env_map.get("RETAIL_DUCKDB_PATH")
    if env_path:
        return Path(env_path).expanduser()
    base = Path(__file__).resolve().parents[3] if repo_root is None else Path(repo_root)
    return base / "data" / "historial.duckdb"
