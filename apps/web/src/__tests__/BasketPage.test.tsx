import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { BasketPage } from "@/pages/BasketPage";
import { useBasketStore } from "@/store/basketStore";

vi.mock("@tanstack/react-router", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@tanstack/react-router")>();
  return {
    ...actual,
    Link: ({ children, ...props }: { children: React.ReactNode }) => (
      <a {...props}>{children}</a>
    ),
  };
});

const server = setupServer(
  http.post("*/api/v1/basket/optimize", async ({ request }) => {
    const body = (await request.json()) as { cards_held?: string[] };
    const hasCencosud = (body.cards_held ?? []).includes("Cencosud");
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
      },
      savings_vs_best_single_cents: hasCencosud ? 0 : 200,
      per_item_breakdown: [
        {
          trade_item_id: "ti_1",
          slug: "arroz-1",
          canonical_name: "Arroz Extra 5kg",
          retailer: hasCencosud ? "metro" : "tottus",
          qty: 2,
          applied_mechanism: hasCencosud ? "card" : "normal",
          unit_effective_cents: hasCencosud ? 450 : 500,
          line_total_cents: hasCencosud ? 900 : 1000,
          savings_vs_normal_cents: hasCencosud ? 100 : 0,
          warnings: hasCencosud ? [] : ["STOCK_UNCONFIRMED_ONLINE"],
          next_tier_hint: {
            kind: "promo_tier",
            add_qty: 1,
            target_qty: 3,
            next_total_cents: 1200,
            promo_type: "3x2",
            card_program: null,
            potential_savings_cents: 300,
          },
        },
      ],
      missing_items: [],
    });
  }),
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

describe("BasketPage integration (MSW v2)", () => {
  it("renders STOCK_UNCONFIRMED_ONLINE, recalculates on card toggle, and applies next_tier_hint", async () => {
    useBasketStore.getState().clearBasket();
    useBasketStore.getState().addItem("ti_1", 2);

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <BasketPage />
      </QueryClientProvider>,
    );

    expect(
      await screen.findByText("STOCK_UNCONFIRMED_ONLINE", {}, { timeout: 3000 }),
    ).toBeInTheDocument();

    const hintBtn = await screen.findByRole("button", {
      name: /Agrega \+1 para llevar 3/i,
    });
    await userEvent.click(hintBtn);
    expect(useBasketStore.getState().items.ti_1.qty).toBe(3);

    await userEvent.click(screen.getByRole("button", { name: "Cencosud" }));
    expect(await screen.findByText("Tarjeta", {}, { timeout: 3000 })).toBeInTheDocument();
  });
});
