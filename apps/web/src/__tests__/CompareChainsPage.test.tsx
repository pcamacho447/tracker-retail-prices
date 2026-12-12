import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, createRouter, RouterProvider } from "@tanstack/react-router";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type { BasketCompareRequest, CatalogDuelRow } from "@/api/client";
import { router as appRouter } from "@/router";
import { useBasketStore } from "@/store/basketStore";

const catalogRequests = vi.fn();
const listRequests = vi.fn();
const leftWin: CatalogDuelRow = {
  trade_item_id: "ti_aceite",
  slug: "aceite-vegetal",
  canonical_name: "Aceite Vegetal 1L",
  brand: null,
  image_thumb_url: null,
  left_cents: 750,
  right_cents: 1050,
  winner: "left",
  diff_cents: 300,
};
const rightWin: CatalogDuelRow = {
  ...leftWin,
  trade_item_id: "ti_leche",
  slug: "leche-entera",
  canonical_name: "Leche Entera 1L",
  left_cents: 500,
  right_cents: 400,
  winner: "right",
  diff_cents: 100,
};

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
  http.get("*/api/v1/compare/:left/:right", ({ params, request }) => {
    const search = new URL(request.url).searchParams;
    catalogRequests(params.left, params.right, search);
    return HttpResponse.json({
      snapshot_id: "snap-1",
      data_dt: "2026-12-08",
      left: params.left,
      right: params.right,
      common_count: 10,
      left_wins_count: 4,
      right_wins_count: 5,
      ties_count: 1,
      left_total_cents: 10450,
      right_total_cents: 9800,
      winner: "right",
      diff_pct: 6.63,
      top_left_wins: [leftWin],
      top_right_wins: [rightWin],
      sample_rows: [leftWin, rightWin],
    });
  }),
  http.post("*/api/v1/basket/compare", async ({ request }) => {
    const body = await request.json() as BasketCompareRequest;
    listRequests(body);
    return HttpResponse.json({
      snapshot_id: "snap-1",
      data_dt: "2026-12-08",
      left: body.left,
      right: body.right,
      common_items: body.items.filter(({ trade_item_id }) => trade_item_id === "ti_aceite").map(({ qty }) => ({
        ...leftWin,
        qty,
        left_cents: 750 * qty,
        right_cents: 1050 * qty,
        left_mechanism: "normal",
        right_mechanism: "card",
        diff_cents: 300 * qty,
      })),
      left_only_items: [{
        trade_item_id: "ti_unico",
        slug: "arroz",
        canonical_name: "Arroz 1kg",
        qty: 1,
        left_cents: 900,
        right_cents: null,
        left_mechanism: "normal",
        right_mechanism: null,
        winner: null,
        diff_cents: null,
      }],
      right_only_items: [],
      neither_items: [],
      left_common_total_cents: 1500,
      right_common_total_cents: 2100,
      winner: "left",
      savings_cents: 600,
      savings_pct: 28.57,
    });
  }),
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
beforeEach(() => {
  catalogRequests.mockClear();
  listRequests.mockClear();
  useBasketStore.getState().clearBasket();
  useBasketStore.getState().setCard("cencosud", false);
});
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

function renderCompareAt(initialEntry: string) {
  const router = createRouter({
    routeTree: appRouter.routeTree,
    history: createMemoryHistory({ initialEntries: [initialEntry] }),
  });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return router;
}

