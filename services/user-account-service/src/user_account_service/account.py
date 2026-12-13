from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing, contextmanager
import csv
import io
import re
import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from .account_models import (
    AccountState,
    AlertCreate,
    AlertPatch,
    CardProgram,
    CardWallet,
    GuestMerge,
    ListCreate,
    ListPatch,
    PantryCreate,
    PantryItem,
    PantryPatch,
    PriceAlert,
    SavedList,
)
from .account_store import (
    add_cards,
    card_programs,
    deactivate_lists,
    delete_owned,
    insert_alert,
    insert_list,
    insert_pantry,
    merge_guest,
    merge_list_items,
    owned_row,
    pantry_items,
    price_alerts,
    read_list,
    update_owned,
)
from .db import connect, write
from .identity import AccountError, Principal, authenticated_user

router = APIRouter(
    prefix="/api/v1/account",
    responses={
        401: {"model": AccountError, "description": "Session required"},
        403: {"model": AccountError, "description": "Origin check failed for a cookie-authenticated mutation"},
        503: {"model": AccountError, "description": "Account storage unavailable"},
    },
)
AuthenticatedUser = Annotated[Principal, Depends(authenticated_user)]

_CSV_FORMULA = re.compile(r"^[\s\ufeff]*[=+\-@\t\r\n＝＋－＠]")


def _connection(request: Request) -> sqlite3.Connection:
    return connect(request.app.state.settings.db_path)


@contextmanager
def _unique_resource(detail: str) -> Iterator[None]:
    try:
        yield
    except sqlite3.IntegrityError as error:
        if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
            raise HTTPException(status_code=409, detail=detail) from error
        raise


@router.get("/lists", operation_id="listSavedLists")
def list_saved_lists(request: Request, user: AuthenticatedUser) -> list[SavedList]:
    with closing(_connection(request)) as connection, connection:
        connection.execute("BEGIN")
        rows = connection.execute(
            "SELECT * FROM saved_lists WHERE user_id = ? ORDER BY is_active DESC, created_at, list_id",
            (user.user_id,),
        )
        return [read_list(connection, row) for row in rows]


@router.post("/lists", operation_id="createSavedList", status_code=201)
def create_saved_list(body: ListCreate, request: Request, user: AuthenticatedUser) -> SavedList:
    with closing(_connection(request)) as connection, write(connection):
        list_id = insert_list(connection, user.user_id, body)
        return read_list(connection, owned_row(connection, "saved_lists", user.user_id, list_id))


@router.get("/lists/{list_id}", operation_id="getSavedList")
def get_saved_list(list_id: str, request: Request, user: AuthenticatedUser) -> SavedList:
    with closing(_connection(request)) as connection, connection:
        connection.execute("BEGIN")
        return read_list(connection, owned_row(connection, "saved_lists", user.user_id, list_id))


@router.patch("/lists/{list_id}", operation_id="updateSavedList")
def update_saved_list(list_id: str, body: ListPatch, request: Request, user: AuthenticatedUser) -> SavedList:
    changes = body.model_dump(exclude_unset=True, exclude={"items"})
    with closing(_connection(request)) as connection, write(connection):
        if changes.get("is_active") is True:
            owned_row(connection, "saved_lists", user.user_id, list_id)
            deactivate_lists(connection, user.user_id, list_id)
        row = update_owned(connection, "saved_lists", user.user_id, list_id, changes)
        if "items" in body.model_fields_set:
            merge_list_items(connection, list_id, body.items, replace=True)
            row = owned_row(connection, "saved_lists", user.user_id, list_id)
        return read_list(connection, row)


@router.delete("/lists/{list_id}", operation_id="deleteSavedList", status_code=204)
def delete_saved_list(list_id: str, request: Request, user: AuthenticatedUser) -> Response:
    with closing(_connection(request)) as connection, write(connection):
        delete_owned(connection, "saved_lists", user.user_id, list_id)
    return Response(status_code=204)


def _csv_text(value: str | None) -> str:
    if value is None:
        return ""
    return "'" + value if _CSV_FORMULA.match(value) else value


@router.get(
    "/lists/{list_id}/export",
    operation_id="exportSavedList",
    response_model=SavedList,
    responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}},
)
def export_saved_list(
    list_id: str,
    request: Request,
    user: AuthenticatedUser,
    format: Literal["json", "csv"] = "json",
) -> Response:
    saved_list = get_saved_list(list_id, request, user)
    headers = {"Content-Disposition": f'attachment; filename="canastape-{saved_list.list_id}.{format}"'}
    if format == "json":
        return JSONResponse(saved_list.model_dump(mode="json"), headers=headers)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["trade_item_id", "qty", "cached_name"])
    for item in saved_list.items:
        writer.writerow([_csv_text(item.trade_item_id), item.qty, _csv_text(item.cached_name)])
    return Response(output.getvalue(), media_type="text/csv", headers=headers)


