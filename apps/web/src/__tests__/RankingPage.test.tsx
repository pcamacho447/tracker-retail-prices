import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { render, screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";

import { router } from "@/router";

const server = setupServer(
  http.get("*/api/v1/meta", () =>
    HttpResponse.json({
      snapshot_id: "snap-1",
      data_dt: "2026-12-08",
      trade_items: 100,
      comparable_2plus: 50,
      departments: [{ slug: "abarrotes", label: "Abarrotes", count: 40 }],
      card_programs: ["Oh!", "CMR", "Cencosud"],
    }),
  ),
  http.get("*/api/v1/search", ({ request }) => {
    const url = new URL(request.url);
    const q = url.searchParams.get("q") ?? "item";
    return HttpResponse.json({
      snapshot_id: "snap-1",
      total: 1,
      page: 1,
      page_size: 1,
      items: [
        {
          trade_item_id: `ti_${q}`,
          slug: `slug-${q}`,
          canonical_name: `Producto ${q}`,
          brand: "Marca",
          department_slug: "abarrotes",
          department_label: "Abarrotes",
          image_thumb_url: null,
          fallback_image_urls: [],
          n_retailers: 4,
          min_selling_cents: 500,
          max_selling_cents: 650,
          min_effective_cents: 500,
          spread_pct: 30,
          has_card_offer: false,
          has_promo_offer: false,
          has_real_drop: false,
          best_drop_pct: null,
        },
      ],
    });
  }),
  http.post("*/api/v1/basket/optimize", () =>
    HttpResponse.json({
      snapshot_id: "snap-1",
      data_dt: "2026-12-08",
      single_store_ranking: [
        {
          retailer: "tottus",
          covered_items: 10,
          missing_items_count: 0,
          total_cents: 10000,
          complete: true,
        },
        {
          retailer: "plazavea",
          covered_items: 10,
          missing_items_count: 0,
          total_cents: 10550,
          complete: true,
        },
        {
          retailer: "metro",
          covered_items: 10,
          missing_items_count: 0,
          total_cents: 11000,
          complete: true,
        },
        {
          retailer: "wong",
          covered_items: 9,
          missing_items_count: 1,
          total_cents: 12000,
          complete: false,
        },
      ],
      best_split: {
        stores: ["tottus", "plazavea"],
        total_cents: 9500,
      },
      savings_vs_best_single_cents: 500,
      per_item_breakdown: [],
      missing_items: [],
    }),
  ),
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

describe("RankingPage integration (/ranking)", () => {
  it("computes live ranking from canasta-basica, renders #1 winner, 4 chains, CTA, and 1v1 links", async () => {
    router.update({ history: createMemoryHistory({ initialEntries: ["/ranking"] }) });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );

    expect(
      await screen.findByRole("heading", {
        name: /¿Qué supermercado está más barato hoy en Perú\?/i,
      }),
    ).toBeInTheDocument();

    expect(await screen.findByText("#1 Más barato hoy")).toBeInTheDocument();
    expect(screen.getAllByText("S/ 100.00").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("+S/ 5.50 (+5.5%)")).toBeInTheDocument();
    expect(screen.getByText("+S/ 10.00 (+10.0%)")).toBeInTheDocument();
    expect(screen.getByText("+S/ 20.00 (+20.0%)")).toBeInTheDocument();

    const cta = screen.getByRole("link", { name: /Cargar esta canasta en Mi Lista/i });
    expect(cta).toHaveAttribute("href", "/lista?preset=canasta-basica");

    const pairsSection = screen.getByRole("region", { name: "Comparativas cara a cara" });
    expect(within(pairsSection).getByRole("link", { name: /PlazaVea vs Tottus/i })).toHaveAttribute(
      "href",
      "/comparar/plaza-vea-vs-tottus",
    );
  });
});