describe("CompareChainsPage", () => {
  it("renders the catalog duel, filters to top wins and adds a result to the shared list", async () => {
    renderCompareAt("/comparar/plaza-vea-vs-tottus?department=abarrotes");

    expect(await screen.findByRole("heading", {
      name: "PlazaVea vs Tottus: comparativa de precios hoy",
    })).toBeInTheDocument();
    expect(await screen.findByText("S/ 98.00")).toBeInTheDocument();
    expect(screen.getByText("S/ 104.50")).toBeInTheDocument();
    expect(screen.getByText("Ahorro de S/ 6.50 (6.22%)")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /PlazaVea.*40%.*Tottus.*50%.*10%/i })).toBeInTheDocument();
    expect(catalogRequests.mock.lastCall?.[2].get("department")).toBe("abarrotes");

    await userEvent.click(screen.getByRole("button", { name: "Gana PlazaVea (4)" }));
    expect(screen.queryByText("Leche Entera 1L")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "+ Lista", description: "Aceite Vegetal 1L" }));
    expect(useBasketStore.getState().items.ti_aceite?.qty).toBe(1);

    const otherSection = screen.getByRole("region", { name: "Otras comparativas" });
    expect(within(otherSection).getByRole("link", { name: /Metro vs Tottus/i })).toHaveAttribute(
      "href",
      "/comparar/metro-vs-tottus?department=abarrotes",
    );
    expect(screen.getByRole("link", { name: "Optimizador" })).toHaveAttribute("href", "/lista");

    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Categoría del catálogo" }), "");
    await waitFor(() => expect(catalogRequests.mock.lastCall?.[2].has("department")).toBe(false));
    expect(listRequests).not.toHaveBeenCalled();
  });

  it("expands the catalog sample up to 50 products and resets it for each comparison", async () => {
    const sampleRows = Array.from({ length: 60 }, (_, index) => ({
      ...leftWin,
      trade_item_id: `ti_sample_${index + 1}`,
      canonical_name: `Producto ${index + 1}`,
    }));
    server.use(http.get("*/api/v1/compare/:left/:right", ({ params, request }) => {
      const search = new URL(request.url).searchParams;
      catalogRequests(params.left, params.right, search);
      const rows = sampleRows.slice(0, Number(search.get("top_n")));
      return HttpResponse.json({
        snapshot_id: "snap-1",
        data_dt: "2026-12-08",
        left: params.left,
        right: params.right,
        common_count: 60,
        left_wins_count: 60,
        right_wins_count: 0,
        ties_count: 0,
        left_total_cents: 45000,
        right_total_cents: 63000,
        winner: "left",
        diff_pct: 40,
        savings_pct: 28.57,
        top_left_wins: rows,
        top_right_wins: [],
        sample_rows: rows,
      });
    }));
    renderCompareAt("/comparar/plaza-vea-vs-tottus?department=abarrotes");

    expect(await screen.findByText("Producto 12")).toBeInTheDocument();
    expect(screen.getByText("Ahorro de S/ 180.00 (28.57%)")).toBeInTheDocument();
    expect(screen.getByText(/ordenados por mayor diferencia de precio/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Ver más productos" }));
    expect(await screen.findByText("Producto 25")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Ver más productos" }));
    expect(await screen.findByText("Producto 50")).toBeInTheDocument();
    expect(screen.queryByText("Producto 51")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ver más productos" })).not.toBeInTheDocument();
    expect(catalogRequests.mock.calls.map(([, , query]) => query.get("top_n"))).toEqual(["12", "25", "50"]);

    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Categoría del catálogo" }), "");
    expect(await screen.findByText("Producto 12")).toBeInTheDocument();
    expect(screen.queryByText("Producto 25")).not.toBeInTheDocument();
    expect(catalogRequests.mock.lastCall?.[2].get("top_n")).toBe("12");

    await userEvent.click(screen.getByRole("button", { name: "Ver más productos" }));
    expect(await screen.findByText("Producto 25")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("link", { name: "Sobre Mi Lista" }));
    expect(await screen.findByText("Tu lista está vacía.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ver más productos" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("link", { name: "Todo el Catálogo" }));
    expect(await screen.findByText("Producto 12")).toBeInTheDocument();
    expect(screen.queryByText("Producto 25")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Ver más productos" }));
    expect(await screen.findByText("Producto 25")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Intercambiar cadenas" }));
    expect(await screen.findByText("Producto 12")).toBeInTheDocument();
    expect(screen.queryByText("Producto 25")).not.toBeInTheDocument();
    expect(catalogRequests.mock.lastCall?.[2].get("top_n")).toBe("12");
  });

  it("prices the list with the same wallet, separates missing coverage and keeps the scope on swap", async () => {
    useBasketStore.getState().addItem("ti_aceite", 2, "Aceite Vegetal 1L");
    useBasketStore.getState().addItem("ti_unico", 1, "Arroz 1kg");
    const router = renderCompareAt("/comparar/plaza-vea-vs-tottus?department=abarrotes");

    await userEvent.click(await screen.findByRole("button", { name: "Tarjeta Cencosud" }));
    await userEvent.click(screen.getByRole("link", { name: "Sobre Mi Lista" }));
    expect(await screen.findByText(/1 de 2 productos en común/)).toBeInTheDocument();
    expect(screen.getByText("Ahorro de S/ 6.00 (28.57%)")).toBeInTheDocument();
    expect(screen.getByText(/Solo en PlazaVea/)).toBeInTheDocument();
    expect(listRequests).toHaveBeenLastCalledWith({
      left: "plazavea",
      right: "tottus",
      items: [{ trade_item_id: "ti_aceite", qty: 2 }, { trade_item_id: "ti_unico", qty: 1 }],
      cards_held: ["Cencosud"],
      include_listed_unknown: true,
    });
    await userEvent.click(screen.getByRole("button", { name: "Intercambiar cadenas" }));
    expect(await screen.findByRole("heading", { name: /Tottus vs PlazaVea/ })).toBeInTheDocument();
    expect(router.state.location.href).toBe("/comparar/tottus-vs-plaza-vea?scope=list&department=abarrotes");
    expect(await screen.findByText(/1 de 2 productos en común/)).toBeInTheDocument();
    expect(listRequests.mock.lastCall?.[0]).toMatchObject({ left: "tottus", right: "plazavea" });
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Supermercado A" }), "metro");
    expect(await screen.findByRole("heading", { name: /Metro vs PlazaVea/ })).toBeInTheDocument();
  });

  it("offers a way back to the list without posting an empty comparison", async () => {
    renderCompareAt("/comparar/plaza-vea-vs-tottus?scope=list");
    expect(await screen.findByRole("link", { name: "Agregar productos a Mi Lista" })).toHaveAttribute("href", "/lista");
    expect(listRequests).not.toHaveBeenCalled();
    expect(catalogRequests).not.toHaveBeenCalled();
  });

  it("holds list comparison at 61 products and prices the whole list when it returns to 60", async () => {
    useBasketStore.getState().loadItems(Array.from({ length: 61 }, (_, index) => ({
      id: `ti_${index + 1}`, qty: 1,
    })));
    renderCompareAt("/comparar/plaza-vea-vs-tottus?scope=list");

    expect(await screen.findByText(/límite de 60 productos distintos/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Editar Mi Lista" })).toHaveAttribute("href", "/lista");
    expect(listRequests).not.toHaveBeenCalled();

    act(() => useBasketStore.getState().removeItem("ti_61"));
    await waitFor(() => expect(listRequests).toHaveBeenCalledOnce());
    expect(listRequests.mock.lastCall?.[0].items).toHaveLength(60);
  });

  it("renders the not-found state for an invalid pair slug", async () => {
    renderCompareAt("/comparar/falso-vs-otro");
    expect(await screen.findByRole("heading", { name: "Comparativa no encontrada" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ver ranking diario" })).toHaveAttribute("href", "/ranking");
  });
});
