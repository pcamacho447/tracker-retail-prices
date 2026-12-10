import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";

import { router } from "@/router";
import { useBasketStore } from "@/store/basketStore";

const DEALS_FIXTURE = [
  {
    trade_item_id: "ti_deal_low",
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
    n_obs_30d: 18,
    drop_vs_median_pct: -16.8,
    savings_vs_median_cents: 160,
    is_cross_retailer_best: true,
    is_new_30d_low: true,
    deal_tier: "new_low",
  },
  {
    trade_item_id: "ti_deal_promo",
    slug: "leche-gloria-pack",
    retailer: "tottus",
    canonical_name: "Leche Gloria Pack x6",
    brand: "Gloria",
    department_slug: "lacteos-y-huevos",
    image_thumb_url: null,
    availability_status: "listed_unknown",
    es_fmcg_core: true,
    n_retailers: 4,
    selling_price_cents: 2150,
    list_price_cents: 2490,
    card_price_cents: null,
    card_program: null,
    median_30d_cents: 2450,
    n_obs_30d: 22,
    drop_vs_median_pct: -12.2,
    savings_vs_median_cents: 300,
    is_cross_retailer_best: true,
    is_new_30d_low: false,
    deal_tier: "return_to_promo",
  },
];

const server = setupServer(
  http.get("*/api/v1/meta", () =>
    HttpResponse.json({
      snapshot_id: "snap-1",
      data_dt: "2026-12-08",
      trade_items: 100,
      comparable_2plus: 50,
      departments: [
        { slug: "abarrotes", label: "Abarrotes y Despensa", count: 40 },
        { slug: "lacteos-y-huevos", label: "Lácteos y Huevos", count: 25 },
      ],
      card_programs: ["Oh!", "CMR", "Cencosud"],
    }),
  ),
  http.get("*/api/v1/deals", ({ request }) => {
    const url = new URL(request.url);
    const retailer = url.searchParams.get("retailer");
    const department = url.searchParams.get("department");
    const sort = url.searchParams.get("sort");

    let filtered = [...DEALS_FIXTURE];
    if (retailer) {
      filtered = filtered.filter((d) => d.retailer === retailer);
    }
    if (department) {
      filtered = filtered.filter((d) => d.department_slug === department);
    }
    if (sort === "savings_desc") {
      filtered.sort((a, b) => b.savings_vs_median_cents - a.savings_vs_median_cents);
    }

    return HttpResponse.json({
      snapshot_id: "snap-1",
      total: filtered.length,
      page: 1,
      page_size: 24,
      items: filtered,
    });
  }),
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
beforeEach(() => {
  useBasketStore.getState().clearBasket();
});
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

describe("DealsPage integration (/ofertas)", () => {
  it("renders tabs, retailer and department filters, real deals, and adds to basket", async () => {
    router.update({ history: createMemoryHistory({ initialEntries: ["/ofertas"] }) });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );

    expect(
      await screen.findByRole("heading", { name: /Ofertas y bajadas reales verificadas/i }),
    ).toBeInTheDocument();
    expect(await screen.findByText("Aceite Primor 1L")).toBeInTheDocument();
    expect(screen.getByText("Leche Gloria Pack x6")).toBeInTheDocument();

    expect(screen.getByRole("tab", { name: "Bajadas reales de hoy" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Mínimo 30 días" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Mayor ahorro en S/" })).toBeInTheDocument();

    // Switch to Mínimo 30 días tab -> filters out non-new_low
    await userEvent.click(screen.getByRole("tab", { name: "Mínimo 30 días" }));
    expect(await screen.findByText("Aceite Primor 1L")).toBeInTheDocument();
    expect(screen.queryByText("Leche Gloria Pack x6")).not.toBeInTheDocument();

    // Switch back to all and filter by retailer Tottus
    await userEvent.click(screen.getByRole("tab", { name: "Bajadas reales de hoy" }));
    await userEvent.click(screen.getByRole("button", { name: "Tottus" }));
    expect(await screen.findByText("Leche Gloria Pack x6")).toBeInTheDocument();
    expect(screen.queryByText("Aceite Primor 1L")).not.toBeInTheDocument();

    // Reset retailer to Todos and filter by department abarrotes
    await userEvent.click(screen.getByRole("button", { name: "Todos" }));
    await userEvent.selectOptions(screen.getByLabelText("Departamento"), "abarrotes");
    expect(await screen.findByText("Aceite Primor 1L")).toBeInTheDocument();
    expect(screen.queryByText("Leche Gloria Pack x6")).not.toBeInTheDocument();

    // Add to basket
    await userEvent.click(screen.getByRole("button", { name: /\+ Lista/i }));
    expect(useBasketStore.getState().items.ti_deal_low.qty).toBe(1);
    expect(useBasketStore.getState().items.ti_deal_low.name).toBe("Aceite Primor 1L");
  });
});
