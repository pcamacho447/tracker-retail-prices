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
      card_programs: ["Oh!", "CMR"],
    }),
  ),
  http.get("*/api/v1/search", ({ request }) => {
    const url = new URL(request.url);
    const sort = url.searchParams.get("sort");
    if (sort === "spread_desc") {
      return HttpResponse.json({
        snapshot_id: "snap-1",
        total: 1,
        page: 1,
        page_size: 8,
        items: [
          {
            trade_item_id: "ti_spread_1",
            slug: "aceite-spread",
            canonical_name: "Aceite Vegetal 1L",
            brand: "Primor",
            department_slug: "abarrotes",
            department_label: "Abarrotes",
            image_thumb_url: null,
            fallback_image_urls: [],
            n_retailers: 3,
            min_selling_cents: 750,
            max_selling_cents: 1050,
            min_effective_cents: 750,
            spread_pct: 40,
            has_card_offer: false,
            has_promo_offer: false,
            has_real_drop: false,
            best_drop_pct: null,
          },
        ],
      });
    }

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
          total_cents: 9800,
          complete: true,
        },
        {
          retailer: "plazavea",
          covered_items: 10,
          missing_items_count: 0,
          total_cents: 10450,
          complete: true,
        },
      ],
      best_split: {
        stores: ["tottus"],
        total_cents: 9800,
      },
      savings_vs_best_single_cents: 0,
      per_item_breakdown: [],
      missing_items: [],
    }),
  ),
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

describe("CompareChainsPage integration (/comparar/$pair)", () => {
  it("renders valid pair head-to-head comparison, spread products, and cross-links", async () => {
    router.update({
      history: createMemoryHistory({ initialEntries: ["/comparar/plaza-vea-vs-tottus"] }),
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );

    expect(
      await screen.findByRole("heading", {
        name: "PlazaVea vs Tottus: comparativa de precios hoy",
      }),
    ).toBeInTheDocument();

    expect(await screen.findByText("S/ 98.00")).toBeInTheDocument();
    expect(screen.getByText("S/ 104.50")).toBeInTheDocument();
    expect(screen.getByText(/Ganador hoy/i)).toBeInTheDocument();
    expect(screen.getByText(/S\/ 6\.50/)).toBeInTheDocument();

    expect(
      await screen.findByText("Productos con mayor diferencia de precio hoy"),
    ).toBeInTheDocument();
    expect(await screen.findByText("Aceite Vegetal 1L")).toBeInTheDocument();

    const otherSection = screen.getByRole("region", { name: "Otras comparativas" });
    expect(within(otherSection).getByRole("link", { name: /Metro vs Tottus/i })).toHaveAttribute(
      "href",
      "/comparar/metro-vs-tottus",
    );
  });

  it("renders clean not-found state for invalid pair slug", async () => {
    router.update({
      history: createMemoryHistory({ initialEntries: ["/comparar/falso-vs-otro"] }),
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );
    await router.navigate({
      to: "/comparar/$pair",
      params: { pair: "falso-vs-otro" },
    });

    expect(
      await screen.findByRole("heading", { name: "Comparativa no encontrada" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ver ranking diario" })).toHaveAttribute(
      "href",
      "/ranking",
    );
  });
});
