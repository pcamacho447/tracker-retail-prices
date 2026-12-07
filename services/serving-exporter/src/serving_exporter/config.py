"""Configuration dataclasses for serving-exporter."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class QualityGateConfig:
    required_retailers: tuple[str, ...] = ("plazavea", "metro", "wong", "tottus")
    min_offers_per_retailer: dict[str, int] = field(
        default_factory=lambda: {
            "plazavea": 8500,
            "metro": 10500,
            "wong": 14000,
            "tottus": 4500,
        }
    )
    min_trade_items: int = 28000
    min_comparable_2plus: int = 7500
    max_dod_drop_rate: float = 0.15
    min_image_coverage: float = 0.98
    max_sanitized_rate: float = 0.05
    min_sanitized_sample: int = 20
    min_history_rle_events: int = 50000


@dataclass(frozen=True)
class ExporterConfig:
    data_dir: Path
    out_dir: Path
    config_dir: Path = Path("config")
    dt: str | None = None
    retention_n: int = 3
    skip_typesense: bool = True
    typesense_url: str = "http://localhost:8108"
    typesense_api_key: str = ""
    gates: QualityGateConfig = field(default_factory=QualityGateConfig)
