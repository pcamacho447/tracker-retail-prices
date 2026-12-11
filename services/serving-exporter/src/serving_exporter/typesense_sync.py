"""Typesense collection sync, ES-PE synonym_sets, and atomic alias swap."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any
import urllib.error
import urllib.request


class TypesenseSyncError(RuntimeError):
    """Raised when Typesense collection creation, import, or alias swap fails."""


def _ts_request(
    base_url: str,
    api_key: str,
    method: str,
    path: str,
    body: bytes | None = None,
    content_type: str = "application/json",
    timeout: float = 30.0,
) -> tuple[int, str]:
    url = f"{base_url.rstrip('/')}{path}"
    headers = {"X-TYPESENSE-API-KEY": api_key, "Content-Type": content_type}
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, OSError) as exc:
        raise TypesenseSyncError(f"Typesense request failed ({method} {path}): {exc}") from exc


def get_typesense_alias_collection(
    typesense_url: str,
    api_key: str,
    alias_name: str = "trade_items_current",
    timeout: float = 5.0,
) -> str | None:
    """Returns the collection_name currently bound to `alias_name`, or None if missing/unreachable."""
    try:
        status, resp_txt = _ts_request(
            typesense_url, api_key, "GET", f"/aliases/{alias_name}", timeout=timeout
        )
    except TypesenseSyncError:
        return None
    if status != 200:
        return None
    try:
        data = json.loads(resp_txt)
    except json.JSONDecodeError:
        return None
    col = data.get("collection_name")
    return str(col) if isinstance(col, str) and col else None


def sync_typesense(
    catalog_sqlite: Path,
    sinonimos_path: Path,
    *,
    typesense_url: str,
    api_key: str,
    snapshot_id: str,
    alias_name: str = "trade_items_current",
    keep_collections: int = 2,
) -> dict[str, Any]:
    """Creates a new Typesense collection, imports trade_items, applies synonyms, and swaps alias."""
    safe_ts = "".join(ch if ch.isalnum() else "_" for ch in snapshot_id)[:40]
    collection_name = f"trade_items_{safe_ts}"

    schema = {
        "name": collection_name,
        "fields": [
            {"name": "id", "type": "string"},
            {"name": "trade_item_id", "type": "string"},
            {"name": "slug", "type": "string"},
            {"name": "canonical_name", "type": "string", "locale": "es"},
            {"name": "brand", "type": "string", "optional": True, "facet": True, "locale": "es"},
            {"name": "department_slug", "type": "string", "facet": True},
            {"name": "department_label", "type": "string"},
            {"name": "primary_gtin", "type": "string", "optional": True},
            {"name": "n_retailers", "type": "int32", "facet": True},
            {"name": "min_selling_cents", "type": "int32"},
            {"name": "min_effective_cents", "type": "int32"},
            {"name": "spread_pct", "type": "float"},
            {"name": "has_card_offer", "type": "bool", "facet": True},
            {"name": "has_promo_offer", "type": "bool", "facet": True},
            {"name": "has_real_drop", "type": "bool", "facet": True},
            {"name": "card_programs", "type": "string[]", "facet": True},
            {"name": "has_fake_discount", "type": "bool", "facet": True},
            {"name": "best_drop_pct", "type": "float"},
            {"name": "es_fmcg_core", "type": "bool", "facet": True},
            {"name": "retailers", "type": "string[]", "facet": True},
        ],
        "default_sorting_field": "n_retailers",
    }

    status, resp_txt = _ts_request(
        typesense_url, api_key, "POST", "/collections", json.dumps(schema).encode("utf-8")
    )
    if status not in (200, 201):
        raise TypesenseSyncError(f"Typesense create collection failed ({status}): {resp_txt}")

    syn_bytes = sinonimos_path.read_bytes()
    syn_hash = hashlib.sha256(syn_bytes).hexdigest()[:12]
    syn_data = json.loads(syn_bytes.decode("utf-8"))
    for entry in syn_data.get("synonyms", []):
        syn_id = entry["id"]
        payload = json.dumps({"synonyms": entry["synonyms"]}).encode("utf-8")
        s_code, s_resp = _ts_request(
            typesense_url, api_key, "PUT", f"/collections/{collection_name}/synonyms/{syn_id}", payload
        )
        if s_code not in (200, 201):
            raise TypesenseSyncError(f"Typesense synonym '{syn_id}' failed ({s_code}): {s_resp}")

    con = sqlite3.connect(f"file:{catalog_sqlite.resolve()}?mode=ro", uri=True)
    docs_count = 0
    try:
        rows = con.execute(
            """
            SELECT trade_item_id, slug, canonical_name, brand, department_slug, department_label,
                   primary_gtin, n_retailers, retailers_mask, min_selling_cents,
                   min_effective_cents, spread_pct, has_card_offer, has_promo_offer,
                   has_real_drop, es_fmcg_core, best_drop_pct, card_programs, has_fake_discount
            FROM trade_items
            """
        ).fetchall()
        batch: list[str] = []
        for row in rows:
            mask = int(row[8])
            retailers = [
                r
                for bit, r in ((1, "plazavea"), (2, "metro"), (4, "wong"), (8, "tottus"))
                if mask & bit
            ]
            doc = {
                "id": row[0],
                "trade_item_id": row[0],
                "slug": row[1],
                "canonical_name": row[2],
                "brand": row[3] or "",
                "department_slug": row[4],
                "department_label": row[5],
                "primary_gtin": row[6] or "",
                "n_retailers": int(row[7]),
                "min_selling_cents": int(row[9]),
                "min_effective_cents": int(row[10]),
                "spread_pct": float(row[11]),
                "has_card_offer": bool(row[12]),
                "has_promo_offer": bool(row[13]),
                "has_real_drop": bool(row[14]),
                "card_programs": json.loads(row[17]),
                "has_fake_discount": bool(row[18]),
                "best_drop_pct": float(row[16]) if row[16] is not None else 0.0,
                "es_fmcg_core": bool(row[15]),
                "retailers": retailers,
            }
            batch.append(json.dumps(doc, ensure_ascii=False))
            docs_count += 1
            if len(batch) >= 2000:
                b_code, b_resp = _ts_request(
                    typesense_url,
                    api_key,
                    "POST",
                    f"/collections/{collection_name}/documents/import?action=upsert",
                    "\n".join(batch).encode("utf-8"),
                    content_type="text/plain",
                )
                if b_code not in (200, 201):
                    raise TypesenseSyncError(f"Typesense import failed ({b_code}): {b_resp}")
                batch.clear()
        if batch:
            b_code, b_resp = _ts_request(
                typesense_url,
                api_key,
                "POST",
                f"/collections/{collection_name}/documents/import?action=upsert",
                "\n".join(batch).encode("utf-8"),
                content_type="text/plain",
            )
            if b_code not in (200, 201):
                raise TypesenseSyncError(f"Typesense import failed ({b_code}): {b_resp}")
    finally:
        con.close()

    a_code, a_resp = _ts_request(
        typesense_url,
        api_key,
        "PUT",
        f"/aliases/{alias_name}",
        json.dumps({"collection_name": collection_name}).encode("utf-8"),
    )
    if a_code not in (200, 201):
        raise TypesenseSyncError(f"Typesense alias swap failed ({a_code}): {a_resp}")

    # Prune old collections
    l_code, l_resp = _ts_request(typesense_url, api_key, "GET", "/collections")
    if l_code == 200:
        cols = [
            c["name"]
            for c in json.loads(l_resp)
            if isinstance(c, dict) and str(c.get("name", "")).startswith("trade_items_")
        ]
        cols.sort(reverse=True)
        for old_col in cols[keep_collections:]:
            if old_col != collection_name:
                _ts_request(typesense_url, api_key, "DELETE", f"/collections/{old_col}")

    return {
        "collection_name": collection_name,
        "alias_name": alias_name,
        "docs_indexed": docs_count,
        "synonym_set_hash": syn_hash,
    }
