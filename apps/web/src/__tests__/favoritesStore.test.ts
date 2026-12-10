import { beforeEach, describe, expect, it } from "vitest";

import {
  migrateFavoritesState,
  useFavoritesStore,
} from "@/store/favoritesStore";

describe("favoritesStore", () => {
  beforeEach(() => {
    localStorage.clear();
    useFavoritesStore.getState().clearFavorites();
  });

  it("toggleFavorite adds and removes a favorite and records savedAt", () => {
    useFavoritesStore.getState().toggleFavorite({
      tradeItemId: "ti_arroz",
      name: "Arroz Extra 5 kg",
      imageThumbUrl: "https://example.com/arroz.jpg",
      departmentSlug: "abarrotes",
    });

    const added = useFavoritesStore.getState().items.ti_arroz;
    expect(added).toBeDefined();
    expect(added.tradeItemId).toBe("ti_arroz");
    expect(added.name).toBe("Arroz Extra 5 kg");
    expect(added.imageThumbUrl).toBe("https://example.com/arroz.jpg");
    expect(added.departmentSlug).toBe("abarrotes");
    expect(typeof added.savedAt).toBe("string");
    expect(Number.isNaN(Date.parse(added.savedAt))).toBe(false);

    useFavoritesStore.getState().toggleFavorite({
      tradeItemId: "ti_arroz",
      name: "Arroz Extra 5 kg",
    });
    expect(useFavoritesStore.getState().items.ti_arroz).toBeUndefined();
  });

  it("removeFavorite and clearFavorites update store state", () => {
    const store = useFavoritesStore.getState();
    store.toggleFavorite({ tradeItemId: "ti_1", name: "Producto 1" });
    store.toggleFavorite({ tradeItemId: "ti_2", name: "Producto 2" });

    expect(Object.keys(useFavoritesStore.getState().items)).toEqual([
      "ti_1",
      "ti_2",
    ]);

    useFavoritesStore.getState().removeFavorite("ti_1");
    expect(Object.keys(useFavoritesStore.getState().items)).toEqual(["ti_2"]);

    useFavoritesStore.getState().clearFavorites();
    expect(useFavoritesStore.getState().items).toEqual({});
  });

  it("migrateFavoritesState tolerates null, primitives, invalid entries, arrays, and strips price fields", () => {
    expect(migrateFavoritesState(null, 1)).toEqual({ items: {} });
    expect(migrateFavoritesState("bad", 1)).toEqual({ items: {} });
    expect(migrateFavoritesState(42, 1)).toEqual({ items: {} });

    const fromRecord = migrateFavoritesState(
      {
        items: {
          ti_valid: {
            tradeItemId: "ti_valid",
            name: "  Leche Evaporada  ",
            imageThumbUrl: null,
            departmentSlug: "lacteos",
            savedAt: "2026-01-01T00:00:00.000Z",
            selling_price_cents: 450,
            price: 4.5,
            min_selling_cents: 420,
          },
          ti_missing_name: { tradeItemId: "ti_missing_name", name: "   " },
          ti_primitive: "invalid",
        },
      },
      0,
    );

    expect(fromRecord.items).toEqual({
      ti_valid: {
        tradeItemId: "ti_valid",
        name: "Leche Evaporada",
        imageThumbUrl: null,
        departmentSlug: "lacteos",
        savedAt: "2026-01-01T00:00:00.000Z",
      },
    });
    expect("selling_price_cents" in fromRecord.items.ti_valid).toBe(false);
    expect("price" in fromRecord.items.ti_valid).toBe(false);
    expect("min_selling_cents" in fromRecord.items.ti_valid).toBe(false);

    const fromArray = migrateFavoritesState(
      {
        items: [
          {
            tradeItemId: "ti_arr",
            name: "Aceite Vegetal",
            selling_price_cents: 990,
            price: 9.9,
          },
          { tradeItemId: "", name: "Sin ID" },
          null,
        ],
      },
      0,
    );

    expect(Object.keys(fromArray.items)).toEqual(["ti_arr"]);
    expect(fromArray.items.ti_arr.name).toBe("Aceite Vegetal");
    expect("selling_price_cents" in fromArray.items.ti_arr).toBe(false);
    expect("price" in fromArray.items.ti_arr).toBe(false);
  });

  it("persists to localStorage without storing any price fields", () => {
    useFavoritesStore.getState().toggleFavorite({
      tradeItemId: "ti_palta",
      name: "Palta Hass x kg",
      imageThumbUrl: null,
      departmentSlug: "frutas-y-verduras",
    });

    const raw = localStorage.getItem("canastape-favorites");
    expect(raw).not.toBeNull();
    expect(raw).not.toContain("price");
    expect(raw).not.toContain("cents");

    const parsed = JSON.parse(raw as string) as {
      state: { items: Record<string, Record<string, unknown>> };
    };
    const item = parsed.state.items.ti_palta;
    expect(Object.keys(item).sort()).toEqual([
      "departmentSlug",
      "imageThumbUrl",
      "name",
      "savedAt",
      "tradeItemId",
    ]);
  });
});
