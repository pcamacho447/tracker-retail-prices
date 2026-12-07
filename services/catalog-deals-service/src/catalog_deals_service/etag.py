"""Deterministic ETag generation and If-None-Match matching (RFC 9110)."""

from __future__ import annotations

import hashlib


def compute_etag(snapshot_id: str, payload_bytes: bytes) -> str:
    h = hashlib.sha256()
    h.update(snapshot_id.encode("utf-8"))
    h.update(b":")
    h.update(payload_bytes)
    return f'"{h.hexdigest()[:24]}"'


def _strip_weak(tag: str) -> str:
    t = tag.strip()
    if t.startswith("W/") or t.startswith("w/"):
        return t[2:].strip()
    return t


def etag_matches(if_none_match: str | None, etag: str) -> bool:
    if not if_none_match:
        return False
    target = _strip_weak(etag)
    for part in if_none_match.split(","):
        token = part.strip()
        if not token:
            continue
        if token == "*":
            return True
        if _strip_weak(token) == target:
            return True
    return False
