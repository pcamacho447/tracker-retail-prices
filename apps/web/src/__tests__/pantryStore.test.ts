import { beforeEach, expect, it } from "vitest";

import { useBasketStore } from "@/store/basketStore";
import { usePantryStore } from "@/store/pantryStore";

beforeEach(() => {
  useBasketStore.getState().clearBasket();
  usePantryStore.setState({ items: {} });
});

it("persists one entry per product and restocks the configured quantity", () => {
  const pantry = usePantryStore.getState();
  pantry.addItem({ tradeItemId: " ti_arroz ", name: " Arroz ", defaultQty: 3 });
  pantry.addItem({ tradeItemId: "ti_arroz", name: "Arroz" });
  pantry.restock("ti_arroz");
  pantry.restock("ti_arroz");

  expect(usePantryStore.getState().items).toMatchObject({
    ti_arroz: { tradeItemId: "ti_arroz", name: "Arroz", defaultQty: 3 },
  });
  expect(useBasketStore.getState().items.ti_arroz).toMatchObject({ name: "Arroz", qty: 6 });
  expect(localStorage.getItem("canastape-pantry")).toContain("ti_arroz");
});
