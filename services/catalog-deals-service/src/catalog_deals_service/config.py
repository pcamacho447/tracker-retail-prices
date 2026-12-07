"""Environment configuration for catalog-deals-service."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class CatalogSettings:
    serving_dir: Path = Path("/srv/serving")
    typesense_url: str = "http://typesense:8108"
    typesense_api_key: str = ""
    typesense_alias: str = "trade_items_current"
    typesense_timeout_sec: float = 1.5
    snapshot_poll_seconds: float = 2.0
    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> CatalogSettings:
        return cls(
            serving_dir=Path(os.environ.get("SERVING_DIR", "/srv/serving")),
            typesense_url=os.environ.get("TYPESENSE_URL", "http://typesense:8108"),
            typesense_api_key=os.environ.get("TYPESENSE_API_KEY", ""),
            typesense_alias=os.environ.get("TYPESENSE_ALIAS", "trade_items_current"),
            typesense_timeout_sec=float(os.environ.get("TYPESENSE_TIMEOUT_SEC", "1.5")),
            snapshot_poll_seconds=float(os.environ.get("SNAPSHOT_POLL_SECONDS", "2.0")),
            log_level=os.environ.get("LOG_LEVEL", "INFO"),
        )
