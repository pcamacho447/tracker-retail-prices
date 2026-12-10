import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { TradeItemSummary } from "@/api/client";
import { ProductCard } from "@/components/ProductCard";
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
});
