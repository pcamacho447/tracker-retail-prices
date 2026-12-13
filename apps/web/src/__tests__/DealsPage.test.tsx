import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, createRouter, RouterProvider } from "@tanstack/react-router";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type { FakeDiscountHighlight } from "@/api/client";
import { router as appRouter } from "@/router";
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

const TRAP: FakeDiscountHighlight = {
  trade_item_id: "ti_trap",
  slug: "atun-en-aceite",
  canonical_name: "Atún en aceite",
  brand: null,
  retailer: "plazavea",
  department_slug: "abarrotes",
  image_thumb_url: null,
  selling_price_cents: 990,
  list_price_cents: 1800,
  median_30d_cents: 990,
  advertised_discount_pct: 45,
  delta_vs_median_30d_pct: 0,
  inflated_gap_cents: 810,
  availability_status: "in_stock",
  data_dt: "2026-12-08",
};

const dealRequests: URLSearchParams[] = [];
const trapRequests: URLSearchParams[] = [];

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
  http.get("*/api/v1/deals/highlights", () =>
    HttpResponse.json({
      snapshot_id: "snap-1",
      data_dt: "2026-12-08",
      hallazgo: DEALS_FIXTURE[0],
      trampa: TRAP,
    }),
  ),
  http.get("*/api/v1/ranking/chains", () =>
    HttpResponse.json({
      snapshot_id: "snap-1",
      data_dt: "2026-12-08",
      comparable_items: 2,
      shared_items: 1,
      items: [
        { retailer: "tottus", covered_items: 2, coverage_pct: 100, total_cents: 790, index_base_100: 100 },
        { retailer: "plazavea", covered_items: 1, coverage_pct: 50, total_cents: 850, index_base_100: 107.59 },
      ],
    }),
  ),
  http.get("*/api/v1/deals", ({ request }) => {
    const params = new URL(request.url).searchParams;
    dealRequests.push(params);
    const retailer = params.get("retailer");
    const department = params.get("department");
    const sort = params.get("sort");
    const dealTier = params.get("deal_tier");
    const page = Number(params.get("page") ?? 1);
    const pageSize = Number(params.get("page_size") ?? 24);

    let filtered = [...DEALS_FIXTURE];
    if (retailer) {
      filtered = filtered.filter((d) => d.retailer === retailer);
    }
    if (department) {
      filtered = filtered.filter((d) => d.department_slug === department);
    }
    if (dealTier) {
      filtered = filtered.filter((d) => d.deal_tier === dealTier);
    }
    if (sort === "savings_desc") {
      filtered.sort((a, b) => b.savings_vs_median_cents - a.savings_vs_median_cents);
    }

    return HttpResponse.json({
      snapshot_id: "snap-1",
      total: filtered.length,
      page,
      page_size: pageSize,
      items: filtered.slice((page - 1) * pageSize, page * pageSize),
    });
  }),
  http.get("*/api/v1/deals/traps", ({ request }) => {
    const params = new URL(request.url).searchParams;
    trapRequests.push(params);
    const page = Number(params.get("page") ?? 1);
    const pageSize = Number(params.get("page_size") ?? 24);
    return HttpResponse.json({
      snapshot_id: "snap-1",
      data_dt: "2026-12-08",
      total: 25,
      page,
      page_size: pageSize,
      items: page === 1 ? [TRAP] : [
        { ...TRAP, trade_item_id: "ti_trap_second", canonical_name: "Conserva de durazno" },
      ],
    });
  }),
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
beforeEach(() => {
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  useBasketStore.getState().clearBasket();
  dealRequests.length = 0;
  trapRequests.length = 0;
});
afterEach(() => {
  server.resetHandlers();
  vi.restoreAllMocks();
});
afterAll(() => server.close());

