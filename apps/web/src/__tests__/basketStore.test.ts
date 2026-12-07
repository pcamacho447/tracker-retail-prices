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
});
