import { create } from "zustand";
import { persist } from "zustand/middleware";

import type { AccountPantryItem } from "@/api/account";
import { useBasketStore } from "@/store/basketStore";

export type PantryItem = {
  tradeItemId: string;
  name: string;
  defaultQty: number;
  addedAt: string;
  remoteId?: string;
  syncPending?: boolean;
};

type PantryInput = Pick<PantryItem, "tradeItemId" | "name"> & { defaultQty?: number };

type PantryStore = {
  items: Record<string, PantryItem>;
  addItem: (item: PantryInput) => void;
  restock: (tradeItemId: string) => void;
};

function normalizeQty(value: number): number {
  return Number.isFinite(value) ? Math.min(99, Math.max(1, Math.round(value))) : 1;
}

export function mapPantryItems(items: AccountPantryItem[]): PantryStore["items"] {
  return Object.fromEntries(items.flatMap((item) => item.trade_item_id ? [[item.trade_item_id, {
    tradeItemId: item.trade_item_id,
    name: item.custom_label,
    defaultQty: normalizeQty(item.quantity),
    addedAt: item.updated_at,
    remoteId: item.pantry_item_id,
  }]] : []));
}

export const usePantryStore = create<PantryStore>()(
  persist(
    (set, get) => ({
      items: {},
      addItem: ({ tradeItemId, name, defaultQty }) => {
        const id = tradeItemId.trim();
        const label = name.trim();
        if (!id || !label) return;

        set((state) => {
          const item = state.items[id];
          const qty = defaultQty === undefined ? (item?.defaultQty ?? 1) : normalizeQty(defaultQty);
          if (item?.name === label && item.defaultQty === qty) return state;
          return {
            items: {
              ...state.items,
              [id]: {
                ...item,
                tradeItemId: id,
                name: label,
                defaultQty: qty,
                addedAt: item?.addedAt ?? new Date().toISOString(),
                syncPending: true,
              },
            },
          };
        });
      },
      restock: (tradeItemId) => {
        const item = get().items[tradeItemId];
        if (item) useBasketStore.getState().addItem(item.tradeItemId, item.defaultQty, item.name);
      },
    }),
    {
      name: "canastape-pantry",
      version: 1,
      partialize: (state) => ({ items: state.items }),
    },
  ),
);
