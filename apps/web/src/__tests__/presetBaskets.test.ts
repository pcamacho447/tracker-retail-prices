import { afterEach, describe, expect, it, vi } from "vitest";

import * as apiClient from "@/api/client";
import type { SearchResponse } from "@/api/client";
import { resolvePresetBasket } from "@/lib/presetBaskets";

function makeSearchResponse(
  id: string,
  name: string,
): SearchResponse {
  return {
    snapshot_id: "snap-1",
    total: 1,
    page: 1,
    page_size: 1,
    items: [
      {
        trade_item_id: id,
        slug: id,
        canonical_name: name,
        brand: "Marca",
        department_slug: "abarrotes",
        department_label: "Abarrotes",
        image_thumb_url: null,
        fallback_image_urls: [],
        n_retailers: 2,
        min_selling_cents: 500,
        max_selling_cents: 600,
        min_effective_cents: 500,
        spread_pct: 20,
        has_card_offer: false,
        has_promo_offer: false,
        has_real_drop: false,
        best_drop_pct: null,
      },
    ],
  };
}

describe("presetBaskets", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("resolves preset terms using fetchSearch and falls back to only_comparable=false when empty", async () => {
    const spy = vi.spyOn(apiClient, "fetchSearch").mockImplementation(async (params) => {
      if (params.q === "café" && params.only_comparable === true) {
        return {
          snapshot_id: "snap-1",
          total: 0,
          page: 1,
          page_size: 1,
          items: [],
        };
      }
      if (params.q === "café" && params.only_comparable === false) {
        return makeSearchResponse("ti_cafe_fallback", "Café Pasado 250g");
      }
      return makeSearchResponse(`ti_${params.q}`, `Producto ${params.q}`);
    });

    const entries = await resolvePresetBasket("desayuno");

    expect(entries).toHaveLength(6);
    expect(entries).toContainEqual({
      id: "ti_leche evaporada",
      qty: 2,
      name: "Producto leche evaporada",
    });
    expect(entries).toContainEqual({
      id: "ti_cafe_fallback",
      qty: 1,
      name: "Café Pasado 250g",
    });

    expect(spy).toHaveBeenCalledWith({
      q: "café",
      only_comparable: true,
      page_size: 1,
    });
    expect(spy).toHaveBeenCalledWith({
      q: "café",
      only_comparable: false,
      page_size: 1,
    });
  });
});
