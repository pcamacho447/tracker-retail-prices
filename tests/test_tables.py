import json
import sys
from datetime import date
from pathlib import Path
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.tables import (
    period_of,
    period_bounds,
    extract_promotions,
    RAW_RETENTION_DAYS,
    VTEX_RETAILERS,
)


def test_period_of_and_bounds():
    assert RAW_RETENTION_DAYS == 7
    assert VTEX_RETAILERS == frozenset({"plazavea", "metro", "wong"})

    assert period_of(date(2026, 11, 15)) == "2026-11_2026-12"
    assert period_of(date(2026, 12, 31)) == "2026-11_2026-12"
    assert period_of(date(2027, 1, 1)) == "2027-01_2027-02"

    assert period_bounds("2026-11_2026-12") == (date(2026, 11, 1), date(2026, 12, 31))
    assert period_bounds("2027-01_2027-02") == (date(2027, 1, 1), date(2027, 2, 28))

    with pytest.raises(ValueError):
        period_bounds("2026-12_2027-01")

    with pytest.raises(ValueError):
        period_bounds("2026-11")


def test_extract_promotions_vtex_uses_row_item_and_seller():
    payload = json.dumps({
        "items": [
            {
                "itemId": "101",
                "sellers": [
                    {
                        "sellerId": "1",
                        "commertialOffer": {
                            "PromotionTeasers": [
                                {"Name": "Tag-p2x23.90|Tag - Metro X"}
                            ]
                        },
                    }
                ],
            },
            {
                "itemId": "102",
                "sellers": [
                    {
                        "sellerId": "1",
                        "commertialOffer": {
                            "PromotionTeasers": [
                                {"Name": "Otra"}
                            ]
                        },
                    }
                ],
            },
        ]
    })
    res = extract_promotions("metro", payload, "101", "1")
    assert res == ["Tag-p2x23.90|Tag - Metro X"]


def test_extract_promotions_vtex_falls_back_to_teasers():
    payload = json.dumps({
        "items": [
            {
                "itemId": "101",
                "sellers": [
                    {
                        "sellerId": "1",
                        "sellerDefault": True,
                        "commertialOffer": {
                            "PromotionTeasers": [],
                            "Teasers": [
                                {"<Name>k__BackingField": "TARJETA OH - PVEA"}
                            ],
                        },
                    }
                ],
            }
        ]
    })
    res = extract_promotions("plazavea", payload, "101", None)
    assert res == ["TARJETA OH - PVEA"]


def test_extract_promotions_tottus_reads_badges():
    payload = json.dumps({
        "multipurposeBadges": [
            {"label": "2X9.9"},
            {"label": "2DO A 50%"},
            {"label": "2X9.9"},
        ],
        "discountBadge": {"label": "-10%"},
    })
    res = extract_promotions("tottus", payload, "T1", None)
    assert res == ["2DO A 50%", "2X9.9"]


def test_extract_promotions_bad_payload():
    assert extract_promotions("metro", None, "101", "1") == []
    assert extract_promotions("metro", "no-json", "101", "1") == []
    assert extract_promotions("metro", "{}", "101", "1") == []
