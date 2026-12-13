from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

type CardProgram = Literal["CMR", "Cencosud", "Oh!"]
type AlertRetailer = Literal["any", "metro", "plazavea", "tottus", "wong"]
type NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
type Quantity = Annotated[float, Field(ge=0, allow_inf_nan=False)]
type PriceCents = Annotated[int, Field(gt=0, le=2**63 - 1)]
type MaxStores = Annotated[int, Field(ge=1, le=4)]


class ListItemInput(BaseModel):
    trade_item_id: NonEmptyText
    qty: Annotated[int, Field(ge=1, le=99)]
    cached_name: NonEmptyText | None = None


class ListItem(ListItemInput):
    added_at: datetime


class BasketOptions(BaseModel):
    include_listed_unknown: bool = True
    max_stores: MaxStores = 2


class BasketInput(BasketOptions):
    items: list[ListItemInput] = Field(default_factory=list)


class ListCreate(BasketInput):
    name: NonEmptyText
    is_active: bool = False


class ListPatch(BaseModel):
    # Defaults are excluded from PATCH when omitted through exclude_unset.
    name: NonEmptyText = Field(default_factory=str)
    is_active: bool = False
    include_listed_unknown: bool = True
    max_stores: MaxStores = 2
    items: list[ListItemInput] = Field(default_factory=list)


class SavedList(BasketOptions):
    list_id: str
    name: NonEmptyText
    is_active: bool
    created_at: datetime
    updated_at: datetime
    items: list[ListItem] = Field(default_factory=list)


class PantryCreate(BaseModel):
    trade_item_id: NonEmptyText | None = None
    custom_label: NonEmptyText
    quantity: Quantity = 1
    unit: NonEmptyText | None = None
    restock_threshold: Quantity | None = None
    expires_on: date | None = None

    @model_validator(mode="before")
    @classmethod
    def reject_server_fields(cls, values: Any) -> Any:
        if isinstance(values, dict) and {"pantry_item_id", "updated_at"}.intersection(values):
            raise ValueError("pantry_item_id and updated_at are assigned by the service")
        return values


class PantryPatch(BaseModel):
    trade_item_id: NonEmptyText | None = None
    custom_label: NonEmptyText = Field(default_factory=str)
    quantity: Quantity = 1
    unit: NonEmptyText | None = None
    restock_threshold: Quantity | None = None
    expires_on: date | None = None


class PantryItem(BaseModel):
    pantry_item_id: str
    trade_item_id: str | None
    custom_label: str
    quantity: float
    unit: str | None
    restock_threshold: float | None
    expires_on: date | None
    updated_at: datetime


class AlertCreate(BaseModel):
    trade_item_id: NonEmptyText
    product_name: NonEmptyText
    target_price_cents: PriceCents
    retailer: AlertRetailer
    is_active: bool = True


class AlertPatch(BaseModel):
    trade_item_id: NonEmptyText = Field(default_factory=str)
    product_name: NonEmptyText = Field(default_factory=str)
    target_price_cents: PriceCents = Field(default_factory=int)
    retailer: AlertRetailer = "any"
    is_active: bool = True


class PriceAlert(AlertCreate):
    alert_id: str
    last_triggered_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CardWallet(BaseModel):
    cards_held: list[CardProgram]


class FavoriteInput(BaseModel):
    trade_item_id: NonEmptyText
    cached_name: NonEmptyText
    image_thumb_url: NonEmptyText | None = None
    department_slug: NonEmptyText | None = None


class Favorite(FavoriteInput):
    saved_at: datetime


class GuestBasket(BasketInput):
    cards_held: list[CardProgram] = Field(default_factory=list)


class GuestMerge(BaseModel):
    basket: GuestBasket | None = None
    favorites: list[FavoriteInput] = Field(default_factory=list)
    pantry: list[PantryCreate] = Field(default_factory=list)
    alerts: list[AlertCreate] = Field(default_factory=list)


class AccountState(CardWallet):
    active_list: SavedList | None
    favorites: list[Favorite]
    pantry: list[PantryItem]
    alerts: list[PriceAlert]
