import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { BasketOptimizeRequest } from "@/api/client";
import { router } from "@/router";
import * as presets from "@/lib/presetBaskets";
import { useAuthStore } from "@/store/authStore";
import { useBasketStore } from "@/store/basketStore";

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
    const q = url.searchParams.get("q") ?? "producto";
    return HttpResponse.json({
      snapshot_id: "snap-1",
      total: 1,
      page: 1,
      page_size: 5,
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
          n_retailers: 2,
          min_selling_cents: 890,
          max_selling_cents: 1090,
          min_effective_cents: 890,
          spread_pct: 20,
          has_card_offer: false,
          has_promo_offer: false,
          has_real_drop: false,
          best_drop_pct: null,
        },
      ],
    });
  }),
  http.post("*/api/v1/basket/optimize", async ({ request }) => {
    const body = (await request.json()) as {
      cards_held?: string[];
      items?: Array<{ trade_item_id: string; qty: number }>;
    };
    const hasCencosud = (body.cards_held ?? []).includes("Cencosud");
    const firstItem = body.items?.[0] ?? { trade_item_id: "ti_1", qty: 2 };
    return HttpResponse.json({
      snapshot_id: "snap-1",
      data_dt: "2026-12-07",
      single_store_ranking: [
        {
          retailer: "metro",
          covered_items: 1,
          missing_items_count: 0,
          total_cents: hasCencosud ? 900 : 1200,
          complete: true,
        },
      ],
      best_split: {
        stores: [hasCencosud ? "metro" : "tottus"],
        total_cents: hasCencosud ? 900 : 1000,
        net_total_cents: hasCencosud ? 900 : 1000,
        delivery_cost_cents: 0,
      },
      savings_vs_best_single_cents: hasCencosud ? 0 : 200,
      net_savings_vs_best_single_cents: hasCencosud ? 0 : 200,
      split_recommended: false,
      per_item_breakdown: [
        {
          trade_item_id: firstItem.trade_item_id,
          slug: "arroz-1",
          canonical_name: "Arroz Extra 5kg",
          retailer: hasCencosud ? "metro" : "tottus",
          qty: firstItem.qty,
          applied_mechanism: hasCencosud ? "card" : "normal",
          unit_effective_cents: hasCencosud ? 450 : 500,
          line_total_cents: hasCencosud ? 900 : 1000,
          savings_vs_normal_cents: hasCencosud ? 100 : 0,
          warnings: hasCencosud ? [] : ["STOCK_UNCONFIRMED_ONLINE"],
          next_tier_hint: firstItem.qty === 2 ? {
            kind: "promo_tier",
            add_qty: 1,
            target_qty: 3,
            next_total_cents: 1200,
            promo_type: "3x2",
            card_program: null,
            potential_savings_cents: 300,
          } : null,
        },
      ],
      missing_items: [],
    });
  }),
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

