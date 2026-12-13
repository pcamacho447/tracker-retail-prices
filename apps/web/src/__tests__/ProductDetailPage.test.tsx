import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { router } from "@/router";
import { useAlertsStore } from "@/store/alertsStore";
import { useBasketStore } from "@/store/basketStore";
import { useFavoritesStore } from "@/store/favoritesStore";
import { usePantryStore } from "@/store/pantryStore";

const server = setupServer(
  http.get("*/api/v1/meta", () =>
    HttpResponse.json({
      snapshot_id: "snap-1",
      data_dt: "2026-12-07",
      trade_items: 100,
      comparable_2plus: 50,
      departments: [{ slug: "abarrotes", label: "Abarrotes", count: 40 }],
      card_programs: ["Cencosud"],
    }),
  ),
  http.get("*/api/v1/products/ti_1", () =>
    HttpResponse.json({
      snapshot_id: "snap-1",
      data_dt: "2026-12-07",
      trade_item_id: "ti_1",
      slug: "arroz-extra-5kg",
      canonical_name: "Arroz Extra 5kg",
      brand: "Costeño",
      department_slug: "abarrotes",
      department_label: "Abarrotes",
      primary_gtin: "775000000001",
      image_url: null,
      image_thumb_url: null,
      fallback_image_urls: [],
      comparison_group_id: "grp-1",
      offers: [
        {
          retailer: "wong",
          sku_id: "w-1",
          raw_name: "Arroz Extra 5kg",
          product_url: "https://wong.example/1",
          availability_status: "out_of_stock",
          selling_price_cents: 1890,
          list_price_cents: null,
          card_price_cents: null,
          card_program: null,
          promo_type: null,
          promo_min_qty: null,
          promo_combo_total_cents: null,
          promo_effective_unit_cents: null,
          promo_raw_labels: [],
          unit_price_pen: 3.78,
          unit_measure: "kg",
          median_30d_cents: 1990,
          prev_min_30d_cents: 1890,
          n_obs_30d: 20,
          delta_vs_median_30d_pct: -5,
          is_fake_discount: false,
        },
        {
          retailer: "plazavea",
          sku_id: "pv-1",
          raw_name: "Arroz Extra 5kg",
          product_url: "https://pv.example/1",
          availability_status: "in_stock",
          selling_price_cents: 2290,
          list_price_cents: 2690,
          card_price_cents: 2090,
          card_program: "Oh!",
          promo_type: null,
          promo_min_qty: null,
          promo_combo_total_cents: null,
          promo_effective_unit_cents: null,
          promo_raw_labels: [],
          unit_price_pen: 4.58,
          unit_measure: "kg",
          median_30d_cents: 2290,
          prev_min_30d_cents: 2190,
          n_obs_30d: 25,
          delta_vs_median_30d_pct: 0,
          is_fake_discount: true,
        },
        {
          retailer: "metro",
          sku_id: "m-1",
          raw_name: "Arroz Extra 5kg",
          product_url: "https://metro.example/1",
          availability_status: "in_stock",
          selling_price_cents: 1990,
          list_price_cents: null,
          card_price_cents: null,
          card_program: null,
          promo_type: null,
          promo_min_qty: null,
          promo_combo_total_cents: null,
          promo_effective_unit_cents: null,
          promo_raw_labels: [],
          unit_price_pen: 3.98,
          unit_measure: "kg",
          median_30d_cents: 2050,
          prev_min_30d_cents: 1990,
          n_obs_30d: 18,
          delta_vs_median_30d_pct: -2.9,
          is_fake_discount: false,
        },
      ],
    }),
  ),
  http.get("*/api/v1/products/ti_1/history", () =>
    HttpResponse.json({
      snapshot_id: "snap-1",
      trade_item_id: "ti_1",
      events: [],
    }),
  ),
  http.get("*/api/v1/products/ti_1/equivalents", ({ request }) => {
    if (new URL(request.url).searchParams.get("exclude_self") !== "true") {
      return new HttpResponse(null, { status: 400 });
    }
    return HttpResponse.json({
      snapshot_id: "snap-1",
      trade_item_id: "ti_1",
      comparison_group_id: "grp-1",
      comparison_unit: "kg",
      group_description: "Arroz en bolsa 5kg",
      items: [
        {
          rank_in_group: 1,
          trade_item_id: "ti_eq_1",
          retailer: "tottus",
          brand: "Paisana",
          canonical_name: "Arroz Paisana 5kg",
          image_thumb_url: null,
          selling_price_cents: 1850,
          unit_price_pen: 3.7,
          gap_vs_cheapest_pct: 4.5,
          availability_status: "in_stock",
        },
        {
          rank_in_group: 2,
          trade_item_id: "ti_eq_2",
          retailer: "wong",
          canonical_name: "Arroz agotado 5kg",
          selling_price_cents: 1500,
          unit_price_pen: 3,
          gap_vs_cheapest_pct: -10,
          availability_status: "out_of_stock",
        },
      ],
    });
  }),
);

