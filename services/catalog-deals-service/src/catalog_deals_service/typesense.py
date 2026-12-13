"""Typesense HTTP client for ES-PE full-text search."""

from __future__ import annotations

import re
import threading
import time

import httpx

from catalog_deals_service.schemas import CardProgram

_COLLECTION_NAME = re.compile(r"[A-Za-z0-9_-]+")


class TypesenseUnavailableError(RuntimeError):
    """Raised when Typesense cannot be reached or returns an error."""


def _escape_ts_value(val: str) -> str:
    return "`" + val.replace("`", "") + "`"


class TypesenseClient:
    """Thin synchronous Typesense client with short timeout and health caching."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        alias_name: str = "trade_items_current",
        timeout_sec: float = 1.5,
        health_ttl_sec: float = 3.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._alias_name = alias_name
        self._health_ttl_sec = health_ttl_sec
        self._health_lock = threading.Lock()
        self._last_health_ts = 0.0
        self._last_health_ok = False
        self._client = httpx.Client(
            base_url=self._base_url,
            timeout=httpx.Timeout(timeout_sec),
            headers={"X-TYPESENSE-API-KEY": self._api_key} if self._api_key else {},
        )

    def close(self) -> None:
        self._client.close()

    def is_healthy(self) -> bool:
        now = time.monotonic()
        if self._health_ttl_sec > 0 and (now - self._last_health_ts) < self._health_ttl_sec:
            return self._last_health_ok
        with self._health_lock:
            now = time.monotonic()
            if self._health_ttl_sec > 0 and (now - self._last_health_ts) < self._health_ttl_sec:
                return self._last_health_ok
            ok = False
            try:
                resp = self._client.get("/health")
                if resp.status_code == 200:
                    data = resp.json()
                    ok = bool(data.get("ok") is True)
            except Exception:
                ok = False
            self._last_health_ok = ok
            self._last_health_ts = now
            return ok

    def search(
        self,
        *,
        q: str,
        department: str | None,
        retailer: str | None,
        brand: str | None,
        only_comparable: bool,
        has_card: bool,
        has_promo: bool,
        has_real_drop: bool,
        sort: str,
        page: int,
        page_size: int,
        card_program: CardProgram | None = None,
        is_fake_discount: bool | None = None,
        collection_name: str | None = None,
    ) -> tuple[int, list[str]]:
        collection = self._alias_name
        if card_program is not None or is_fake_discount is not None:
            # The alias can move before the SQLite snapshot changes.
            if (
                collection_name is None
                or collection_name == self._alias_name
                or not _COLLECTION_NAME.fullmatch(collection_name)
            ):
                raise TypesenseUnavailableError("Snapshot has no valid Typesense collection")
            collection = collection_name

        query_text = q.strip() or "*"
        filters: list[str] = []
        if department:
            filters.append(f"department_slug:={_escape_ts_value(department)}")
        if retailer:
            filters.append(f"retailers:={_escape_ts_value(retailer)}")
        if brand:
            filters.append(f"brand:={_escape_ts_value(brand)}")
        if only_comparable:
            filters.append("n_retailers:>=2")
        if has_card:
            filters.append("has_card_offer:=true")
        if has_promo:
            filters.append("has_promo_offer:=true")
        if has_real_drop:
            filters.append("has_real_drop:=true")
        if card_program is not None:
            filters.append(f"card_programs:={_escape_ts_value(card_program)}")
        if is_fake_discount is not None:
            filters.append(f"has_fake_discount:={'true' if is_fake_discount else 'false'}")

        if sort == "price_asc":
            sort_by = "min_effective_cents:asc,n_retailers:desc"
        elif sort == "spread_desc":
            sort_by = "spread_pct:desc,n_retailers:desc"
        elif sort == "drop_desc":
            sort_by = "has_real_drop:desc,best_drop_pct:asc,n_retailers:desc"
        else:
            sort_by = (
                "_text_match:desc,n_retailers:desc,spread_pct:desc"
                if query_text != "*"
                else "n_retailers:desc,spread_pct:desc"
            )

        params: dict[str, str | int] = {
            "q": query_text,
            "query_by": "canonical_name,brand,primary_gtin",
            "query_by_weights": "4,2,3",
            "num_typos": 2,
            "drop_tokens_threshold": 1,
            "sort_by": sort_by,
            "page": page,
            "per_page": page_size,
            "include_fields": "trade_item_id",
        }
        if filters:
            params["filter_by"] = " && ".join(filters)

        try:
            resp = self._client.get(
                f"/collections/{collection}/documents/search",
                params=params,
            )
            if resp.status_code != 200:
                raise TypesenseUnavailableError(f"Typesense HTTP {resp.status_code}: {resp.text[:200]}")
            payload = resp.json()
            found = int(payload.get("found", 0))
            ids = [
                str(hit["document"]["trade_item_id"])
                for hit in payload.get("hits", [])
                if isinstance(hit, dict)
                and isinstance(hit.get("document"), dict)
                and "trade_item_id" in hit["document"]
            ]
            return found, ids
        except TypesenseUnavailableError:
            raise
        except Exception as exc:
            raise TypesenseUnavailableError(f"Typesense request failed: {exc}") from exc
