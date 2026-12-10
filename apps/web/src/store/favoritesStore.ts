import { create } from "zustand";
import { persist } from "zustand/middleware";

export type FavoriteItem = {
  tradeItemId: string;
  name: string;
  imageThumbUrl?: string | null;
  departmentSlug?: string;
  savedAt: string;
};

export type PersistedFavoritesState = {
  items: Record<string, FavoriteItem>;
};

export type FavoritesStore = PersistedFavoritesState & {
  toggleFavorite: (item: Omit<FavoriteItem, "savedAt">) => void;
  removeFavorite: (tradeItemId: string) => void;
  clearFavorites: () => void;
};

function sanitizeFavoriteEntry(
  rawEntry: unknown,
  fallbackId = "",
): FavoriteItem | null {
  if (!rawEntry || typeof rawEntry !== "object") return null;
  const obj = rawEntry as Record<string, unknown>;

  const rawId =
    typeof obj.tradeItemId === "string" && obj.tradeItemId.trim().length > 0
      ? obj.tradeItemId.trim()
      : fallbackId.trim();
  const name = typeof obj.name === "string" ? obj.name.trim() : "";

  if (!rawId || !name) return null;

  const imageThumbUrl =
    obj.imageThumbUrl === null || typeof obj.imageThumbUrl === "string"
      ? obj.imageThumbUrl
      : undefined;
  const departmentSlug =
    typeof obj.departmentSlug === "string" && obj.departmentSlug.trim().length > 0
      ? obj.departmentSlug.trim()
      : undefined;
  const savedAt =
    typeof obj.savedAt === "string" && obj.savedAt.trim().length > 0
      ? obj.savedAt
      : new Date().toISOString();

  return {
    tradeItemId: rawId,
    name,
    ...(imageThumbUrl !== undefined ? { imageThumbUrl } : {}),
    ...(departmentSlug ? { departmentSlug } : {}),
    savedAt,
  };
}

export function migrateFavoritesState(
  persisted: unknown,
  _version: number,
): PersistedFavoritesState {
  if (!persisted || typeof persisted !== "object") {
    return { items: {} };
  }

  const raw = persisted as Record<string, unknown>;
  const cleanItems: Record<string, FavoriteItem> = {};

  if (Array.isArray(raw.items)) {
    for (const entry of raw.items) {
      const clean = sanitizeFavoriteEntry(entry);
      if (clean) {
        cleanItems[clean.tradeItemId] = clean;
      }
    }
    return { items: cleanItems };
  }

  if (raw.items && typeof raw.items === "object") {
    for (const [key, entry] of Object.entries(raw.items as Record<string, unknown>)) {
      const clean = sanitizeFavoriteEntry(entry, key);
      if (clean) {
        cleanItems[clean.tradeItemId] = clean;
      }
    }
  }

  return { items: cleanItems };
}

export const useFavoritesStore = create<FavoritesStore>()(
  persist(
    (set) => ({
      items: {},
      toggleFavorite: (input) =>
        set((state) => {
          const id = input.tradeItemId.trim();
          const name = input.name.trim();
          if (!id || !name) return state;

          if (state.items[id]) {
            const next = { ...state.items };
            delete next[id];
            return { items: next };
          }

          const imageThumbUrl =
            input.imageThumbUrl === null || typeof input.imageThumbUrl === "string"
              ? input.imageThumbUrl
              : undefined;
          const departmentSlug =
            typeof input.departmentSlug === "string" &&
            input.departmentSlug.trim().length > 0
              ? input.departmentSlug.trim()
              : undefined;

          return {
            items: {
              ...state.items,
              [id]: {
                tradeItemId: id,
                name,
                ...(imageThumbUrl !== undefined ? { imageThumbUrl } : {}),
                ...(departmentSlug ? { departmentSlug } : {}),
                savedAt: new Date().toISOString(),
              },
            },
          };
        }),
      removeFavorite: (tradeItemId) =>
        set((state) => {
          const next = { ...state.items };
          delete next[tradeItemId];
          return { items: next };
        }),
      clearFavorites: () => set({ items: {} }),
    }),
    {
      name: "canastape-favorites",
      version: 1,
      migrate: migrateFavoritesState,
      partialize: (state) => ({ items: state.items }),
    },
  ),
);
