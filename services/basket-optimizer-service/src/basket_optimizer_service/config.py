"""Environment configuration for basket-optimizer-service."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class BasketSettings:
    serving_dir: Path = Path("/srv/serving")
    snapshot_poll_seconds: float = 2.0
    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> BasketSettings:
        return cls(
            serving_dir=Path(os.environ.get("SERVING_DIR", "/srv/serving")),
            snapshot_poll_seconds=float(os.environ.get("SNAPSHOT_POLL_SECONDS", "2.0")),
            log_level=os.environ.get("LOG_LEVEL", "INFO"),
        )
