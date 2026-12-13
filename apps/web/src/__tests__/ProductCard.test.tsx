import { act, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { TradeItemSummary } from "@/api/client";
import { ProductCard } from "@/components/ProductCard";
import { useBasketStore } from "@/store/basketStore";
import { useFavoritesStore } from "@/store/favoritesStore";

vi.mock("@tanstack/react-router", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@tanstack/react-router")>();
  return {
    ...actual,
    Link: ({ children, ...props }: { children: React.ReactNode }) => (
      <a {...props}>{children}</a>
    ),
  };
});

const baseItem: TradeItemSummary = {
  trade_item_id: "ti_palta",
  slug: "palta-hass-kg",
  canonical_name: "Palta Hass x kg",
  brand: "Fresco",
  department_slug: "frutas-y-verduras",
  department_label: "Frutas y Verduras",
  image_thumb_url: null,
  fallback_image_urls: [],
  n_retailers: 3,
  min_selling_cents: 890,
  max_selling_cents: 1090,
  min_effective_cents: 750,
  spread_pct: 22.4,
  has_card_offer: true,
  has_promo_offer: false,
  has_real_drop: true,
  best_drop_pct: -12.5,
};

describe("ProductCard", () => {
  beforeEach(() => {
    useFavoritesStore.getState().clearFavorites();
    useBasketStore.setState({ cards: { oh: false, cmr: false, cencosud: false } });
  });

  it("renders spread savings, range, card price, and + Lista button when qtyInList is 0", async () => {
    const onAdd = vi.fn();
    const onSetQty = vi.fn();
    render(
      <ProductCard item={baseItem} qtyInList={0} onAdd={onAdd} onSetQty={onSetQty} />,
    );

    expect(screen.getByText("-12%")).toBeInTheDocument();
    expect(screen.getByText("3 tiendas")).toBeInTheDocument();
    expect(screen.getByText("Ahorra hasta S/ 2.00")).toBeInTheDocument();
    expect(screen.getByText("S/ 8.90")).toBeInTheDocument();
    expect(screen.getByText("hasta S/ 10.90")).toBeInTheDocument();
    expect(screen.getByText("Tarjeta/promo: S/ 7.50")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /Lista/i }));
    expect(onAdd).toHaveBeenCalledWith("ti_palta", 1, "Palta Hass x kg");
  });

  it("hides spread savings when spread_pct < 8 and renders inline stepper when qtyInList > 0", async () => {
    const onAdd = vi.fn();
    const onSetQty = vi.fn();
    render(
      <ProductCard
        item={{ ...baseItem, spread_pct: 5.0, has_real_drop: false, best_drop_pct: null }}
        qtyInList={2}
        onAdd={onAdd}
        onSetQty={onSetQty}
      />,
    );

    expect(screen.queryByText(/Ahorra hasta/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Lista/i })).not.toBeInTheDocument();

    await userEvent.click(
      screen.getByRole("button", { name: "Disminuir cantidad de Palta Hass x kg" }),
    );
    expect(onSetQty).toHaveBeenCalledWith("ti_palta", 1);

    await userEvent.click(
      screen.getByRole("button", { name: "Aumentar cantidad de Palta Hass x kg" }),
    );
    expect(onSetQty).toHaveBeenCalledWith("ti_palta", 3);
  });

  it("toggles favorite state and updates button accessibility attributes", async () => {
    render(
      <ProductCard item={baseItem} qtyInList={0} onAdd={vi.fn()} onSetQty={vi.fn()} />,
    );

    const saveBtn = screen.getByRole("button", { name: "Guardar en favoritos" });
    expect(saveBtn).toHaveAttribute("aria-pressed", "false");
    expect(useFavoritesStore.getState().items.ti_palta).toBeUndefined();

    await userEvent.click(saveBtn);

    const removeBtn = screen.getByRole("button", { name: "Quitar de favoritos" });
    expect(removeBtn).toHaveAttribute("aria-pressed", "true");
    expect(useFavoritesStore.getState().items.ti_palta).toMatchObject({
      tradeItemId: "ti_palta",
      name: "Palta Hass x kg",
    });

    await userEvent.click(removeBtn);

    expect(
      screen.getByRole("button", { name: "Guardar en favoritos" }),
    ).toHaveAttribute("aria-pressed", "false");
    expect(useFavoritesStore.getState().items.ti_palta).toBeUndefined();
  });

  it("loads the four-chain comparison only when opened and distinguishes stock and missing prices", async () => {
    const loadDetail = vi.fn(() => HttpResponse.json({
      canonical_name: baseItem.canonical_name,
      offers: [
        { retailer: "plazavea", selling_price_cents: 890, availability_status: "in_stock" },
        { retailer: "metro", selling_price_cents: 750, availability_status: "out_of_stock" },
        { retailer: "tottus", selling_price_cents: 990, availability_status: "listed_unknown" },
      ],
    }));
    const server = setupServer(http.get("*/api/v1/products/ti_palta", loadDetail));
    server.listen({ onUnhandledRequest: "error" });
    try {
      const user = userEvent.setup();
      const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      render(
        <QueryClientProvider client={queryClient}>
          <ProductCard item={baseItem} qtyInList={0} onAdd={vi.fn()} onSetQty={vi.fn()} />
        </QueryClientProvider>,
      );

      expect(loadDetail).not.toHaveBeenCalled();
      const trigger = screen.getByRole("button", { name: "Comparar precios de Palta Hass x kg" });
      trigger.focus();
      await user.keyboard("{Enter}");
      const dialog = await screen.findByRole("dialog");
      expect(dialog).toHaveTextContent("PlazaVeaS/ 8.90");
      expect(dialog).toHaveTextContent("MetroSin stock");
      expect(dialog).toHaveTextContent("WongSin oferta");
      expect(dialog).toHaveTextContent("TottusS/ 9.90Stock sin confirmar");
      expect(loadDetail).toHaveBeenCalledTimes(1);
      await user.keyboard("{Escape}");
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
      expect(trigger).toHaveFocus();
    } finally {
      server.close();
    }
  });

  it.each(["hover", "modal"] as const)("highlights the best effective offer in the %s comparison", async (display) => {
    const server = setupServer(http.get("*/api/v1/products/ti_palta", () => HttpResponse.json({
      canonical_name: baseItem.canonical_name,
      offers: [
        { retailer: "plazavea", selling_price_cents: 890, card_price_cents: 950, card_program: "Oh!", availability_status: "in_stock" },
        { retailer: "metro", selling_price_cents: 750, card_price_cents: 400, card_program: "Cencosud", availability_status: "out_of_stock" },
        { retailer: "tottus", selling_price_cents: 990, card_price_cents: 790, card_program: "CMR", availability_status: "in_stock" },
      ],
    })));
    server.listen({ onUnhandledRequest: "error" });
    try {
      const user = userEvent.setup();
      const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      render(
        <QueryClientProvider client={queryClient}>
          <ProductCard item={baseItem} qtyInList={0} onAdd={vi.fn()} onSetQty={vi.fn()} />
        </QueryClientProvider>,
      );

      let comparison = within(screen.getByRole("article"));
      if (display === "hover") {
        await user.hover(screen.getByRole("article"));
      } else {
        await user.click(screen.getByRole("button", { name: "Comparar precios de Palta Hass x kg" }));
        comparison = within(await screen.findByRole("dialog"));
      }

      const bestRegular = await comparison.findByText("Menor precio");
      expect(bestRegular.closest("dd")).toHaveTextContent("S/ 8.90");
      if (display === "hover") {
        expect(bestRegular.closest("a")).toBeNull();
      }

      act(() => useBasketStore.setState({ cards: { oh: true, cmr: true, cencosud: true } }));
      const bestCard = comparison.getByText("Menor precio");
      expect(bestCard.closest("dd")).toHaveTextContent(/S\/ 7\.90.*[Cc]on CMR/);
      expect(bestCard.closest("dd")).toHaveClass("text-[var(--good)]");
      expect(comparison.getByText("S/ 8.90", { selector: "dd" })).toBeInTheDocument();
      expect(comparison.queryByText("S/ 4.00")).not.toBeInTheDocument();
      expect(comparison.getByText("Sin stock")).toBeInTheDocument();
    } finally {
      server.close();
    }
  });
});
