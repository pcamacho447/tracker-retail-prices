import { create } from "zustand";
import { persist } from "zustand/middleware";

import type { CardProgram } from "@/api/client";

export type CardKey = "oh" | "cmr" | "cencosud";

export type PersistedBasketItem = {
  qty: number;
  addedAt: string;
  name?: string;
};

export type PersistedBasketState = {
  items: Record<string, PersistedBasketItem>;
  cards: {
    oh: boolean;
    cmr: boolean;
    cencosud: boolean;
  };
  includeListedUnknown: boolean;
  maxStores: 1 | 2 | 3 | 4;
};

export type BasketStore = PersistedBasketState & {
  addItem: (tradeItemId: string, qty?: number, name?: string) => void;
  setQty: (tradeItemId: string, qty: number) => void;
  removeItem: (tradeItemId: string) => void;
  replaceItem: (oldId: string, newId: string, newName?: string) => void;
  loadItems: (
    entries: Array<{ id: string; qty: number; name?: string }>,
    mode?: "replace" | "merge",
  ) => void;
  toggleCard: (card: CardKey) => void;
  setCard: (card: CardKey, enabled: boolean) => void;
  setIncludeListedUnknown: (val: boolean) => void;
  setMaxStores: (n: 1 | 2 | 3 | 4) => void;
  clearBasket: () => void;
};

const DEFAULT_STATE: PersistedBasketState = {
  items: {},
  cards: { oh: false, cmr: false, cencosud: false },
  includeListedUnknown: true,
  maxStores: 2,
};

function clampQty(qty: number): number {
  if (!Number.isFinite(qty)) return 1;
  return Math.max(1, Math.min(99, Math.round(qty)));
}

export function migrateBasketState(
  persisted: unknown,
  _version: number,
): PersistedBasketState {
  if (!persisted || typeof persisted !== "object") {
    return { ...DEFAULT_STATE, items: {}, cards: { ...DEFAULT_STATE.cards } };
  }
  const raw = persisted as Record<string, unknown>;
  const rawItems = raw.items && typeof raw.items === "object" ? (raw.items as Record<string, unknown>) : {};
  const cleanItems: Record<string, PersistedBasketItem> = {};
  for (const [tid, val] of Object.entries(rawItems)) {
    if (!tid || !val || typeof val !== "object") continue;
    const obj = val as Record<string, unknown>;
    const q = Number(obj.qty);
    if (!Number.isFinite(q) || q <= 0) continue;
    cleanItems[tid] = {
      qty: clampQty(q),
      addedAt: typeof obj.addedAt === "string" ? obj.addedAt : new Date().toISOString(),
      ...(typeof obj.name === "string" && obj.name.trim().length > 0
        ? { name: obj.name.trim() }
        : {}),
    };
  }

  const rawCards = raw.cards && typeof raw.cards === "object" ? (raw.cards as Record<string, unknown>) : {};
  const maxStoresRaw = Number(raw.maxStores);
  const maxStores: 1 | 2 | 3 | 4 =
    maxStoresRaw === 1 || maxStoresRaw === 2 || maxStoresRaw === 3 || maxStoresRaw === 4
      ? maxStoresRaw
      : 2;

  return {
    items: cleanItems,
    cards: {
      oh: Boolean(rawCards.oh),
      cmr: Boolean(rawCards.cmr),
      cencosud: Boolean(rawCards.cencosud),
    },
    includeListedUnknown:
      typeof raw.includeListedUnknown === "boolean" ? raw.includeListedUnknown : true,
    maxStores,
  };
}

export function cardsToApiList(cards: PersistedBasketState["cards"]): CardProgram[] {
  const out: CardProgram[] = [];
  if (cards.oh) out.push("Oh!");
  if (cards.cmr) out.push("CMR");
  if (cards.cencosud) out.push("Cencosud");
  return out;
}

export const useBasketStore = create<BasketStore>()(
  persist(
    (set) => ({
      ...DEFAULT_STATE,
      addItem: (tradeItemId, qty = 1, name) =>
        set((state) => {
          const existing = state.items[tradeItemId];
          const nextQty = clampQty((existing?.qty ?? 0) + qty);
          const resolvedName =
            typeof name === "string" && name.trim().length > 0
              ? name.trim()
              : existing?.name;
          return {
            items: {
              ...state.items,
              [tradeItemId]: {
                qty: nextQty,
                addedAt: existing?.addedAt ?? new Date().toISOString(),
                ...(resolvedName ? { name: resolvedName } : {}),
              },
            },
          };
        }),
      setQty: (tradeItemId, qty) =>
        set((state) => {
          if (qty <= 0) {
            const next = { ...state.items };
            delete next[tradeItemId];
            return { items: next };
          }
          const existing = state.items[tradeItemId];
          return {
            items: {
              ...state.items,
              [tradeItemId]: {
                qty: clampQty(qty),
                addedAt: existing?.addedAt ?? new Date().toISOString(),
                ...(existing?.name ? { name: existing.name } : {}),
              },
            },
          };
        }),
      removeItem: (tradeItemId) =>
        set((state) => {
          const next = { ...state.items };
          delete next[tradeItemId];
          return { items: next };
        }),
      replaceItem: (oldId, newId, newName) =>
        set((state) => {
          const existingOld = state.items[oldId];
          const qty = existingOld?.qty ?? 1;
          const next = { ...state.items };
          delete next[oldId];
          const existingNew = next[newId];
          const resolvedName =
            typeof newName === "string" && newName.trim().length > 0
              ? newName.trim()
              : existingNew?.name;
          next[newId] = {
            qty: clampQty((existingNew?.qty ?? 0) + qty),
            addedAt: existingNew?.addedAt ?? new Date().toISOString(),
            ...(resolvedName ? { name: resolvedName } : {}),
          };
          return { items: next };
        }),
      loadItems: (entries, mode = "replace") =>
        set((state) => {
          const now = new Date().toISOString();
          const base: Record<string, PersistedBasketItem> =
            mode === "merge" ? { ...state.items } : {};
          for (const entry of entries) {
            const id = typeof entry.id === "string" ? entry.id.trim() : "";
            if (!id || !Number.isFinite(entry.qty) || entry.qty <= 0) continue;
            const prevBase = base[id];
            const prevState = state.items[id];
            const clampedEntryQty = clampQty(entry.qty);
            const nextQty = prevBase
              ? clampQty(prevBase.qty + clampedEntryQty)
              : clampedEntryQty;
            const addedAt = prevBase?.addedAt ?? prevState?.addedAt ?? now;
            const resolvedName =
              typeof entry.name === "string" && entry.name.trim().length > 0
                ? entry.name.trim()
                : (prevBase?.name ?? prevState?.name);
            base[id] = {
              qty: nextQty,
              addedAt,
              ...(resolvedName ? { name: resolvedName } : {}),
            };
          }
          return { items: base };
        }),
      toggleCard: (card) =>
        set((state) => ({
          cards: { ...state.cards, [card]: !state.cards[card] },
        })),
      setCard: (card, enabled) =>
        set((state) => ({
          cards: { ...state.cards, [card]: enabled },
        })),
      setIncludeListedUnknown: (val) => set({ includeListedUnknown: val }),
      setMaxStores: (n) => set({ maxStores: n }),
      clearBasket: () => set({ items: {} }),
    }),
    {
      name: "canastape-basket",
      version: 1,
      migrate: migrateBasketState,
      partialize: (state) => ({
        items: state.items,
        cards: state.cards,
        includeListedUnknown: state.includeListedUnknown,
        maxStores: state.maxStores,
      }),
    },
  ),
);
