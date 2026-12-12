import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { FavoritesDrawer } from "@/components/FavoritesDrawer";
import { useBasketStore } from "@/store/basketStore";
import { useFavoritesStore } from "@/store/favoritesStore";
import { usePantryStore } from "@/store/pantryStore";

vi.mock("@tanstack/react-router", () => ({
  Link: ({ to, children }: { to: string; children: ReactNode }) => <a href={to}>{children}</a>,
}));

beforeEach(() => {
  useBasketStore.getState().clearBasket();
  useFavoritesStore.getState().clearFavorites();
  usePantryStore.setState({ items: {} });
});

describe("FavoritesDrawer", () => {
  it("adds a saved product to the shopping list and to the pantry", async () => {
    useFavoritesStore.getState().toggleFavorite({ tradeItemId: "arroz", name: "Arroz" });
    const user = userEvent.setup();
    render(<FavoritesDrawer open onOpenChange={vi.fn()} />);

    expect(screen.getByRole("dialog", { name: /Favoritos/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "+ Lista" }));
    await user.click(screen.getByRole("button", { name: "+ Despensa" }));

    expect(useBasketStore.getState().items.arroz).toMatchObject({ qty: 1, name: "Arroz" });
    expect(usePantryStore.getState().items.arroz).toMatchObject({ defaultQty: 1, name: "Arroz" });
  });
});
