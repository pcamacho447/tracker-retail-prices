from __future__ import annotations

from pricing_core.urls import normalize_tottus_product_url

import math

import pytest

from pricing_core.images import select_trade_item_images, to_thumb_url
from pricing_core.money import cents_to_pen, pen_to_cents
from pricing_core.pricing import OfferPricingInput, evaluate_offer_cost
from pricing_core.promos import parse_best_promo_cents, parse_promocion_texto_cents
from pricing_core.slugs import assign_unique_slugs, slugify_text
from scripts.matching.promociones import parse_promocion_texto


def test_money_round_half_up_and_edge_cases() -> None:
    assert pen_to_cents(12.345) == 1235
    assert pen_to_cents(10.0) == 1000
    assert pen_to_cents(None) is None
    assert pen_to_cents(math.nan) is None
    assert pen_to_cents(math.inf) is None
    assert cents_to_pen(1235) == 12.35
    assert cents_to_pen(None) is None


@pytest.mark.parametrize(
    ("texto", "selling_pen"),
    [
        ("Lleva 3 por S/ 12.00", 5.0),
        ("Tag-p2x23.90|otro", 13.5),
        ("2do al 50% de descuento", 10.0),
        ("Tag-p2con40|promo", 10.0),
        ("3x2", 8.0),
        ("2x1", 9.9),
        ("6x5", 4.5),
        ("Sin promo valida", 10.0),
        ("2x1", 0.0),
    ],
)
def test_promo_parity_with_matching_promociones(texto: str, selling_pen: float) -> None:
    ref = parse_promocion_texto(texto, selling_pen)
    sp_cents = pen_to_cents(selling_pen) or 0
    got = parse_promocion_texto_cents(texto, sp_cents)
    if ref is None:
        assert got is None
    else:
        assert got is not None
        assert got.promo_type == ref.tipo_promo
        assert got.min_qty == ref.unidades
        assert got.combo_total_cents == pen_to_cents(ref.precio_total)


def test_parse_best_promo_picks_lowest_unit_cost() -> None:
    best = parse_best_promo_cents(["3x2", "2x1"], 1000)
    assert best is not None
    assert best.promo_type == "2x1"
    assert best.effective_unit_cents == 500


def test_evaluate_offer_cost_non_stackable_and_next_tier_hint() -> None:
    offer = OfferPricingInput(
        selling_price_cents=1000,
        card_price_cents=850,
        card_program="Cencosud",
        promo_type="3x2",
        promo_min_qty=3,
        promo_combo_total_cents=2000,
    )
    # qty=2 without card: normal 2000, hint to add 1 for 3x2 (2000 for 3)
    res_2 = evaluate_offer_cost(offer, qty=2, cards_held=frozenset())
    assert res_2.applied_mechanism == "normal"
    assert res_2.line_total_cents == 2000
    assert res_2.next_tier_hint is not None
    assert res_2.next_tier_hint.kind == "promo_tier"
    assert res_2.next_tier_hint.add_qty == 1
    assert res_2.next_tier_hint.next_total_cents == 2000

    # qty=3 with card: promo (2000) beats card (2550) -> no stacking
    res_3 = evaluate_offer_cost(offer, qty=3, cards_held={"Cencosud"})
    assert res_3.applied_mechanism == "promo"
    assert res_3.line_total_cents == 2000
    assert res_3.next_tier_hint is None

    # qty=1 with card: card (850) beats normal (1000)
    res_1_card = evaluate_offer_cost(offer, qty=1, cards_held={"Cencosud"})
    assert res_1_card.applied_mechanism == "card"
    assert res_1_card.line_total_cents == 850


def test_evaluate_offer_cost_card_savings_hint() -> None:
    offer = OfferPricingInput(
        selling_price_cents=1000,
        card_price_cents=800,
        card_program="Oh!",
    )
    res = evaluate_offer_cost(offer, qty=2, cards_held=frozenset())
    assert res.applied_mechanism == "normal"
    assert res.next_tier_hint is not None
    assert res.next_tier_hint.kind == "card_savings"
    assert res.next_tier_hint.card_program == "Oh!"
    assert res.next_tier_hint.potential_savings_cents == 400


def test_image_thumb_and_priority_relegates_rackcdn() -> None:
    vtex = "https://plazavea.vteximg.com.br/arquivos/ids/33206279/imageUrl_1.jpg?v=123"
    assert (
        to_thumb_url(vtex)
        == "https://plazavea.vteximg.com.br/arquivos/ids/33206279-300-300/imageUrl_1.jpg?v=123"
    )
    # Idempotent
    assert to_thumb_url(to_thumb_url(vtex)) == to_thumb_url(vtex)

    tottus = "https://media.falabella.com.pe/tottusPE/41234241_1/public"
    assert to_thumb_url(tottus) == "https://media.falabella.com.pe/tottusPE/41234241_1/w=300,h=300,fit=pad"

    broken = "https://e39a9f00db6c5bc097f9.ssl.cf1.rackcdn.com/42956122_2.jpg"
    prim, thumb, fallbacks = select_trade_item_images([("tottus", broken), ("plazavea", vtex)])
    assert prim == vtex
    assert thumb == to_thumb_url(vtex)
    assert fallbacks == []


def test_slugify_and_unique_collision_handling() -> None:
    assert slugify_text("Leche Gloria Evaporada Azul 400g Ñ") == "leche-gloria-evaporada-azul-400g-n"
    slugs = assign_unique_slugs([("ti_2", "Arroz Costeño 5kg"), ("ti_1", "Arroz Costeño 5kg")])
    assert slugs["ti_1"] == "arroz-costeno-5kg"
    assert slugs["ti_2"].startswith("arroz-costeno-5kg-")
    assert len(set(slugs.values())) == 2


def test_normalize_tottus_product_url() -> None:
    raw = "https://tottus.falabella.com.pe/tottus-pe/product/113708284/jamonada-especial-suiza-empaque-200-g?exp=tottus"
    expected = "https://www.tottus.com.pe/tottus-pe/articulo/113708284/jamonada-especial-suiza-empaque-200-g/113708285"
    assert normalize_tottus_product_url(raw, "113708285") == expected
    # Idempotent
    assert normalize_tottus_product_url(expected, "113708285") == expected
    # Safe fallback
    assert normalize_tottus_product_url("https://example.com/other", "123") == "https://example.com/other"
    assert normalize_tottus_product_url(None, "123") is None
