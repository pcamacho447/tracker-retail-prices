"""Image URL prioritization and native CDN thumbnail helpers."""

from __future__ import annotations

from collections.abc import Sequence
import re
from urllib.parse import urlparse

IMAGE_HOST_PRIORITY: dict[str, int] = {
    "plazavea.vteximg.com.br": 0,
    "metroio.vteximg.com.br": 0,
    "wongfood.vteximg.com.br": 0,
    "media.falabella.com.pe": 0,
    "storage.googleapis.com": 1,
}

_RE_VTEX_ID = re.compile(r"(/arquivos/ids/\d+)(?!-\d+-\d+)/")
_RE_FALABELLA_PUBLIC = re.compile(r"/public(\?.*)?$")


def is_unreliable_image_host(url: str) -> bool:
    """Returns True for known-broken/404 legacy hosts such as rackcdn.com."""
    host = (urlparse(url).hostname or "").lower()
    return host.endswith("rackcdn.com")


def _host_priority(url: str) -> int:
    if is_unreliable_image_host(url):
        return 9
    host = (urlparse(url).hostname or "").lower()
    return IMAGE_HOST_PRIORITY.get(host, 2)


def to_thumb_url(url: str | None, size: int = 300) -> str | None:
    """Rewrites VTEX or Falabella image URLs to native CDN 300x300 thumbnails."""
    if not url or not isinstance(url, str):
        return None
    clean = url.strip()
    if not clean:
        return None
    host = (urlparse(clean).hostname or "").lower()
    if host.endswith(".vteximg.com.br"):
        return _RE_VTEX_ID.sub(rf"\1-{size}-{size}/", clean, count=1)
    if host == "media.falabella.com.pe":
        return _RE_FALABELLA_PUBLIC.sub(f"/w={size},h={size},fit=pad\\1", clean, count=1)
    return clean


def select_trade_item_images(
    retailer_urls: Sequence[tuple[str, str | None]],
    size: int = 300,
) -> tuple[str | None, str | None, list[str]]:
    """Selects primary image_url, primary thumb_url, and deduplicated fallback thumbs."""
    candidates: list[tuple[int, str, str]] = []
    for retailer, raw_url in retailer_urls:
        if not raw_url or not isinstance(raw_url, str):
            continue
        url = raw_url.strip()
        if not url:
            continue
        candidates.append((_host_priority(url), retailer, url))

    if not candidates:
        return None, None, []

    candidates.sort(key=lambda item: (item[0], item[1], item[2]))
    primary_url = candidates[0][2]
    primary_thumb = to_thumb_url(primary_url, size=size)

    fallbacks: list[str] = []
    seen: set[str] = set()
    if primary_thumb:
        seen.add(primary_thumb)
    for prio, _, url in candidates[1:]:
        if prio >= 9:
            continue
        thumb = to_thumb_url(url, size=size)
        if thumb and thumb not in seen:
            seen.add(thumb)
            fallbacks.append(thumb)

    return primary_url, primary_thumb, fallbacks
