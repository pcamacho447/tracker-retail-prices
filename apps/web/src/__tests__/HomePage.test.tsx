import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";

import { router } from "@/router";
import { useBasketStore } from "@/store/basketStore";
import { usePantryStore } from "@/store/pantryStore";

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
  it("lists pantry products outside the catalog page and restocks only audited drops", async () => {
    useBasketStore.getState().clearBasket();
    usePantryStore.getState().addItem({ tradeItemId: "ti_cafe", name: "Café molido", defaultQty: 2 });
    usePantryStore.getState().addItem({ tradeItemId: "ti_pan", name: "Pan integral" });
    server.use(http.get("*/api/v1/products/:id", ({ params }) => {
      const isCoffee = params.id === "ti_cafe";
      return HttpResponse.json({
        trade_item_id: params.id,
        canonical_name: isCoffee ? "Café molido" : "Pan integral",
        fallback_image_urls: [],
        department_slug: "abarrotes",
        department_label: "Abarrotes y Despensa",
        offers: [{
          retailer: "metro",
          selling_price_cents: 800,
          median_30d_cents: 1000,
          n_obs_30d: 10,
          is_fake_discount: !isCoffee,
          availability_status: "in_stock",
        }],
      });
    }));
    router.update({ history: createMemoryHistory({ initialEntries: ["/"] }) });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const user = userEvent.setup();

    try {
      render(<QueryClientProvider client={qc}><RouterProvider router={router} /></QueryClientProvider>);

      await user.click(await screen.findByRole("button", { name: "Mi Despensa (2)" }));
      expect(await screen.findByRole("heading", { name: "Café molido" })).toBeInTheDocument();
      expect(screen.getByRole("heading", { name: "Pan integral" })).toBeInTheDocument();
      expect(screen.queryByRole("heading", { name: "Arroz Extra 5kg" })).not.toBeInTheDocument();

      await user.click(screen.getByRole("button", { name: "Vista lista compacta" }));
      expect(screen.getByRole("button", { name: "Vista lista compacta" })).toHaveAttribute("aria-pressed", "true");
      await user.click(screen.getByRole("button", { name: /Reponer 1 en bajada/ }));
      expect(useBasketStore.getState().items).toMatchObject({ ti_cafe: { qty: 2 } });
      expect(useBasketStore.getState().items.ti_pan).toBeUndefined();
    } finally {
      usePantryStore.setState({ items: {} });
    }
  });

  it("renders discovery mode (trust strip, CategoryStrip, deals, preset banner), hides discovery blocks on search, and toggles CategoryStrip chip", async () => {
    useBasketStore.getState().clearBasket();
    router.update({ history: createMemoryHistory({ initialEntries: ["/"] }) });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );

    expect(
      await screen.findByText(/4 supermercados · 100 productos · 50 comparables/i),
    ).toBeInTheDocument();
    expect(await screen.findByText("Aceite Primor 1L")).toBeInTheDocument();
    expect(screen.getByText(/Mediana 30d:/i)).toBeInTheDocument();
    expect(
      screen.getByText(/¿Compras de la semana\? Prueba una canasta lista en 1 clic/i),
    ).toBeInTheDocument();

    const categoryNav = screen.getByRole("navigation", { name: "Categorías del catálogo" });
    expect(
      within(categoryNav).getByRole("button", { name: /Abarrotes y Despensa/i }),
    ).toBeInTheDocument();

    const input = screen.getByRole("searchbox", { name: "Buscar productos" });
    await userEvent.type(input, "palta{Enter}");
    expect(await screen.findByText("Palta Hass (palta)")).toBeInTheDocument();
    expect(screen.getByText("S/ 8.90")).toBeInTheDocument();
    expect(screen.getByText("Tarjeta/promo: S/ 7.50")).toBeInTheDocument();
    expect(router.state.location.search.q).toBe("palta");

    // Discovery blocks hide once search is active
    expect(screen.queryByText("Bajadas reales de hoy")).not.toBeInTheDocument();
    expect(
      screen.queryByText(/¿Compras de la semana\? Prueba una canasta lista en 1 clic/i),
    ).not.toBeInTheDocument();

    // Add to list transitions card action to inline stepper and stores name
    const addButtons = screen.getAllByRole("button", { name: /^Lista$/i });
    await userEvent.click(addButtons[0]);
    expect(useBasketStore.getState().items.ti_palta.qty).toBe(1);
    expect(useBasketStore.getState().items.ti_palta.name).toBe("Palta Hass (palta)");
    expect(
      screen.getByRole("button", { name: "Aumentar cantidad de Palta Hass (palta)" }),
    ).toBeInTheDocument();

    // Department filter chip in CategoryStrip resolves human label from meta
    await userEvent.click(
      within(categoryNav).getByRole("button", { name: /Abarrotes y Despensa/i }),
    );
    expect(await screen.findByText("Depto: Abarrotes y Despensa")).toBeInTheDocument();

    // Clicking active chip again deselects department
    await userEvent.click(
      within(categoryNav).getByRole("button", { name: /Abarrotes y Despensa/i }),
    );
    expect(screen.queryByText("Depto: Abarrotes y Despensa")).not.toBeInTheDocument();
  });
});