function renderBasketAt(initialEntry: string) {
  router.update({
    history: createMemoryHistory({ initialEntries: [initialEntry] }),
  });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

describe("BasketPage integration (MSW v2 + TanStack Router)", () => {
  it("lets shoppers edit a 61-product list and sends all 60 remaining products for pricing", async () => {
    const optimizeRequest = vi.fn();
    server.use(http.post("*/api/v1/basket/optimize", async ({ request }) => {
      const { items } = await request.json() as BasketOptimizeRequest;
      optimizeRequest(items);
      if (items.length > 60) return new HttpResponse(null, { status: 422 });
      return HttpResponse.json({
        snapshot_id: "snap-1",
        data_dt: "2026-12-07",
        single_store_ranking: [],
        best_split: { stores: ["metro"], total_cents: 6100, delivery_cost_cents: 0, net_total_cents: 6100 },
        savings_vs_best_single_cents: 0,
        net_savings_vs_best_single_cents: 0,
        split_recommended: false,
        per_item_breakdown: items.map((item, index) => ({
          ...item,
          canonical_name: `Producto ${index + 1}`,
          slug: item.trade_item_id,
          retailer: "metro",
          applied_mechanism: "normal",
          unit_effective_cents: 100,
          line_total_cents: item.qty * 100,
          savings_vs_normal_cents: 0,
          warnings: [],
          next_tier_hint: null,
        })),
        missing_items: [],
      });
    }));
    useBasketStore.getState().loadItems(Array.from({ length: 61 }, (_, index) => ({
      id: `ti_${index + 1}`, qty: 1, name: `Producto ${index + 1}`,
    })));
    renderBasketAt("/lista");

    expect(await screen.findByText(/límite de 60 productos distintos/i)).toBeInTheDocument();
    expect(optimizeRequest).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Aumentar Producto 1" }));
    await userEvent.click(screen.getByRole("button", { name: "Eliminar Producto 61" }));

    await waitFor(() => expect(optimizeRequest).toHaveBeenCalledOnce());
    expect(optimizeRequest.mock.lastCall?.[0]).toHaveLength(60);
    expect(optimizeRequest.mock.lastCall?.[0][0]).toEqual({ trade_item_id: "ti_1", qty: 2 });
    expect(await screen.findByText("Mejor 1 sola tienda")).toBeInTheDocument();
    expect(screen.queryByText(/límite de 60 productos distintos/i)).not.toBeInTheDocument();
  });

  it("renders Stock sin confirmar, WhatsApp share actions, recalculates on card toggle, and applies next_tier_hint", async () => {
    useBasketStore.getState().clearBasket();
    useBasketStore.getState().setCard("cencosud", false);
    useBasketStore.getState().setCard("oh", false);
    useBasketStore.getState().setCard("cmr", false);
    useBasketStore.getState().addItem("ti_1", 2, "Arroz Extra 5kg");

    renderBasketAt("/lista");

    expect(
      await screen.findByText("Stock sin confirmar", {}, { timeout: 3000 }),
    ).toBeInTheDocument();
    expect(screen.queryByText("STOCK_UNCONFIRMED_ONLINE")).not.toBeInTheDocument();

    const waLink = screen.getByRole("link", { name: /Compartir por WhatsApp/i });
    expect(waLink.getAttribute("href")).toContain("https://wa.me/?text=");
    expect(screen.getByRole("button", { name: /Copiar enlace/i })).toBeInTheDocument();

    const hintBtn = await screen.findByRole("button", {
      name: /Agrega \+1 para llevar 3/i,
    });
    await userEvent.click(hintBtn);
    expect(useBasketStore.getState().items.ti_1.qty).toBe(3);

    await userEvent.click(screen.getByRole("button", { name: "Tarjeta Cencosud" }));
    expect(await screen.findByText("Tarjeta", {}, { timeout: 3000 })).toBeInTheDocument();
  });

  it("renders single_store_ranking comparison and readable names for missing_items", async () => {
    server.use(
      http.post("*/api/v1/basket/optimize", () =>
        HttpResponse.json({
          snapshot_id: "snap-2",
          data_dt: "2026-12-07",
          single_store_ranking: [
            {
              retailer: "plazavea",
              covered_items: 2,
              missing_items_count: 1,
              total_cents: 1500,
              complete: false,
            },
            {
              retailer: "metro",
              covered_items: 2,
              missing_items_count: 1,
              total_cents: 1750,
              complete: false,
            },
          ],
          best_split: {
            stores: ["plazavea"],
            total_cents: 1500,
          },
          savings_vs_best_single_cents: 0,
          per_item_breakdown: [],
          missing_items: [
            {
              trade_item_id: "ti_named_miss",
              qty: 2,
              substitutes: [
                {
                  trade_item_id: "ti_sub",
                  slug: "sub-1",
                  canonical_name: "Aceite Vegetal 1L",
                  retailer: "metro",
                  selling_price_cents: 890,
                },
              ],
            },
            {
              trade_item_id: "ti_unnamed_miss",
              qty: 1,
              substitutes: [],
            },
          ],
        }),
      ),
    );

    useBasketStore.getState().clearBasket();
    useBasketStore.getState().addItem("ti_named_miss", 2, "Aceite Primor 1L");
    useBasketStore.getState().addItem("ti_unnamed_miss", 1);

    renderBasketAt("/lista");

    expect(
      await screen.findByText("Comparación en una sola tienda", {}, { timeout: 3000 }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Más barata")).not.toBeInTheDocument();
    expect(screen.queryByText("+S/ 2.50")).not.toBeInTheDocument();
    expect(screen.getByText("Cobertura incompleta")).toBeInTheDocument();
    expect(screen.getAllByText("2/3 productos").length).toBeGreaterThanOrEqual(2);

    expect(screen.getByText("Aceite Primor 1L (x2)")).toBeInTheDocument();
    expect(screen.getByText("Producto no disponible (x1)")).toBeInTheDocument();
    expect(screen.getByText("ID: ti_unnamed_miss")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Reemplazar" }));
    expect(useBasketStore.getState().items.ti_named_miss).toBeUndefined();
    expect(useBasketStore.getState().items.ti_sub.name).toBe("Aceite Vegetal 1L");
  });

  it("recalculates the net verdict when delivery makes one supermarket cheaper", async () => {
    const optimizeRequest = vi.fn();
    server.use(
      http.post("*/api/v1/basket/optimize", async ({ request }) => {
        const body = await request.json() as BasketOptimizeRequest;
        optimizeRequest(body);
        const fee = body.delivery_cost_per_extra_store_cents ?? 0;
        const split = fee < 500;
        const lines = body.items.map((item, index) => ({
          ...item,
          slug: item.trade_item_id,
          canonical_name: index === 0 ? "Arroz" : "Leche",
          retailer: split && index === 1 ? "tottus" : "metro",
          applied_mechanism: "normal",
          unit_effective_cents: split ? 500 : 750,
          line_total_cents: split ? 500 : 750,
          savings_vs_normal_cents: 0,
          warnings: [],
        }));
        return HttpResponse.json({
          snapshot_id: "snap-1",
          data_dt: "2026-12-07",
          single_store_ranking: [{
            retailer: "metro",
            covered_items: 2,
            missing_items_count: 0,
            total_cents: 1500,
            complete: true,
          }],
          best_split: {
            stores: split ? ["metro", "tottus"] : ["metro"],
            total_cents: split ? 1000 : 1500,
            delivery_cost_cents: split ? fee : 0,
            net_total_cents: split ? 1000 + fee : 1500,
          },
          savings_vs_best_single_cents: split ? 500 : 0,
          net_savings_vs_best_single_cents: split ? 500 - fee : 0,
          split_recommended: split,
          per_item_breakdown: lines,
          missing_items: [],
        });
      }),
    );
    useBasketStore.getState().clearBasket();
    useBasketStore.getState().addItem("ti_arroz", 1, "Arroz");
    useBasketStore.getState().addItem("ti_leche", 1, "Leche");
    renderBasketAt("/lista");

    expect(await screen.findByText("Conviene dividir")).toBeInTheDocument();
    expect(screen.getByText(/Ahorro neto de S\/ 5.00/)).toBeInTheDocument();
    const verdict = within(screen.getByRole("region", { name: "Resultado de la optimización" }));
    expect(verdict.getByText("Tottus")).toHaveClass("text-[var(--canvas)]");
    expect(verdict.getByText("Metro")).not.toHaveClass("text-[var(--ink)]");
    await userEvent.click(screen.getByRole("button", { name: "S/ 6.90" }));
    expect(await screen.findByText("Mejor 1 sola tienda")).toBeInTheDocument();
    expect(optimizeRequest.mock.lastCall?.[0]).toMatchObject({ delivery_cost_per_extra_store_cents: 690 });
  });

  it("checks off items by supermarket without changing basket quantities", async () => {
    useBasketStore.getState().clearBasket();
    useBasketStore.getState().setCard("cencosud", false);
    useBasketStore.getState().addItem("ti_arroz", 2, "Arroz Extra 5kg");
    renderBasketAt("/lista");

    await userEvent.click(await screen.findByRole("button", { name: "Modo Supermercado" }));
    const checklist = screen.getByRole("region", { name: "Checklist del supermercado" });
    const checkbox = within(checklist).getByRole("checkbox", { name: /Arroz Extra 5kg/ });
    await userEvent.click(checkbox);
    expect(checkbox).toBeChecked();
    expect(within(checklist).getByText("1 de 1 productos marcados")).toBeInTheDocument();
    expect(within(checklist).getByText("S/ 10.00 en el carrito")).toBeInTheDocument();
    expect(within(checklist).getByRole("button", { name: "Aumentar Arroz Extra 5kg" })).toBeEnabled();
    expect(screen.getAllByText("Arroz Extra 5kg")).toHaveLength(1);
    expect(useBasketStore.getState().items.ti_arroz.qty).toBe(2);

    await userEvent.click(screen.getByRole("button", { name: "Modo Supermercado" }));
    await userEvent.click(screen.getByRole("button", { name: "Modo Supermercado" }));
    expect(screen.getByRole("checkbox", { name: /Arroz Extra 5kg/ })).toBeChecked();
  });

  it("renders 4 preset basket cards in empty state and loads a preset in 1 click", async () => {
    useBasketStore.getState().clearBasket();
    renderBasketAt("/lista");

    expect(await screen.findByText("Tu lista está vacía")).toBeInTheDocument();
    expect(screen.getByText("Canasta Básica INEI")).toBeInTheDocument();
    expect(screen.getByText("Desayuno Familiar")).toBeInTheDocument();
    expect(screen.getByText("Limpieza del Hogar")).toBeInTheDocument();
    expect(screen.getByText("Esenciales de Bebé")).toBeInTheDocument();

    const loadButtons = screen.getAllByRole("button", { name: /Cargar canasta/i });
    expect(loadButtons).toHaveLength(4);

    await userEvent.click(loadButtons[3]);
    expect(
      await screen.findByText("Mi Lista Inteligente", {}, { timeout: 3000 }),
    ).toBeInTheDocument();
    expect(Object.keys(useBasketStore.getState().items).length).toBeGreaterThan(0);
  });

  it("ignores a preset response after leaving the shopping workspace", async () => {
    let finish!: (items: presets.ResolvedPresetEntry[]) => void;
    const pending = new Promise<presets.ResolvedPresetEntry[]>((resolve) => { finish = resolve; });
    const resolvePreset = vi.spyOn(presets, "resolvePresetBasket").mockReturnValueOnce(pending);
    try {
      useBasketStore.getState().clearBasket();
      const view = renderBasketAt("/lista");
      await userEvent.click((await screen.findAllByRole("button", { name: /Cargar canasta/i }))[0]);
      expect(resolvePreset).toHaveBeenCalledOnce();
      view.unmount();
      useBasketStore.getState().addItem("current", 1, "Producto actual");
      await act(async () => { finish([{ id: "late", qty: 1, name: "Canasta anterior" }]); });
      expect(Object.keys(useBasketStore.getState().items)).toEqual(["current"]);
    } finally {
      resolvePreset.mockRestore();
    }
  });

  it("reenables preset buttons if the account session changes before the preset resolves", async () => {
    let finish!: (items: presets.ResolvedPresetEntry[]) => void;
    const pending = new Promise<presets.ResolvedPresetEntry[]>((resolve) => { finish = resolve; });
    const resolvePreset = vi.spyOn(presets, "resolvePresetBasket").mockReturnValueOnce(pending);
    const originalStatus = useAuthStore.getState().status;
    try {
      useBasketStore.getState().clearBasket();
      renderBasketAt("/lista");
      await userEvent.click((await screen.findAllByRole("button", { name: /Cargar canasta/i }))[0]);
      expect(screen.getByRole("button", { name: /Cargando canasta/i })).toBeDisabled();

      await act(async () => {
        const { status } = useAuthStore.getState();
        useAuthStore.setState({ status: status === "guest" ? "authenticated" : "guest" });
        finish([{ id: "late", qty: 1, name: "Canasta anterior" }]);
      });

      expect(Object.keys(useBasketStore.getState().items)).toHaveLength(0);
      expect(screen.getAllByRole("button", { name: /Cargar canasta/i })[0]).toBeEnabled();
    } finally {
      act(() => useAuthStore.setState({ status: originalStatus }));
      resolvePreset.mockRestore();
    }
  });

  it("hydrates basket and cards from ?items= and ?cards= query params", async () => {
    useBasketStore.getState().clearBasket();
    useBasketStore.getState().setCard("cencosud", false);

    renderBasketAt("/lista");
    await router.navigate({
      to: "/lista",
      search: { items: "ti_1:2", cards: "cencosud" },
    });

    expect(
      await screen.findByText("Mi Lista Inteligente", {}, { timeout: 3000 }),
    ).toBeInTheDocument();
    expect(useBasketStore.getState().items.ti_1.qty).toBe(2);
    expect(useBasketStore.getState().cards.cencosud).toBe(true);
    expect(await screen.findByText("Tarjeta", {}, { timeout: 3000 })).toBeInTheDocument();
  });
});
