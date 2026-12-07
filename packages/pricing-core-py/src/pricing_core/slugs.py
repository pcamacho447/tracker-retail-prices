"""Deterministic SEO slug generation for trade items."""

from __future__ import annotations

from collections.abc import Sequence
import hashlib
import re
import unicodedata

_RE_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def slugify_text(text: str | None, max_len: int = 80) -> str:
    """Normalizes Spanish text into a clean ASCII lowercase URL slug."""
    if not text or not isinstance(text, str):
        return "producto"
    s = text.strip().replace("ñ", "n").replace("Ñ", "n")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    s = _RE_NON_ALNUM.sub("-", s).strip("-")
    if not s:
        return "producto"
    if len(s) > max_len:
        s = s[:max_len].rstrip("-") or "producto"
    return s


def assign_unique_slugs(
    items: Sequence[tuple[str, str | None]],
    max_len: int = 80,
) -> dict[str, str]:
    """Assigns deterministic unique slugs keyed by trade_item_id."""
    used: set[str] = set()
    result: dict[str, str] = {}
    for trade_item_id, name in sorted(items, key=lambda x: x[0]):
        base = slugify_text(name, max_len=max_len)
        slug = base
        if slug in used:
            suffix = hashlib.sha1(trade_item_id.encode("utf-8")).hexdigest()[:6]
            head_len = max(1, max_len - 7)
            slug = f"{base[:head_len].rstrip('-')}-{suffix}"
        used.add(slug)
        result[trade_item_id] = slug
    return result
