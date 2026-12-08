"""Immutable read-only SQLite snapshot manager for basket.sqlite."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3
import threading
import time


def _parse_utc_epoch(raw: object) -> float | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.timestamp()
    except ValueError:
        return None


class SnapshotUnavailableError(RuntimeError):
    """Raised when no valid serving snapshot is available."""


@dataclass(frozen=True)
class BasketSnapshotState:
    snapshot_id: str
    data_dt: str
    release_dir: Path
    basket_uri: str
    items_count: int
    generated_at_epoch: float | None = None


class BasketSnapshotManager:
    """Manages immutable RO SQLite connections to basket.sqlite with hot-reload."""

    def __init__(self, serving_dir: Path, poll_seconds: float = 2.0) -> None:
        self._serving_dir = Path(serving_dir)
        self._poll_seconds = poll_seconds
        self._lock = threading.Lock()
        self._last_check = 0.0
        self._state: BasketSnapshotState | None = None
        self._local = threading.local()
        self._on_reload_ok: Callable[[BasketSnapshotState], None] | None = None
        self._on_reload_error: Callable[[], None] | None = None

    def set_callbacks(
        self,
        *,
        on_reload_ok: Callable[[BasketSnapshotState], None] | None = None,
        on_reload_error: Callable[[], None] | None = None,
    ) -> None:
        self._on_reload_ok = on_reload_ok
        self._on_reload_error = on_reload_error

    def _open_ro_immutable(self, uri: str) -> sqlite3.Connection:
        con = sqlite3.connect(uri, uri=True, check_same_thread=False)
        con.row_factory = sqlite3.Row
        return con

    def _load_state_locked(self) -> BasketSnapshotState:
        current_link = self._serving_dir / "current"
        manifest_path = current_link / "manifest.json"
        if not manifest_path.exists():
            raise SnapshotUnavailableError(f"Missing snapshot manifest: {manifest_path}")

        try:
            release_dir = current_link.resolve(strict=True)
            manifest = json.loads((release_dir / "manifest.json").read_text(encoding="utf-8"))
            snapshot_id = str(manifest["snapshot_id"])
            data_dt = str(manifest["data_dt"])
        except Exception as exc:
            raise SnapshotUnavailableError(f"Invalid snapshot manifest: {exc}") from exc

        if self._state is not None and self._state.snapshot_id == snapshot_id:
            return self._state

        basket_path = release_dir / "basket.sqlite"
        if not basket_path.exists():
            raise SnapshotUnavailableError(f"Missing basket.sqlite in {release_dir}")

        basket_uri = f"file:{basket_path}?mode=ro&immutable=1"
        con = self._open_ro_immutable(basket_uri)
        try:
            items_count = int(con.execute("SELECT COUNT(*) FROM basket_items").fetchone()[0])
        finally:
            con.close()

        self._state = BasketSnapshotState(
            snapshot_id=snapshot_id,
            data_dt=data_dt,
            release_dir=release_dir,
            basket_uri=basket_uri,
            items_count=items_count,
            generated_at_epoch=_parse_utc_epoch(manifest.get("generated_at_utc")),
        )
        if self._on_reload_ok is not None:
            self._on_reload_ok(self._state)
        return self._state

    def get_state(self) -> BasketSnapshotState:
        now = time.monotonic()
        state = self._state
        if state is not None and self._poll_seconds > 0 and (now - self._last_check) < self._poll_seconds:
            return state
        with self._lock:
            now = time.monotonic()
            if (
                self._state is not None
                and self._poll_seconds > 0
                and (now - self._last_check) < self._poll_seconds
            ):
                return self._state
            self._last_check = now
            try:
                return self._load_state_locked()
            except SnapshotUnavailableError:
                if self._on_reload_error is not None:
                    self._on_reload_error()
                raise

    def get_connection(self) -> tuple[BasketSnapshotState, sqlite3.Connection]:
        state = self.get_state()
        cached_id = getattr(self._local, "snapshot_id", None)
        if cached_id != state.snapshot_id:
            con = getattr(self._local, "con", None)
            if con is not None:
                try:
                    con.close()
                except Exception:
                    pass
            self._local.con = self._open_ro_immutable(state.basket_uri)
            self._local.snapshot_id = state.snapshot_id
        return state, self._local.con
