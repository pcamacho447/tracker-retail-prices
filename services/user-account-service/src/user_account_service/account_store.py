from __future__ import annotations

from collections.abc import Iterable, Sequence
from hashlib import sha256
import json
import sqlite3
from typing import Any, Literal
from uuid import uuid4

from fastapi import HTTPException

from .account_models import (
    AccountState,
    AlertCreate,
    CardProgram,
    Favorite,
    GuestMerge,
    ListCreate,
    ListItem,
    ListItemInput,
    PantryCreate,
    PantryItem,
    PriceAlert,
    SavedList,
)
from .db import now_iso

type Collection = Literal["saved_lists", "pantry_items", "price_alerts"]

_IDS: dict[Collection, str] = {
    "saved_lists": "list_id",
    "pantry_items": "pantry_item_id",
    "price_alerts": "alert_id",
}


def owned_row(connection: sqlite3.Connection, table: Collection, user_id: str, item_id: str) -> sqlite3.Row:
    row = connection.execute(
        f"SELECT * FROM {table} WHERE user_id = ? AND {_IDS[table]} = ?",
        (user_id, item_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Account resource not found")
    return row


def update_owned(
    connection: sqlite3.Connection, table: Collection, user_id: str, item_id: str, changes: dict[str, Any]
) -> sqlite3.Row:
    if changes:
        # Callers supply columns from validated PATCH models.
        assignments = ", ".join(f"{column} = ?" for column in changes)
        connection.execute(
            f"UPDATE {table} SET {assignments}, updated_at = ? WHERE user_id = ? AND {_IDS[table]} = ?",
            (*changes.values(), now_iso(), user_id, item_id),
        )
    return owned_row(connection, table, user_id, item_id)


def delete_owned(connection: sqlite3.Connection, table: Collection, user_id: str, item_id: str) -> None:
    result = connection.execute(
        f"DELETE FROM {table} WHERE user_id = ? AND {_IDS[table]} = ?",
        (user_id, item_id),
    )
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Account resource not found")


def read_list(connection: sqlite3.Connection, row: sqlite3.Row) -> SavedList:
    items = connection.execute(
        "SELECT * FROM saved_list_items WHERE list_id = ? ORDER BY added_at, trade_item_id",
        (row["list_id"],),
    )
    return SavedList.model_validate({**dict(row), "items": [ListItem.model_validate(dict(item)) for item in items]})


def deactivate_lists(connection: sqlite3.Connection, user_id: str, except_id: str) -> None:
    connection.execute(
        "UPDATE saved_lists SET is_active = 0, updated_at = ? WHERE user_id = ? AND is_active = 1 AND list_id != ?",
        (now_iso(), user_id, except_id),
    )


def insert_list(connection: sqlite3.Connection, user_id: str, body: ListCreate) -> str:
    list_id = uuid4().hex
    if body.is_active:
        deactivate_lists(connection, user_id, list_id)
    timestamp = now_iso()
    connection.execute(
        """
        INSERT INTO saved_lists
            (list_id, user_id, name, is_active, include_listed_unknown, max_stores, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            list_id,
            user_id,
            body.name,
            body.is_active,
            body.include_listed_unknown,
            body.max_stores,
            timestamp,
            timestamp,
        ),
    )
    merge_list_items(connection, list_id, body.items)
    return list_id


def merge_list_items(
    connection: sqlite3.Connection, list_id: str, items: Sequence[ListItemInput], *, replace: bool = False
) -> None:
    deleted = 0
    if replace:
        deleted = connection.execute("DELETE FROM saved_list_items WHERE list_id = ?", (list_id,)).rowcount
    timestamp = now_iso()
    result = connection.executemany(
        """
        INSERT INTO saved_list_items (list_id, trade_item_id, qty, cached_name, added_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT (list_id, trade_item_id) DO UPDATE SET qty = excluded.qty
        WHERE excluded.qty > saved_list_items.qty
        """,
        ((list_id, item.trade_item_id, item.qty, item.cached_name, timestamp) for item in items),
    )
    if result.rowcount or deleted:
        connection.execute("UPDATE saved_lists SET updated_at = ? WHERE list_id = ?", (timestamp, list_id))


def pantry_items(connection: sqlite3.Connection, user_id: str) -> list[PantryItem]:
    return [
        PantryItem.model_validate(dict(row))
        for row in connection.execute(
            "SELECT * FROM pantry_items WHERE user_id = ? ORDER BY updated_at, pantry_item_id",
            (user_id,),
        )
    ]


def insert_pantry(connection: sqlite3.Connection, user_id: str, body: PantryCreate, *, merge: bool = False) -> str:
    item_id = uuid4().hex
    statement = """
        INSERT INTO pantry_items
            (pantry_item_id, user_id, trade_item_id, custom_label, label_key, quantity, unit,
             restock_threshold, expires_on, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    if merge:
        statement += """
            ON CONFLICT (user_id, trade_item_id) WHERE trade_item_id IS NOT NULL DO NOTHING
            ON CONFLICT (user_id, label_key) WHERE trade_item_id IS NULL DO NOTHING
        """
    connection.execute(
        statement,
        (
            item_id,
            user_id,
            body.trade_item_id,
            body.custom_label,
            body.custom_label.casefold(),
            body.quantity,
            body.unit,
            body.restock_threshold,
            body.expires_on.isoformat() if body.expires_on is not None else None,
            now_iso(),
        ),
    )
    return item_id


def price_alerts(connection: sqlite3.Connection, user_id: str) -> list[PriceAlert]:
    return [
        PriceAlert.model_validate(dict(row))
        for row in connection.execute(
            "SELECT * FROM price_alerts WHERE user_id = ? ORDER BY created_at, alert_id",
            (user_id,),
        )
    ]


def insert_alert(connection: sqlite3.Connection, user_id: str, body: AlertCreate, *, merge: bool = False) -> str:
    alert_id = uuid4().hex
    timestamp = now_iso()
    statement = """
        INSERT INTO price_alerts
            (alert_id, user_id, trade_item_id, product_name, target_price_cents, retailer,
             is_active, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    if merge:
        statement += " ON CONFLICT (user_id, trade_item_id, retailer) DO NOTHING"
    connection.execute(
        statement,
        (
            alert_id,
            user_id,
            body.trade_item_id,
            body.product_name,
            body.target_price_cents,
            body.retailer,
            body.is_active,
            timestamp,
            timestamp,
        ),
    )
    return alert_id


def card_programs(connection: sqlite3.Connection, user_id: str) -> list[CardProgram]:
    return [
        row["card_program"]
        for row in connection.execute(
            "SELECT card_program FROM card_wallet WHERE user_id = ? ORDER BY card_program",
            (user_id,),
        )
    ]


def add_cards(connection: sqlite3.Connection, user_id: str, card_programs: Iterable[CardProgram]) -> None:
    timestamp = now_iso()
    connection.executemany(
        """
        INSERT INTO card_wallet (user_id, card_program, created_at) VALUES (?, ?, ?)
        ON CONFLICT (user_id, card_program) DO NOTHING
        """,
        ((user_id, card_program, timestamp) for card_program in card_programs),
    )


def _active_list(connection: sqlite3.Connection, user_id: str) -> sqlite3.Row | None:
    return connection.execute(
        "SELECT * FROM saved_lists WHERE user_id = ? AND is_active = 1",
        (user_id,),
    ).fetchone()


def _account_state(connection: sqlite3.Connection, user_id: str) -> AccountState:
    active_list = _active_list(connection, user_id)
    favorites = connection.execute(
        "SELECT * FROM favorites WHERE user_id = ? ORDER BY saved_at, trade_item_id",
        (user_id,),
    )
    return AccountState(
        active_list=read_list(connection, active_list) if active_list is not None else None,
        cards_held=card_programs(connection, user_id),
        favorites=[Favorite.model_validate(dict(row)) for row in favorites],
        pantry=pantry_items(connection, user_id),
        alerts=price_alerts(connection, user_id),
    )


def merge_guest(connection: sqlite3.Connection, user_id: str, body: GuestMerge) -> AccountState:
    # Canonicalize keys so JSON formatting has no effect on retries. Record the
    # hash in the write transaction so failed requests remain safe to retry.
    payload = json.dumps(body.model_dump(mode="json", exclude_unset=True), sort_keys=True, separators=(",", ":"))
    payload_hash = sha256(payload.encode("utf-8")).hexdigest()
    recorded = connection.execute(
        """
        INSERT INTO guest_merges (user_id, payload_hash) VALUES (?, ?)
        ON CONFLICT (user_id, payload_hash) DO NOTHING
        """,
        (user_id, payload_hash),
    )
    if not recorded.rowcount:
        return _account_state(connection, user_id)

    basket = body.basket
    if basket is not None:
        current = _active_list(connection, user_id)
        if current is None:
            insert_list(
                connection,
                user_id,
                ListCreate(
                    name="Mi lista",
                    is_active=True,
                    include_listed_unknown=basket.include_listed_unknown,
                    max_stores=basket.max_stores,
                    items=basket.items,
                ),
            )
        else:
            merge_list_items(connection, current["list_id"], basket.items)
        add_cards(connection, user_id, basket.cards_held)

    timestamp = now_iso()
    connection.executemany(
        """
        INSERT INTO favorites (user_id, trade_item_id, cached_name, image_thumb_url, department_slug, saved_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT (user_id, trade_item_id) DO NOTHING
        """,
        (
            (user_id, item.trade_item_id, item.cached_name, item.image_thumb_url, item.department_slug, timestamp)
            for item in body.favorites
        ),
    )
    for item in body.pantry:
        insert_pantry(connection, user_id, item, merge=True)
    for alert in body.alerts:
        insert_alert(connection, user_id, alert, merge=True)
    return _account_state(connection, user_id)