@router.get("/pantry", operation_id="listPantryItems")
def list_pantry(request: Request, user: AuthenticatedUser) -> list[PantryItem]:
    with closing(_connection(request)) as connection:
        return pantry_items(connection, user.user_id)


@router.post("/pantry", operation_id="createPantryItem", status_code=201)
def create_pantry_item(body: PantryCreate, request: Request, user: AuthenticatedUser) -> PantryItem:
    with closing(_connection(request)) as connection, write(connection), _unique_resource("Pantry item already exists"):
        item_id = insert_pantry(connection, user.user_id, body)
        return PantryItem.model_validate(dict(owned_row(connection, "pantry_items", user.user_id, item_id)))


@router.patch("/pantry/{pantry_item_id}", operation_id="updatePantryItem")
def update_pantry_item(pantry_item_id: str, body: PantryPatch, request: Request, user: AuthenticatedUser) -> PantryItem:
    changes = body.model_dump(mode="json", exclude_unset=True)
    if "custom_label" in changes:
        changes["label_key"] = body.custom_label.casefold()
    with closing(_connection(request)) as connection, write(connection), _unique_resource("Pantry item already exists"):
        row = update_owned(connection, "pantry_items", user.user_id, pantry_item_id, changes)
        return PantryItem.model_validate(dict(row))


@router.delete("/pantry/{pantry_item_id}", operation_id="deletePantryItem", status_code=204)
def delete_pantry_item(pantry_item_id: str, request: Request, user: AuthenticatedUser) -> Response:
    with closing(_connection(request)) as connection, write(connection):
        delete_owned(connection, "pantry_items", user.user_id, pantry_item_id)
    return Response(status_code=204)


@router.get("/alerts", operation_id="listPriceAlerts")
def list_price_alerts(request: Request, user: AuthenticatedUser) -> list[PriceAlert]:
    with closing(_connection(request)) as connection:
        return price_alerts(connection, user.user_id)


@router.post("/alerts", operation_id="createPriceAlert", status_code=201)
def create_price_alert(body: AlertCreate, request: Request, user: AuthenticatedUser) -> PriceAlert:
    with closing(_connection(request)) as connection, write(connection), _unique_resource("Price alert already exists"):
        alert_id = insert_alert(connection, user.user_id, body)
        return PriceAlert.model_validate(dict(owned_row(connection, "price_alerts", user.user_id, alert_id)))


@router.patch("/alerts/{alert_id}", operation_id="updatePriceAlert")
def update_price_alert(alert_id: str, body: AlertPatch, request: Request, user: AuthenticatedUser) -> PriceAlert:
    changes = body.model_dump(exclude_unset=True)
    with closing(_connection(request)) as connection, write(connection), _unique_resource("Price alert already exists"):
        row = update_owned(connection, "price_alerts", user.user_id, alert_id, changes)
        return PriceAlert.model_validate(dict(row))


@router.delete("/alerts/{alert_id}", operation_id="deletePriceAlert", status_code=204)
def delete_price_alert(alert_id: str, request: Request, user: AuthenticatedUser) -> Response:
    with closing(_connection(request)) as connection, write(connection):
        delete_owned(connection, "price_alerts", user.user_id, alert_id)
    return Response(status_code=204)


@router.get("/cards", operation_id="getCardWallet")
def get_cards(request: Request, user: AuthenticatedUser) -> CardWallet:
    with closing(_connection(request)) as connection:
        return CardWallet(cards_held=card_programs(connection, user.user_id))


@router.put("/cards", operation_id="replaceCardWallet")
def replace_cards(body: CardWallet, request: Request, user: AuthenticatedUser) -> CardWallet:
    with closing(_connection(request)) as connection, write(connection):
        removed = set(card_programs(connection, user.user_id)).difference(body.cards_held)
        connection.executemany(
            "DELETE FROM card_wallet WHERE user_id = ? AND card_program = ?",
            ((user.user_id, card_program) for card_program in removed),
        )
        add_cards(connection, user.user_id, body.cards_held)
        return CardWallet(cards_held=card_programs(connection, user.user_id))


@router.post("/cards/{card_program}", operation_id="addCardProgram")
def add_card(card_program: CardProgram, request: Request, user: AuthenticatedUser) -> CardWallet:
    with closing(_connection(request)) as connection, write(connection):
        add_cards(connection, user.user_id, [card_program])
        return CardWallet(cards_held=card_programs(connection, user.user_id))


@router.delete("/cards/{card_program}", operation_id="deleteCardProgram", status_code=204)
def delete_card(card_program: CardProgram, request: Request, user: AuthenticatedUser) -> Response:
    with closing(_connection(request)) as connection, write(connection):
        connection.execute(
            "DELETE FROM card_wallet WHERE user_id = ? AND card_program = ?", (user.user_id, card_program)
        )
    return Response(status_code=204)


@router.post("/merge", operation_id="mergeGuestAccount")
def merge_account(body: GuestMerge, request: Request, user: AuthenticatedUser) -> AccountState:
    with closing(_connection(request)) as connection, write(connection):
        return merge_guest(connection, user.user_id, body)
