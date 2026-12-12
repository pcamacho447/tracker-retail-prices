import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  Outlet,
  RouterProvider,
} from "@tanstack/react-router";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { useState } from "react";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { SearchResponse } from "@/api/client";
import { CommandSearchModal } from "@/components/CommandSearchModal";
import { useBasketStore } from "@/store/basketStore";
import { useThemeStore } from "@/store/themeStore";

vi.mock("@/router", () => ({ DEFAULT_HOME_SEARCH: {} }));

const searchResponse: SearchResponse = {
  snapshot_id: "snapshot-1",
  total: 1,
  page: 1,
  page_size: 8,
  items: [{
    trade_item_id: "ti_palta",
    slug: "palta-hass",
    canonical_name: "Palta Hass",
    brand: "Fresco",
    department_slug: "frutas-y-verduras",
    department_label: "Frutas y verduras",
    fallback_image_urls: [],
    n_retailers: 2,
    min_selling_cents: 890,
    max_selling_cents: 990,
    min_effective_cents: 890,
    spread_pct: 11.2,
    has_card_offer: false,
    has_promo_offer: false,
    has_real_drop: false,
  }],
};

const server = setupServer();

beforeAll(() => {
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  server.listen({ onUnhandledRequest: "error" });
});
afterEach(() => {
  server.resetHandlers();
  useBasketStore.getState().clearBasket();
  useThemeStore.getState().setAccent("pop");
});
afterAll(() => {
  server.close();
  vi.restoreAllMocks();
});

function TestLayout() {
  const [open, setOpen] = useState(false);

  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>Abrir búsqueda rápida</button>
      <CommandSearchModal open={open} onOpenChange={setOpen} />
      <Outlet />
    </>
  );
}

function renderPalette() {
  const root = createRootRoute({ component: TestLayout });
  const home = createRoute({ getParentRoute: () => root, path: "/" });
  const offers = createRoute({ getParentRoute: () => root, path: "/ofertas" });
  const product = createRoute({ getParentRoute: () => root, path: "/producto/$tradeItemId" });
  const router = createRouter({
    routeTree: root.addChildren([home, offers, product]),
    history: createMemoryHistory({ initialEntries: ["/"] }),
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });

  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );

  return { router, user: userEvent.setup() };
}

describe("CommandSearchModal", () => {
  it("opens with Ctrl+K and Meta+K, focuses the searchbox, and restores focus when dismissed", async () => {
    const { user } = renderPalette();
    const opener = await screen.findByRole("button", { name: "Abrir búsqueda rápida" });
    await user.tab();
    expect(opener).toHaveFocus();

    await user.keyboard("{Control>}k{/Control}");
    const dialog = await screen.findByRole("dialog", { name: "Paleta de comandos rápida" });
    await waitFor(() => expect(within(dialog).getByRole("searchbox")).toHaveFocus());

    await user.keyboard("{Escape}");
    await waitFor(() => expect(dialog).not.toBeInTheDocument());
    await waitFor(() => expect(opener).toHaveFocus());

    await user.keyboard("{Meta>}k{/Meta}");
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    await user.keyboard("{Meta>}k{/Meta}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(opener).toHaveFocus());
  });

  it("opens a workspace using the arrow keys and Enter", async () => {
    const { router, user } = renderPalette();
    await user.click(await screen.findByRole("button", { name: "Abrir búsqueda rápida" }));
    await waitFor(() => expect(screen.getByRole("searchbox")).toHaveFocus());

    await user.keyboard("{ArrowDown}{ArrowDown}{ArrowUp}{ArrowDown}");
    expect(screen.getByRole("link", { name: /Ofertas/i })).toHaveFocus();
    await user.keyboard("{Enter}");

    await waitFor(() => expect(router.state.location.pathname).toBe("/ofertas"));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("debounces catalog search and lets users add to their list without opening the product", async () => {
    const requests: string[] = [];
    server.use(http.get("*/api/v1/search", ({ request }) => {
      requests.push(new URL(request.url).searchParams.get("q") ?? "");
      return HttpResponse.json(searchResponse);
    }));
    const { router, user } = renderPalette();
    await user.click(await screen.findByRole("button", { name: "Abrir búsqueda rápida" }));
    const input = screen.getByRole("searchbox");
    await user.type(input, "  palta  ");
    expect(requests).toEqual([]);

    const product = await screen.findByRole("link", { name: /Palta Hass/i });
    expect(requests).toEqual(["palta"]);
    expect(product).toHaveAttribute("href", "/producto/ti_palta");
    const addButton = screen.getByRole("button", { name: "Añadir Palta Hass a Mi Lista" });
    expect(product).not.toContainElement(addButton);

    await user.click(addButton);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/");
    expect(useBasketStore.getState().items.ti_palta).toMatchObject({ name: "Palta Hass", qty: 1 });
    expect(screen.getByRole("status", { name: "Mi Lista" })).toHaveTextContent("Añadiste Palta Hass a Mi Lista");

    await user.click(input);
    await user.keyboard("{Enter}");
    await waitFor(() => expect(router.state.location.pathname).toBe("/producto/ti_palta"));
  });

  it("runs a matching theme action and restores the opener focus", async () => {
    const { user } = renderPalette();
    const opener = await screen.findByRole("button", { name: "Abrir búsqueda rápida" });
    await user.click(opener);
    await user.type(screen.getByRole("searchbox"), "coral{Enter}");

    expect(useThemeStore.getState().accent).toBe("coral");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await waitFor(() => expect(opener).toHaveFocus());
  });

  it("announces an empty response and a failed catalog search", async () => {
    server.use(http.get("*/api/v1/search", ({ request }) => {
      const query = new URL(request.url).searchParams.get("q");
      return query === "falla"
        ? HttpResponse.json({}, { status: 503 })
        : HttpResponse.json({ ...searchResponse, total: 0, items: [] });
    }));
    const { user } = renderPalette();
    await user.click(await screen.findByRole("button", { name: "Abrir búsqueda rápida" }));
    const input = screen.getByRole("searchbox");

    await user.type(input, "sin coincidencias");
    await waitFor(() => expect(screen.getByRole("status", { name: "" })).toHaveTextContent("Sin resultados"));

    await user.clear(input);
    await user.type(input, "falla");
    expect(await screen.findByRole("alert")).toHaveTextContent("No se pudieron buscar productos");
  });
});
