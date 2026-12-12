import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, createRouter, RouterProvider } from "@tanstack/react-router";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { router as appRouter } from "@/router";
import { useBasketStore } from "@/store/basketStore";

const rankingRequests: URLSearchParams[] = [];
const dealRequests: URLSearchParams[] = [];
const server = setupServer(
  http.get("*/api/v1/meta", () =>
    HttpResponse.json({
      snapshot_id: "snap-1",
      data_dt: "2026-12-08",
      trade_items: 100,
      comparable_2plus: 50,
      departments: [
        { slug: "abarrotes", label: "Abarrotes", count: 40 },
        { slug: "bebidas", label: "Bebidas", count: 4 },
      ],
      card_programs: ["Oh!", "CMR", "Cencosud"],
    }),
  ),
  http.get("*/api/v1/deals", ({ request }) => {
    dealRequests.push(new URL(request.url).searchParams);
    return HttpResponse.json({ snapshot_id: "snap-1", total: 0, page: 1, page_size: 24, items: [] });
  }),
  http.get("*/api/v1/deals/highlights", () =>
    HttpResponse.json({ snapshot_id: "snap-1", data_dt: "2026-12-08", hallazgo: null, trampa: null }),
  ),
  http.get("*/api/v1/deals/traps", () =>
    HttpResponse.json({ snapshot_id: "snap-1", data_dt: "2026-12-08", total: 0, page: 1, page_size: 24, items: [] }),
  ),
  http.get("*/api/v1/ranking/chains", ({ request }) => {
    const params = new URL(request.url).searchParams;
    rankingRequests.push(params);
    const hasSharedItems = params.get("department") !== "bebidas";
    const withCards = params.getAll("cards_held").length > 0;
    const items = [
      { retailer: "tottus", covered_items: 18, coverage_pct: 90, total_cents: 10000, index_base_100: 100 },
      { retailer: "plazavea", covered_items: 20, coverage_pct: 100, total_cents: 10550, index_base_100: 105.5 },
      { retailer: "metro", covered_items: 18, coverage_pct: 90, total_cents: 11000, index_base_100: 110 },
      { retailer: "wong", covered_items: 16, coverage_pct: 80, total_cents: 12000, index_base_100: 120 },
    ];
    items[0].total_cents = withCards ? 9500 : 10000;
    items[1].index_base_100 = withCards ? 111.05 : 105.5;
    return HttpResponse.json({
      snapshot_id: "snap-1",
      data_dt: "2026-12-08",
      comparable_items: 20,
      shared_items: hasSharedItems ? 12 : 0,
      items: hasSharedItems ? items : items.map((item) => ({
        ...item,
        total_cents: null,
        index_base_100: null,
      })),
    });
  }),
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
beforeEach(() => {
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  rankingRequests.length = 0;
  dealRequests.length = 0;
  useBasketStore.setState({ cards: { oh: false, cmr: false, cencosud: false } });
});
afterEach(() => {
  server.resetHandlers();
  vi.restoreAllMocks();
});
afterAll(() => server.close());

function renderRanking(entry = "/ranking") {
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

describe("RankingPage integration (/ranking)", () => {
  it("uses live Base 100 data, scopes it by department and wallet, and opens chain-filtered deals", async () => {
    const user = userEvent.setup();
    useBasketStore.setState({ cards: { oh: true, cmr: true, cencosud: false } });
    const router = renderRanking();

    expect(
      await screen.findByRole("heading", {
        name: "¿Qué supermercado está más barato hoy en Perú?",
      }),
    ).toBeInTheDocument();
    expect(document.querySelector('link[rel="canonical"]')).toHaveAttribute("href", expect.stringMatching(/\/ranking$/));
    expect(document.querySelector('script[type="application/ld+json"]')).toHaveTextContent("BreadcrumbList");

    const index = within(screen.getByRole("region", { name: "Índice Base 100 de supermercados" }));
    expect(await index.findByText("100,00")).toBeInTheDocument();
    expect(index.getByText("111,05")).toBeInTheDocument();
    expect(index.getByText("S/ 95.00")).toBeInTheDocument();
    expect(index.getByText("12 productos en común")).toBeInTheDocument();
    expect(rankingRequests[0].getAll("cards_held")).toEqual(["Oh!", "CMR"]);

    await user.click(screen.getByRole("button", { name: "Abarrotes" }));
    await waitFor(() => expect(rankingRequests.at(-1)?.get("department")).toBe("abarrotes"));

    const walletToggle = screen.getByRole("button", { name: "Usar mis tarjetas", pressed: true });
    await user.click(walletToggle);
    expect(walletToggle).toHaveAttribute("aria-pressed", "false");
    expect(await index.findByText("105,50")).toBeInTheDocument();
    expect(rankingRequests.at(-1)?.getAll("cards_held")).toEqual([]);

    const nav = within(screen.getByRole("navigation", { name: "Ofertas y ranking" }));
    expect(nav.getByRole("link", { name: "Ranking", current: "page" })).toBeInTheDocument();
    expect(nav.getByRole("link", { name: "Ofertas" }).getAttribute("href")).toContain("department=abarrotes");

    const cta = screen.getByRole("link", { name: /Cargar la Canasta Básica en Mi Lista/i });
    expect(cta).toHaveAttribute("href", "/lista?preset=canasta-basica");
    const pairs = within(screen.getByRole("region", { name: "Comparativas cara a cara" }));
    expect(pairs.getByRole("link", { name: /PlazaVea vs Tottus/i })).toHaveAttribute("href", "/comparar/plaza-vea-vs-tottus");

    await user.click(index.getByRole("button", { name: /^Filtrar ofertas de PlazaVea/ }));
    expect(await screen.findByRole("heading", { name: "Ofertas y bajadas reales verificadas" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/ofertas");
    expect(router.state.location.search).toMatchObject({ retailer: "plazavea", department: "abarrotes", regular: true });
    expect(document.querySelector('link[rel="canonical"]')).toHaveAttribute("href", expect.stringMatching(/\/ofertas$/));
    await waitFor(() => expect(dealRequests.at(-1)?.get("retailer")).toBe("plazavea"));
  });

  it("keeps coverage and chain filtering available when there is no shared basket", async () => {
    renderRanking("/ranking?department=bebidas");
    const index = within(await screen.findByRole("region", { name: "Índice Base 100 de supermercados" }));
    expect(await index.findByText(/No hay una canasta común/i)).toBeInTheDocument();
    expect(index.getByRole("button", { name: /^Filtrar ofertas de Wong/ })).toBeInTheDocument();
    expect(index.getByText("16/20 productos cubiertos")).toBeInTheDocument();
    expect(index.queryByText(/Más barato/i)).not.toBeInTheDocument();
  });
});
