import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, beforeAll, expect, it } from "vitest";

import { router } from "@/router";
import { useAuthStore } from "@/store/authStore";
import { useBasketStore } from "@/store/basketStore";

const server = setupServer(
  http.get("*/api/v1/meta", () => HttpResponse.json({
    snapshot_id: "snap-1", data_dt: "2026-12-07", trade_items: 25,
    comparable_2plus: 10, departments: [], card_programs: [],
  })),
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterAll(() => server.close());

it("groups the three workspaces and opens the basket drawer from the header", async () => {
  useBasketStore.getState().clearBasket();
  router.update({ history: createMemoryHistory({ initialEntries: ["/metodologia"] }) });
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={queryClient}><RouterProvider router={router} /></QueryClientProvider>);

  const navigation = within(await screen.findByRole("navigation", { name: "Navegación principal" }));
  expect(navigation.getByRole("link", { name: "Explorar" }).getAttribute("href")).toMatch(/^\/(\?|$)/);
  expect(navigation.getByRole("link", { name: "Ofertas y Ranking" }).getAttribute("href")).toMatch(/^\/ofertas(\?|$)/);
  expect(navigation.getByRole("link", { name: "Optimizador y Duelo" }).getAttribute("href")).toMatch(/^\/lista(\?|$)/);
  const mobileNavigation = within(screen.getByRole("navigation", { name: "Navegación móvil inferior" }));
  expect(mobileNavigation.getAllByRole("link").map((link) => link.textContent)).toEqual([
    "Explorar", "Ofertas y Ranking", "Optimizador y Duelo",
  ]);
  await userEvent.click(navigation.getByRole("button", { name: /^Mi Lista/i }));
  expect(await screen.findByRole("dialog", { name: /Mi Lista/i })).toBeVisible();
  expect(router.state.location.pathname).toBe("/metodologia");
});

it("waits to enable shopping actions until the session owner is known", async () => {
  useAuthStore.setState({ status: "syncing", user: null, syncError: null });
  try {
    router.update({ history: createMemoryHistory({ initialEntries: ["/metodologia"] }) });
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={queryClient}><RouterProvider router={router} /></QueryClientProvider>);

    expect(await screen.findByText(/Recuperando tu sesión/)).toHaveAttribute("role", "status");
    expect(screen.getByRole("main", { hidden: true })).toHaveAttribute("inert");
    expect(screen.queryByRole("heading", { level: 1 })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Mi Lista/i })).toBeDisabled();
    expect(screen.getByRole("button", { name: /Ingresar a Cuenta/i })).toBeEnabled();
  } finally {
    useAuthStore.setState({ status: "guest", user: null, syncError: null });
  }
});
