import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { fetchSearch, postOptimizeBasket, type TradeItemSummary } from "@/api/client";
import { BasketDrawer } from "@/components/BasketDrawer";
import { parseBasketFromQuery } from "@/lib/whatsappShare";
import { useBasketStore } from "@/store/basketStore";

vi.mock("@tanstack/react-router", () => ({
  Link: ({ to, children }: { to: string; children: ReactNode }) => <a href={to}>{children}</a>,
}));

vi.mock("@/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/client")>()),
  fetchSearch: vi.fn(),
  postOptimizeBasket: vi.fn(),
}));

function drop(id: string, name: string): TradeItemSummary {
  return {
    trade_item_id: id,
    slug: id,
    canonical_name: name,
    department_slug: "abarrotes",
    department_label: "Abarrotes",
    fallback_image_urls: [],
    n_retailers: 2,
    min_selling_cents: 390,
    max_selling_cents: 590,
    min_effective_cents: 390,
    spread_pct: 10,
    has_card_offer: false,
    has_promo_offer: false,
    has_real_drop: true,
    best_drop_pct: -15,
  };
}

beforeEach(() => {
  vi.resetAllMocks();
  useBasketStore.getState().clearBasket();
  useBasketStore.getState().setCard("cmr", true);
  useBasketStore.getState().setMaxStores(3);
  useBasketStore.getState().setIncludeListedUnknown(false);

  vi.mocked(fetchSearch).mockResolvedValue({
    snapshot_id: "snapshot",
    total: 5,
    page: 1,
    page_size: 20,
    items: [drop("arroz", "Arroz"), drop("aceite", "Aceite"), drop("aceite", "Aceite"), drop("leche", "Leche"), drop("sal", "Sal")],
  });
  vi.mocked(postOptimizeBasket).mockImplementation(async ({ items }) => ({
    snapshot_id: "snapshot",
    data_dt: "2026-12-11",
    best_split: { stores: ["metro", "wong"], total_cents: 900, net_total_cents: 900, delivery_cost_cents: 0 },
    single_store_ranking: [{ retailer: "wong", total_cents: 1500, complete: true, covered_items: 1, missing_items_count: 0 }],
    savings_vs_best_single_cents: items[0].qty === 1 ? 600 : 990,
    net_savings_vs_best_single_cents: items[0].qty === 1 ? 600 : 990,
    split_recommended: true,
    missing_items: [],
    per_item_breakdown: [{
      trade_item_id: "arroz",
      canonical_name: "Arroz",
      slug: "arroz",
      retailer: "metro",
      qty: items[0].qty,
      applied_mechanism: "normal",
      unit_effective_cents: 900,
      line_total_cents: 900,
      savings_vs_normal_cents: 0,
      warnings: [],
      next_tier_hint: items[0].qty === 1 ? {
        kind: "promo_tier",
        add_qty: 2,
        target_qty: 3,
        promo_type: "3x2",
        next_total_cents: 1300,
        potential_savings_cents: 500,
      } : null,
    }],
  }));
});

describe("BasketDrawer", () => {
  it("queries only when opened, recalculates after the exact tier increment and shares the current list", async () => {
    const user = userEvent.setup();
    useBasketStore.getState().addItem("arroz", 1, "Arroz");
    const onRequestAccount = vi.fn();
    const onOpenChange = vi.fn();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const panel = (open: boolean) => (
      <QueryClientProvider client={client}>
        <BasketDrawer open={open} onOpenChange={onOpenChange} onRequestAccount={onRequestAccount} />
      </QueryClientProvider>
    );
    const { rerender } = render(panel(false));

    expect(postOptimizeBasket).not.toHaveBeenCalled();
    expect(fetchSearch).not.toHaveBeenCalled();
    rerender(panel(true));

    expect(screen.getByRole("dialog", { name: "Mi Lista" })).toBeInTheDocument();
    expect(await screen.findByText(/Faltan S\/ 3\.90/)).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "61");
    expect(postOptimizeBasket).toHaveBeenCalledWith(expect.objectContaining({
      items: [{ trade_item_id: "arroz", qty: 1 }],
      cards_held: ["CMR"],
      max_stores: 3,
      include_listed_unknown: false,
    }));

    await user.click(screen.getByRole("button", { name: /\+2 unidades/i }));
    expect(useBasketStore.getState().items.arroz.qty).toBe(3);
    expect(await screen.findByText(/Meta de ahorro para delivery alcanzada/)).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "100");

    const whatsAppUrl = screen.getByRole("link", { name: /WhatsApp/i }).getAttribute("href");
    expect(decodeURIComponent(whatsAppUrl ?? "")).toContain("/lista?items=arroz:3&cards=cmr");
    expect(screen.getByRole("link", { name: /Optimizador y Duelo/i })).toHaveAttribute("href", "/lista");
    await user.click(screen.getByRole("button", { name: /Guardar en cuenta/i }));
    expect(onRequestAccount).toHaveBeenCalledOnce();
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("shows up to two unique catalog drops outside the basket and quick-adds the chosen result", async () => {
    const user = userEvent.setup();
    useBasketStore.getState().addItem("arroz", 1, "Arroz");
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <BasketDrawer open onOpenChange={vi.fn()} />
      </QueryClientProvider>,
    );

    const addAceite = await screen.findByRole("button", { name: /Sumar Aceite/i });
    expect(screen.getAllByRole("button", { name: /^Sumar /i })).toHaveLength(2);
    expect(screen.queryByRole("button", { name: /Sumar Arroz|Sumar Sal/i })).toBeNull();

    await user.click(addAceite);
    expect(useBasketStore.getState().items.aceite).toMatchObject({ qty: 1, name: "Aceite" });
    await waitFor(() => expect(screen.queryByRole("button", { name: /Sumar Aceite/i })).toBeNull());
    expect(screen.getByRole("button", { name: /Sumar Sal/i })).toBeInTheDocument();
  });

  it("shares quantities and names for products without an optimized price", async () => {
    useBasketStore.getState().addItem("arroz", 1, "Arroz");
    useBasketStore.getState().addItem("cafe,descafeinado", 2, "Café descafeinado");
    const optimize = vi.mocked(postOptimizeBasket).getMockImplementation()!;
    vi.mocked(postOptimizeBasket).mockImplementation(async (request) => ({
      ...await optimize(request),
      missing_items: [{ trade_item_id: "cafe,descafeinado", qty: 2, substitutes: [] }],
    }));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <BasketDrawer open onOpenChange={vi.fn()} />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Sin precio disponible")).toBeInTheDocument();
    const share = screen.getByRole("link", { name: /WhatsApp/i }) as HTMLAnchorElement;
    const message = new URL(share.href).searchParams.get("text") ?? "";
    expect(message).toContain("2 x Café descafeinado");
    const link = new URL(message.split("\n").at(-1) ?? "");
    expect(parseBasketFromQuery(link.searchParams.get("items")).entries).toEqual([
      { id: "arroz", qty: 1 },
      { id: "cafe,descafeinado", qty: 2 },
    ]);
  });
});
