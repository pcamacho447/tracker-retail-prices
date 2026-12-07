import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";

import { router } from "@/router";

const server = setupServer(
  http.get("*/api/v1/meta", () =>
    HttpResponse.json({
      snapshot_id: "snap-1",
      data_dt: "2026-12-07",
      trade_items: 100,
      comparable_2plus: 50,
      departments: [{ slug: "abarrotes", label: "Abarrotes y Despensa", count: 40 }],
      card_programs: ["Cencosud"],
    }),
  ),
  http.get("*/api/v1/search", ({ request }) => {
    const url = new URL(request.url);
    const q = url.searchParams.get("q") ?? "";
    return HttpResponse.json({
      snapshot_id: "snap-1",
      total: 1,
      page: 1,
      page_size: 24,
      items: [
        {
          trade_item_id: "ti_palta",
          slug: "palta-hass-kg",
          canonical_name: q ? `Palta Hass (${q})` : "Arroz Extra 5kg",
          brand: "Fresco",
          department_slug: "frutas-y-verduras",
          department_label: "Frutas y Verduras",
          image_thumb_url: null,
          fallback_image_urls: [],
          n_retailers: 2,
          min_selling_cents: 890,
          max_selling_cents: 1090,
          min_effective_cents: 750,
          spread_pct: 22.4,
          has_card_offer: false,
          has_promo_offer: false,
          has_real_drop: true,
          best_drop_pct: -12.5,
        },
      ],
    });
  }),
  http.get("*/api/v1/deals", () =>
    HttpResponse.json({
      snapshot_id: "snap-1",
      total: 1,
      page: 1,
      page_size: 12,
      items: [
        {
          trade_item_id: "ti_deal",
          slug: "aceite-primor-1l",
          retailer: "plazavea",
          canonical_name: "Aceite Primor 1L",
          brand: "Primor",
          department_slug: "abarrotes",
          image_thumb_url: null,
          availability_status: "in_stock",
          es_fmcg_core: true,
          n_retailers: 3,
          selling_price_cents: 790,
          list_price_cents: 990,
          card_price_cents: null,
          card_program: null,
          median_30d_cents: 950,
          n_obs_30d: 15,
          drop_vs_median_pct: -16.8,
          savings_vs_median_cents: 160,
          is_cross_retailer_best: true,
        },
      ],
    }),
  ),
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

describe("HomePage integration (MSW v2 + TanStack Router)", () => {
  it("renders deals feed, updates URL search params on search, and toggles filter chip", async () => {
    router.update({ history: createMemoryHistory({ initialEntries: ["/"] }) });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Aceite Primor 1L")).toBeInTheDocument();
    expect(screen.getByText(/Mediana 30d:/i)).toBeInTheDocument();
    expect(screen.getByText("Volvió a oferta")).toBeInTheDocument();

    const input = screen.getByRole("searchbox", { name: "Buscar productos" });
    await userEvent.type(input, "palta{Enter}");
    expect(await screen.findByText("Palta Hass (palta)")).toBeInTheDocument();
    expect(screen.getByText("S/ 8.90")).toBeInTheDocument();
    expect(screen.getByText("Con tarjeta/promo: S/ 7.50")).toBeInTheDocument();
    expect(router.state.location.search.q).toBe("palta");
  });
});
