"""Immutable read-only SQLite snapshot manager with atomic hot-reload."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import re
import sqlite3
import threading
import time
import unicodedata

from catalog_deals_service.schemas import DepartmentFacet


class SnapshotUnavailableError(RuntimeError):
    """Raised when no valid serving snapshot is available."""


def norm_es(value: str | None) -> str:
    if not value:
        return ""
    s = unicodedata.normalize("NFKD", value.strip().lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s)


@dataclass(frozen=True)
class CatalogSnapshotState:
    snapshot_id: str
    data_dt: str
    release_dir: Path
    catalog_uri: str
    history_uri: str
    meta_trade_items: int
    meta_comparable_2plus: int
    meta_departments: tuple[DepartmentFacet, ...]
    meta_card_programs: tuple[str, ...]
    generated_at_epoch: float | None = None
    manifest_trade_items: int = 0
    manifest_audited_deals: int = 0
    manifest_isolated_n2: int = 0
    typesense_collection_name: str | None = None


def _parse_utc_epoch(raw: object) -> float | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return datetime.fromisoformat(raw.strip().replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


class CatalogSnapshotManager:
    """Manages immutable RO SQLite connections and hot-reloads on manifest snapshot_id change."""

    def __init__(self, serving_dir: Path, poll_seconds: float = 2.0) -> None:
        self._serving_dir = Path(serving_dir)
        self._poll_seconds = poll_seconds
        self._lock = threading.Lock()
        self._last_check = 0.0
        self._state: CatalogSnapshotState | None = None
        self._local = threading.local()
        self._on_reload_ok: Callable[[CatalogSnapshotState], None] | None = None
        self._on_reload_error: Callable[[], None] | None = None

    def set_callbacks(
        self,
        *,
        on_reload_ok: Callable[[CatalogSnapshotState], None] | None = None,
        on_reload_error: Callable[[], None] | None = None,
    ) -> None:
        self._on_reload_ok = on_reload_ok
        self._on_reload_error = on_reload_error

    def _open_ro_immutable(self, uri: str) -> sqlite3.Connection:
        con = sqlite3.connect(uri, uri=True, check_same_thread=False)
        con.row_factory = sqlite3.Row
        con.create_function("norm_es", 1, norm_es, deterministic=True)
        return con

    def _load_state_locked(self) -> CatalogSnapshotState:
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

        catalog_path = release_dir / "catalog.sqlite"
        history_path = release_dir / "history.sqlite"
        if not catalog_path.exists() or not history_path.exists():
            raise SnapshotUnavailableError(f"Missing SQLite files in {release_dir}")

        catalog_uri = f"file:{catalog_path}?mode=ro&immutable=1"
        history_uri = f"file:{history_path}?mode=ro&immutable=1"

        con = self._open_ro_immutable(catalog_uri)
        try:
            ti_count = int(con.execute("SELECT COUNT(*) FROM trade_items").fetchone()[0])
            comp_count = int(
                con.execute("SELECT COUNT(*) FROM trade_items WHERE n_retailers >= 2").fetchone()[0]
            )
            dept_rows = con.execute(
                """
                SELECT department_slug, department_label, COUNT(*) AS cnt
                FROM trade_items
                GROUP BY department_slug, department_label
                ORDER BY cnt DESC, department_slug ASC
                """
            ).fetchall()
            departments = tuple(
                DepartmentFacet(slug=str(r[0]), label=str(r[1]), count=int(r[2]))
                for r in dept_rows
            )
            card_rows = con.execute(
                """
                SELECT DISTINCT card_program
                FROM offers
                WHERE card_program IS NOT NULL AND trim(card_program) <> ''
                ORDER BY card_program ASC
                """
            ).fetchall()
            card_programs = tuple(str(r[0]) for r in card_rows)
        finally:
            con.close()

        counts = manifest.get("counts") or {}
        sanitization = manifest.get("sanitization") or {}
        typesense = manifest.get("typesense")
        collection_name = typesense.get("collection_name") if isinstance(typesense, dict) else None
        self._state = CatalogSnapshotState(
            snapshot_id=snapshot_id,
            data_dt=data_dt,
            release_dir=release_dir,
            catalog_uri=catalog_uri,
            history_uri=history_uri,
            meta_trade_items=ti_count,
            meta_comparable_2plus=comp_count,
            meta_departments=departments,
            meta_card_programs=card_programs,
            generated_at_epoch=_parse_utc_epoch(manifest.get("generated_at_utc")),
            manifest_trade_items=int(counts.get("trade_items", ti_count)),
            manifest_audited_deals=int(counts.get("audited_deals_5pct", 0)),
            manifest_isolated_n2=int(sanitization.get("isolated_suspect_n2_offers", 0)),
            typesense_collection_name=collection_name if isinstance(collection_name, str) else None,
        )
        if self._on_reload_ok is not None:
            self._on_reload_ok(self._state)
        return self._state

    def get_state(self) -> CatalogSnapshotState:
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
            except Exception:
                if self._on_reload_error is not None:
                    self._on_reload_error()
                raise

    def get_connections(self) -> tuple[CatalogSnapshotState, sqlite3.Connection, sqlite3.Connection]:
        state = self.get_state()
        cached_id = getattr(self._local, "snapshot_id", None)
        if cached_id != state.snapshot_id:
            self._close_thread_local()
            self._local.cat_con = self._open_ro_immutable(state.catalog_uri)
            self._local.hist_con = self._open_ro_immutable(state.history_uri)
            self._local.snapshot_id = state.snapshot_id
        return state, self._local.cat_con, self._local.hist_con

    def _close_thread_local(self) -> None:
        for attr in ("cat_con", "hist_con"):
            con = getattr(self._local, attr, None)
            if con is not None:
                try:
                    con.close()
                except Exception:
                    pass
                setattr(self._local, attr, None)
        self._local.snapshot_id = None