beforeAll(() => {
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    disconnect() {}
  });
  server.listen({ onUnhandledRequest: "error" });
});
beforeEach(() => {
  useBasketStore.getState().clearBasket();
  useBasketStore.setState({ cards: { oh: false, cmr: false, cencosud: false } });
  useFavoritesStore.getState().clearFavorites();
  useAlertsStore.getState().clearAlerts();
  usePantryStore.setState({ items: {} });
});
afterEach(() => server.resetHandlers());
afterAll(() => {
  server.close();
  vi.unstubAllGlobals();
});

describe("ProductDetailPage integration (MSW v2)", () => {
  it("refreshes equivalent prices when the wallet changes", async () => {
    const requestedCards: string[][] = [];
    server.use(http.get("*/api/v1/products/ti_1/equivalents", ({ request }) => {
      const cards = new URL(request.url).searchParams.getAll("cards_held");
      requestedCards.push(cards);
      const hasCard = cards.includes("CMR");
      return HttpResponse.json({
        snapshot_id: "snap-1",
        trade_item_id: "ti_1",
        comparison_group_id: "grp-1",
        comparison_unit: "kg",
        items: [{
          rank_in_group: 1,
          trade_item_id: "ti_eq_1",
          retailer: "tottus",
          brand: "Paisana",
          canonical_name: "Arroz alternativo 5kg",
          selling_price_cents: 1850,
          card_price_cents: 1600,
          card_program: "CMR",
          effective_price_cents: hasCard ? 1600 : 1850,
          unit_price_pen: 3.7,
          gap_vs_cheapest_pct: hasCard ? 0 : 4.5,
          availability_status: "in_stock",
        }],
      });
    }));
    router.update({ history: createMemoryHistory({ initialEntries: ["/producto/ti_1"] }) });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><RouterProvider router={router} /></QueryClientProvider>);

    const section = within(await screen.findByRole("region", { name: "Alternativas del mismo grupo" }));
    expect(section.getByText("S/ 18.50")).toBeVisible();
    expect(section.getByText("Paisana")).toBeVisible();
    expect(section.queryByText("Con tarjeta CMR")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Ingresar a Cuenta" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "CMR" }));
    await userEvent.click(screen.getByRole("button", { name: "Cerrar cuenta" }));
    const updatedSection = within(await screen.findByRole("region", { name: "Alternativas del mismo grupo" }));
    expect(updatedSection.getByText("S/ 16.00")).toBeVisible();
    expect(updatedSection.getByText("S/ 3.20 / kg")).toBeVisible();
    expect(updatedSection.getByText("Con tarjeta CMR")).toBeVisible();
    expect(updatedSection.getByText("Menor precio unitario")).toBeVisible();
    expect(requestedCards).toEqual([[], ["CMR"]]);
  });

  it("shows fake discount verdict, best available offer badge, list_price_cents, diff, and equivalents gap", async () => {
    useBasketStore.getState().clearBasket();
    router.update({
      history: createMemoryHistory({ initialEntries: ["/producto/ti_1"] }),
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Arroz Extra 5kg")).toBeInTheDocument();
    expect(screen.getByText("Posible oferta inflada detectada")).toBeInTheDocument();
    expect(screen.getAllByText("Actualizado 07 dic 2026").length).toBeGreaterThanOrEqual(1);

    // Best price badge is on metro (cheapest available), not wong (out_of_stock)
    expect(screen.getAllByText("Mejor precio").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("S/ 26.90").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Oferta inflada").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("+S/ 1.00").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("+S/ 4.00").length).toBeGreaterThanOrEqual(1);

    // Equivalents section with gap_vs_cheapest_pct and addItem with canonical_name
    expect(await screen.findByText("Arroz Paisana 5kg")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Alternativas del mismo grupo" })).toBeInTheDocument();
    expect(screen.getByText("+5%")).toBeInTheDocument();
    expect(screen.queryByText("Arroz agotado 5kg")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /\+ Lista/i }));
    expect(useBasketStore.getState().items.ti_eq_1.name).toBe("Arroz Paisana 5kg");

    await userEvent.click(screen.getByRole("button", { name: /Añadir a Mi Lista/i }));
    expect(useBasketStore.getState().items.ti_1.name).toBe("Arroz Extra 5kg");

    const clinical = screen.getByText("Ficha técnica del producto").closest("details");
    expect(clinical).not.toHaveAttribute("open");
    await userEvent.click(screen.getByText("Ficha técnica del producto"));
    expect(clinical).toHaveAttribute("open");
    expect(within(clinical!).getByText("775000000001")).toBeInTheDocument();
    expect(within(clinical!).getByText("Oh!")).toBeInTheDocument();

    const stockSummary = screen.getByText("Disponibilidad por supermercado");
    await userEvent.click(stockSummary);
    expect(within(stockSummary.closest("details")!).getByText("Sin stock")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "+ Mi Despensa" }));
    expect(screen.getByRole("button", { name: "En Mi Despensa" })).toBeDisabled();
    expect(usePantryStore.getState().items.ti_1).toMatchObject({ name: "Arroz Extra 5kg", defaultQty: 1 });
  });

  it("shows 'Buen momento para comprar' when best offer has delta <= -5% and no fake discount", async () => {
    server.use(
      http.get("*/api/v1/products/ti_1", () =>
        HttpResponse.json({
          snapshot_id: "snap-1",
          data_dt: "2026-12-07",
          trade_item_id: "ti_1",
          slug: "arroz-extra-5kg",
          canonical_name: "Arroz Extra 5kg",
          brand: "Costeño",
          department_slug: "abarrotes",
          department_label: "Abarrotes",
          primary_gtin: null,
          image_url: null,
          image_thumb_url: null,
          fallback_image_urls: [],
          comparison_group_id: null,
          offers: [
            {
              retailer: "tottus",
              sku_id: "t-1",
              raw_name: "Arroz Extra 5kg",
              availability_status: "listed_unknown",
              selling_price_cents: 1790,
              list_price_cents: null,
              card_price_cents: null,
              card_program: null,
              promo_type: null,
              promo_min_qty: null,
              promo_combo_total_cents: null,
              promo_effective_unit_cents: null,
              promo_raw_labels: [],
              unit_price_pen: 3.58,
              unit_measure: "kg",
              median_30d_cents: 2100,
              prev_min_30d_cents: 1990,
              n_obs_30d: 20,
              delta_vs_median_30d_pct: -14.8,
              is_fake_discount: false,
            },
          ],
        }),
      ),
    );

    useBasketStore.getState().clearBasket();
    router.update({
      history: createMemoryHistory({ initialEntries: ["/producto/ti_1"] }),
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Buen momento para comprar")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Alternativas del mismo grupo" })).not.toBeInTheDocument();
    expect(qc.getQueryState(["product-equivalents", "ti_1", { exclude_self: true, cards_held: [] }])?.fetchStatus).toBe("idle");
  });

  it("toggles favorite, updates nav-favorites-count badge, and opens FavoritesDrawer from header", async () => {
    router.update({
      history: createMemoryHistory({ initialEntries: ["/producto/ti_1"] }),
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Arroz Extra 5kg")).toBeInTheDocument();

    const favButton = screen.getByRole("button", { name: /Guardar en favoritos/i });
    expect(favButton).toHaveAttribute("aria-pressed", "false");

    await userEvent.click(favButton);

    expect(
      screen.getByRole("button", { name: /Quitar de favoritos/i }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("nav-favorites-count")).toHaveTextContent("1");

    await userEvent.click(screen.getByRole("button", { name: /^Favoritos/i }));
    expect(await screen.findByText(/Mis favoritos/i)).toBeInTheDocument();
  });

  it("renders mobile sticky bar with best available offer and adds product to basket", async () => {
    router.update({
      history: createMemoryHistory({ initialEntries: ["/producto/ti_1"] }),
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Arroz Extra 5kg")).toBeInTheDocument();

    const stickyBar = screen.getByTestId("mobile-sticky-bar");
    expect(within(stickyBar).getByText("Desde S/ 19.90")).toBeInTheDocument();
    expect(within(stickyBar).getByText("en Metro")).toBeInTheDocument();

    await userEvent.click(within(stickyBar).getByRole("button", { name: "Lista" }));
    expect(useBasketStore.getState().items.ti_1.qty).toBe(1);
    expect(useBasketStore.getState().items.ti_1.name).toBe("Arroz Extra 5kg");
  });

  it("opens PriceAlertModal from Crear alerta, saves alert, and updates header button", async () => {
    router.update({
      history: createMemoryHistory({ initialEntries: ["/producto/ti_1"] }),
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Arroz Extra 5kg")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /Crear alerta/i }));
    expect(await screen.findByText("Alerta de bajada de precio")).toBeInTheDocument();

    const priceInput = screen.getByLabelText(/Avísame cuando baje de/i);
    await userEvent.clear(priceInput);
    await userEvent.type(priceInput, "15.50");

    const emailInput = screen.getByLabelText(/Correo electrónico/i);
    await userEvent.type(emailInput, "ana@example.com");

    await userEvent.click(screen.getByRole("button", { name: /Guardar alerta/i }));
    expect(await screen.findByText("Alerta guardada")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Listo" }));
    expect(
      screen.getByRole("button", { name: /Alerta: S\/ 15\.50/i }),
    ).toBeInTheDocument();
  });

  it("shows the selected history range and exposes current, median, and card prices in bars", async () => {
    router.update({
      history: createMemoryHistory({ initialEntries: ["/producto/ti_1"] }),
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const user = userEvent.setup();

    render(
      <QueryClientProvider client={qc}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );

    const range = await screen.findByRole("group", { name: "Rango de historial" });
    for (const days of ["7d", "30d", "90d"]) {
      const button = within(range).getByRole("button", { name: days });
      await user.click(button);
      expect(button).toHaveAttribute("aria-pressed", "true");
    }
    await user.click(screen.getByRole("button", { name: "Barras" }));
    const comparison = screen.getByRole("table", { name: "Comparativa de precios por supermercado" });
    expect(within(comparison).getByRole("row", { name: "PlazaVea S/ 22.90 S/ 22.90 S/ 20.90" })).toBeInTheDocument();
  });

  it("opens PriceAlertModal from chart CTA with suggested target price", async () => {
    router.update({
      history: createMemoryHistory({ initialEntries: ["/producto/ti_1"] }),
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Arroz Extra 5kg")).toBeInTheDocument();

    const chartCta = await screen.findByRole("button", {
      name: /Avísame si baja de S\/ 17\.01/i,
    });
    await userEvent.click(chartCta);

    expect(await screen.findByText("Alerta de bajada de precio")).toBeInTheDocument();
    expect(screen.getByLabelText(/Avísame cuando baje de/i)).toHaveValue(17.01);
  });
});