function renderDeals(entry = "/ofertas") {
  const router = createRouter({
    routeTree: appRouter.routeTree,
    history: createMemoryHistory({ initialEntries: [entry] }),
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return router;
}

describe("DealsPage integration (/ofertas)", () => {
  it("uses server-side minimum and savings queries, filters by chain and department, and adds a deal to the list", async () => {
    const user = userEvent.setup();
    renderDeals();
    expect(
      await screen.findByRole("heading", { name: /Ofertas y bajadas reales verificadas/i }),
    ).toBeInTheDocument();
    const offers = () => within(screen.getByRole("tabpanel"));
    expect(await offers().findByRole("link", { name: "Aceite Primor 1L" })).toBeInTheDocument();
    expect(offers().getByRole("link", { name: "Leche Gloria Pack x6" })).toBeInTheDocument();

    const minimum = screen.getByRole("tab", { name: "Mínimo 30 días" });
    await user.click(minimum);
    expect(await offers().findByRole("link", { name: "Aceite Primor 1L" })).toBeInTheDocument();
    expect(offers().queryByRole("link", { name: "Leche Gloria Pack x6" })).not.toBeInTheDocument();
    expect(dealRequests.some((params) => params.get("deal_tier") === "new_low")).toBe(true);
    expect(minimum).toHaveAttribute("aria-selected", "true");

    await user.keyboard("{ArrowRight}{Enter}");
    expect(await offers().findByRole("link", { name: "Leche Gloria Pack x6" })).toBeInTheDocument();
    expect(dealRequests.some((params) => params.get("sort") === "savings_desc")).toBe(true);
    expect(offers().getAllByRole("article")[0]).toHaveTextContent("Leche Gloria Pack x6");

    await user.click(screen.getByRole("button", { name: /^Filtrar ofertas de Tottus/ }));
    expect(await offers().findByRole("link", { name: "Leche Gloria Pack x6" })).toBeInTheDocument();
    expect(offers().queryByRole("link", { name: "Aceite Primor 1L" })).not.toBeInTheDocument();
    expect(dealRequests.some((params) => params.get("retailer") === "tottus")).toBe(true);

    await user.click(screen.getByRole("button", { name: "Ofertas de Tottus, quitar filtro de cadena" }));
    await user.click(screen.getByRole("button", { name: "Abarrotes y Despensa" }));
    expect(await offers().findByRole("link", { name: "Aceite Primor 1L" })).toBeInTheDocument();
    expect(offers().queryByRole("link", { name: "Leche Gloria Pack x6" })).not.toBeInTheDocument();
    expect(dealRequests.some((params) => params.get("department") === "abarrotes")).toBe(true);

    await user.click(offers().getByRole("button", { name: "+ Lista" }));
    expect(useBasketStore.getState().items.ti_deal_low.qty).toBe(1);
    expect(useBasketStore.getState().items.ti_deal_low.name).toBe("Aceite Primor 1L");
  });

  it("shows both real editorial highlights and pages inflated offers using the URL filters", async () => {
    const user = userEvent.setup();
    const router = renderDeals("/ofertas?department=abarrotes&retailer=plazavea");
    const highlights = within(await screen.findByRole("region", { name: "Hallazgo y trampa de la semana" }));
    expect(await highlights.findByRole("heading", { name: /Aceite Primor 1L/ })).toBeInTheDocument();
    expect(highlights.getByRole("heading", { name: /Atún en aceite/ })).toBeInTheDocument();
    expect(highlights.getByRole("link", { name: /Ver gráfico/i })).toHaveAttribute("href", "/producto/ti_deal_low");
    expect(highlights.getByRole("link", { name: /Ver historial/i })).toHaveAttribute("href", "/producto/ti_trap");

    await user.click(highlights.getByRole("button", { name: "Ver todas las trampas" }));
    const offers = () => within(screen.getByRole("tabpanel"));
    expect(await offers().findByRole("link", { name: "PlazaVea Atún en aceite" })).toBeInTheDocument();
    expect(offers().getByText(/45% anunciado/)).toBeInTheDocument();
    expect(offers().getByText(/Mediana 30d · S\/ 9.90/)).toBeInTheDocument();

    await user.click(offers().getByRole("button", { name: "Siguiente" }));
    expect(await offers().findByRole("link", { name: "PlazaVea Conserva de durazno" })).toBeInTheDocument();
    expect(offers().queryByRole("link", { name: "PlazaVea Atún en aceite" })).not.toBeInTheDocument();
    expect(offers().getByRole("button", { name: "Siguiente" })).toBeDisabled();
    expect(router.state.location.search).toMatchObject({ page: 2, tab: "traps", retailer: "plazavea", department: "abarrotes" });
    expect(trapRequests.some((params) => params.get("page") === "2"
      && params.get("retailer") === "plazavea"
      && params.get("department") === "abarrotes")).toBe(true);
  });
});
