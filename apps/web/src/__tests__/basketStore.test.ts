import { describe, expect, it } from "vitest";

import {
  cardsToApiList,
  migrateBasketState,
  useBasketStore,
} from "@/store/basketStore";

describe("basketStore", () => {
  it("migrates malformed or legacy state and clamps qty without storing prices", () => {
    const migrated = migrateBasketState(
      {
        items: {
          ti_1: { qty: 150, addedAt: "2026-12-01T00:00:00Z", price_cents: 999 },
          ti_bad: { qty: 0 },
        },
        cards: { oh: true, cmr: false, cencosud: 1 },
        includeListedUnknown: false,
        maxStores: 99,
      },
      0,
    );
    expect(migrated.items.ti_1.qty).toBe(99);
    expect(migrated.items.ti_bad).toBeUndefined();
    expect(migrated.cards).toEqual({ oh: true, cmr: false, cencosud: true });
    expect(migrated.includeListedUnknown).toBe(false);
    expect(migrated.maxStores).toBe(2);
    expect(cardsToApiList(migrated.cards)).toEqual(["Oh!", "Cencosud"]);
  });

  it("supports addItem, replaceItem, and toggleCard", () => {
    useBasketStore.getState().clearBasket();
    useBasketStore.getState().addItem("ti_a", 2);
    useBasketStore.getState().replaceItem("ti_a", "ti_b");
    expect(useBasketStore.getState().items.ti_a).toBeUndefined();
    expect(useBasketStore.getState().items.ti_b.qty).toBe(2);
  });

  it("persists optional name across addItem, setQty, replaceItem, and migration without prices", () => {
    useBasketStore.getState().clearBasket();
    useBasketStore.getState().addItem("ti_1", 1, "Arroz Costeño 5kg");
    expect(useBasketStore.getState().items.ti_1.name).toBe("Arroz Costeño 5kg");

    useBasketStore.getState().setQty("ti_1", 3);
    expect(useBasketStore.getState().items.ti_1.name).toBe("Arroz Costeño 5kg");

    useBasketStore.getState().addItem("ti_1", 1);
    expect(useBasketStore.getState().items.ti_1.name).toBe("Arroz Costeño 5kg");

    useBasketStore.getState().replaceItem("ti_1", "ti_2", "Arroz Paisana 5kg");
    expect(useBasketStore.getState().items.ti_2.name).toBe("Arroz Paisana 5kg");

    const migrated = migrateBasketState(
      {
        items: {
          ti_named: { qty: 2, addedAt: "2026-12-01T00:00:00Z", name: "Leche Gloria" },
          ti_legacy: { qty: 1, addedAt: "2026-12-01T00:00:00Z", price_cents: 500 },
        },
      },
      1,
    );
    expect(migrated.items.ti_named.name).toBe("Leche Gloria");
    expect(migrated.items.ti_legacy.name).toBeUndefined();
    expect((migrated.items.ti_legacy as Record<string, unknown>).price_cents).toBeUndefined();
  });

  it("supports loadItems in replace and merge modes preserving addedAt and name", () => {
    useBasketStore.getState().clearBasket();
    useBasketStore.getState().addItem("ti_1", 1, "Arroz Extra");
    const initialAddedAt = useBasketStore.getState().items.ti_1.addedAt;

    useBasketStore.getState().loadItems(
      [
        { id: "ti_1", qty: 2 },
        { id: "ti_2", qty: 150, name: "Leche Gloria" },
        { id: "ti_bad", qty: 0 },
      ],
      "merge",
    );

    expect(useBasketStore.getState().items.ti_1.qty).toBe(3);
    expect(useBasketStore.getState().items.ti_1.addedAt).toBe(initialAddedAt);
    expect(useBasketStore.getState().items.ti_1.name).toBe("Arroz Extra");
    expect(useBasketStore.getState().items.ti_2.qty).toBe(99);
    expect(useBasketStore.getState().items.ti_2.name).toBe("Leche Gloria");
    expect(useBasketStore.getState().items.ti_bad).toBeUndefined();

    useBasketStore.getState().loadItems([{ id: "ti_3", qty: 4, name: "Aceite" }], "replace");
    expect(useBasketStore.getState().items.ti_1).toBeUndefined();
    expect(useBasketStore.getState().items.ti_3.qty).toBe(4);
    expect(useBasketStore.getState().items.ti_3.name).toBe("Aceite");
  });
});
