import { describe, expect, it } from "vitest";

import type { BasketOptimizeResponse } from "@/api/client";
import {
  buildWhatsAppSharePayload,
  parseBasketFromQuery,
  serializeBasketToQuery,
} from "@/lib/whatsappShare";

describe("whatsappShare", () => {
  it("serializes and parses ?items= and ?cards= compactly with clamping", () => {
    const query = serializeBasketToQuery(
      {
        ti_1: { qty: 2, addedAt: "2026-12-09T00:00:00Z", name: "Arroz" },
        ti_2: { qty: 150, addedAt: "2026-12-09T00:00:00Z" },
      },
      { oh: true, cmr: false, cencosud: true },
    );

    expect(query.items).toBe("ti_1:2,ti_2:99");
    expect(query.cards).toBe("oh,cencosud");

    const parsed = parseBasketFromQuery("ti_1:2,ti_2:150,ti_bad:0,,ti_1:1", "oh,cencosud");
    expect(parsed.entries).toEqual([
      { id: "ti_1", qty: 3 },
      { id: "ti_2", qty: 99 },
    ]);
    expect(parsed.hasCardsParam).toBe(true);
    expect(parsed.cards).toEqual({ oh: true, cmr: false, cencosud: true });

    const withoutCards = parseBasketFromQuery("ti_solo", undefined);
    expect(withoutCards.entries).toEqual([{ id: "ti_solo", qty: 1 }]);
    expect(withoutCards.hasCardsParam).toBe(false);
  });

  it("builds WhatsApp share payload with store subtotals, savings, and shareUrl", () => {
    const data: BasketOptimizeResponse = {
      snapshot_id: "snap-1",
      data_dt: "2026-12-09",
      single_store_ranking: [
        {
          retailer: "plazavea",
          covered_items: 2,
          missing_items_count: 0,
          total_cents: 2590,
          complete: true,
        },
      ],
      best_split: {
        stores: ["metro", "tottus"],
        total_cents: 2150,
        delivery_cost_cents: 0,
        net_total_cents: 2150,
      },
      savings_vs_best_single_cents: 440,
      net_savings_vs_best_single_cents: 440,
      split_recommended: true,
      per_item_breakdown: [
        {
          trade_item_id: "ti_arroz",
          slug: "arroz-extra-5kg",
          canonical_name: "Arroz Extra 5kg",
          retailer: "metro",
          qty: 1,
          applied_mechanism: "normal",
          unit_effective_cents: 1550,
          line_total_cents: 1550,
          savings_vs_normal_cents: 0,
          warnings: [],
          next_tier_hint: null,
        },
        {
          trade_item_id: "ti_leche",
          slug: "leche-gloria",
          canonical_name: "Leche Gloria 400g",
          retailer: "tottus",
          qty: 2,
          applied_mechanism: "promo",
          unit_effective_cents: 300,
          line_total_cents: 600,
          savings_vs_normal_cents: 100,
          warnings: [],
          next_tier_hint: null,
        },
      ],
      missing_items: [],
    };

    const payload = buildWhatsAppSharePayload(data, "https://canastape.com/", {
      oh: false,
      cmr: true,
      cencosud: false,
    });

    expect(payload.shareUrl).toBe(
      "https://canastape.com/lista?items=ti_arroz:1,ti_leche:2&cards=cmr",
    );
    expect(payload.text).toContain("Metro");
    expect(payload.text).toContain("S/ 15.50");
    expect(payload.text).toContain("Tottus");
    expect(payload.text).toContain("S/ 6.00");
    expect(payload.text).toContain("S/ 21.50");
    expect(payload.text).toContain("S/ 4.40");
    expect(payload.text).toContain(payload.shareUrl);
    expect(payload.whatsappUrl.startsWith("https://wa.me/?text=")).toBe(true);
    expect(decodeURIComponent(payload.whatsappUrl.replace("https://wa.me/?text=", ""))).toBe(
      payload.text,
    );

    const deliveryData = {
      ...data,
      best_split: { ...data.best_split, delivery_cost_cents: 300, net_total_cents: 2450 },
      net_savings_vs_best_single_cents: 140,
    };
    const cards = { oh: false, cmr: true, cencosud: false };
    const withDelivery = buildWhatsAppSharePayload(deliveryData, "https://canastape.com/", cards, {
      includeDelivery: true,
    });
    expect(withDelivery.text).toContain("*Total estimado:* S/ 24.50");
    expect(withDelivery.text).toContain("Incluye S/ 3.00 de envío o movilidad adicional.");
    expect(withDelivery.text).toContain("*Ahorro neto frente a una tienda:* S/ 1.40");

    const partial = buildWhatsAppSharePayload({
      ...deliveryData,
      missing_items: [{ trade_item_id: "ti_sin_precio", qty: 1, substitutes: [] }],
    }, "https://canastape.com/", cards, { includeDelivery: true });
    expect(partial.text).toContain("*Subtotal con cobertura parcial:* S/ 24.50");
    expect(partial.text).toContain("2 de 3 productos cotizados.");
    expect(partial.text).not.toContain("Ahorro neto");
    expect(partial.shareUrl).toContain("ti_sin_precio:1");
  });
});
