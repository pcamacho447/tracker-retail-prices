import { create } from "zustand";

import {
  createPantryItem,
  getAccountUser,
  listPantryItems,
  loginAccount,
  logoutAccount,
  mergeGuestAccount,
  registerAccount,
  replaceCardWallet,
  updatePantryItem,
  type AccountState,
  type AccountUser,
  type CardProgram,
  type GuestMerge,
  type LoginInput,
  type RegisterInput,
} from "@/api/account";
import { ApiError } from "@/api/client";
import { mapRemoteAlert, migrateAlertsState, useAlertsStore } from "@/store/alertsStore";
import { cardsToApiList, migrateBasketState, useBasketStore, type PersistedBasketState } from "@/store/basketStore";
import { migrateFavoritesState, useFavoritesStore } from "@/store/favoritesStore";
import { mapPantryItems, usePantryStore, type PantryItem } from "@/store/pantryStore";

type AuthStore = {
  status: "guest" | "authenticated" | "syncing";
  user: AccountUser | null;
  cardsHeld: CardProgram[];
  syncError: string | null;
  walletError: string | null;
  pantryError: string | null;
  initialize: () => Promise<void>;
  login: (input: LoginInput) => Promise<void>;
  register: (input: RegisterInput) => Promise<void>;
  logout: () => Promise<void>;
  syncFromServer: () => Promise<void>;
  setCardsHeld: (cards: CardProgram[]) => Promise<void>;
  syncPantry: () => Promise<void>;
};

type SessionMarker = { userId: string; mergeGuest: boolean };
const SESSION_KEY = "canastape-session";
const BASKET_KEY = "canastape-basket";
const FAVORITES_KEY = "canastape-favorites";
const ALERTS_KEY = "canastape-alerts";
const PANTRY_KEY = "canastape-pantry";

function readStorage(key: string): unknown {
  try {
    return JSON.parse(localStorage.getItem(key) ?? "null");
  } catch {
    return null;
  }
}

function writeStorage(key: string, value: unknown) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // A session may still work if browser storage is unavailable.
  }
}

function sessionMarker(): SessionMarker | null {
  const value = readStorage(SESSION_KEY) as Partial<SessionMarker> | null;
  return typeof value?.userId === "string" && value.userId
    ? { userId: value.userId, mergeGuest: value.mergeGuest === true }
    : null;
}

function scope(key: string, userId: string | null): string {
  return userId ? `${key}:${userId}` : key;
}

function readPersisted(key: string, userId: string | null) {
  return readStorage(scope(key, userId)) as { state?: unknown; version?: number } | null;
}

function readLocalData(userId: string | null) {
  const alerts = readPersisted(ALERTS_KEY, userId);
  const pantry = readPersisted(PANTRY_KEY, userId)?.state as { items?: Record<string, PantryItem> } | null;
  return {
    basket: migrateBasketState(readPersisted(BASKET_KEY, userId)?.state, 1),
    favorites: migrateFavoritesState(readPersisted(FAVORITES_KEY, userId)?.state, 1),
    alerts: migrateAlertsState(alerts?.state, alerts?.version ?? 2),
    pantry: { items: pantry?.items ?? {} },
  };
}

function applyLocalData(userId: string | null, data: ReturnType<typeof readLocalData>) {
  useBasketStore.persist?.setOptions({ name: scope(BASKET_KEY, userId) });
  useFavoritesStore.persist?.setOptions({ name: scope(FAVORITES_KEY, userId) });
  useAlertsStore.persist?.setOptions({ name: scope(ALERTS_KEY, userId) });
  usePantryStore.persist?.setOptions({ name: scope(PANTRY_KEY, userId) });
  useBasketStore.setState(data.basket);
  useFavoritesStore.setState(data.favorites);
  useAlertsStore.setState(data.alerts);
  usePantryStore.setState(data.pantry);
}

function basketCards(cards: CardProgram[]): PersistedBasketState["cards"] {
  return { oh: cards.includes("Oh!"), cmr: cards.includes("CMR"), cencosud: cards.includes("Cencosud") };
}

function guestPayload(): GuestMerge {
  const basket = useBasketStore.getState();
  const cards = cardsToApiList(basket.cards);
  const items = Object.entries(basket.items).map(([trade_item_id, item]) => ({
    trade_item_id,
    qty: item.qty,
    ...(item.name ? { cached_name: item.name } : {}),
  }));
  const favorites = Object.values(useFavoritesStore.getState().items).map((item) => ({
    trade_item_id: item.tradeItemId,
    cached_name: item.name,
    ...(item.imageThumbUrl ? { image_thumb_url: item.imageThumbUrl } : {}),
    ...(item.departmentSlug ? { department_slug: item.departmentSlug } : {}),
  }));
  const pantry = Object.values(usePantryStore.getState().items).map((item) => ({
    trade_item_id: item.tradeItemId,
    custom_label: item.name,
    quantity: item.defaultQty,
  }));
  const alerts = useAlertsStore.getState().alerts.filter((alert) => !alert.remoteId).map((alert) => ({
    trade_item_id: alert.tradeItemId,
    product_name: alert.productName,
    target_price_cents: alert.targetPriceCents,
    retailer: alert.retailer,
    is_active: alert.status !== "paused",
  }));
  const hasBasket = items.length > 0 || cards.length > 0 || !basket.includeListedUnknown || basket.maxStores !== 2;

  return {
    ...(hasBasket ? { basket: {
      items,
      cards_held: cards,
      include_listed_unknown: basket.includeListedUnknown,
      max_stores: basket.maxStores,
    } } : {}),
    ...(favorites.length ? { favorites } : {}),
    ...(pantry.length ? { pantry } : {}),
    ...(alerts.length ? { alerts } : {}),
  };
}

function reconcileAccount(userId: string, remote: AccountState, consumeGuest: boolean) {
  const profile = readLocalData(userId);
  const guest = consumeGuest ? readLocalData(null) : undefined;
  const remoteList = remote.active_list;
  const remoteBasket = migrateBasketState({
    items: Object.fromEntries((remoteList?.items ?? []).map((item) => [item.trade_item_id, {
      qty: item.qty, name: item.cached_name, addedAt: item.added_at,
    }])),
    includeListedUnknown: remoteList?.include_listed_unknown,
    maxStores: remoteList?.max_stores,
  }, 1);
  const savedDraft = readPersisted(BASKET_KEY, userId);
  const items = { ...(savedDraft ? profile.basket.items : remoteBasket.items) };
  for (const [id, item] of Object.entries(guest?.basket.items ?? {})) {
    const existing = items[id];
    items[id] = { ...item, ...existing, qty: Math.max(existing?.qty ?? 0, item.qty, remoteBasket.items[id]?.qty ?? 0) };
  }

  const localAlerts = [...profile.alerts.alerts, ...(guest?.alerts.alerts ?? []).filter((alert) => !alert.remoteId)];
  const remoteAlerts = remote.alerts.map((alert) => mapRemoteAlert(alert, localAlerts.find((local) =>
    local.remoteId === alert.alert_id || (local.tradeItemId === alert.trade_item_id && local.retailer === alert.retailer),
  )));
  const pendingAlerts = localAlerts.filter((alert) => !alert.remoteId &&
    !remote.alerts.some((remoteAlert) => remoteAlert.trade_item_id === alert.tradeItemId && remoteAlert.retailer === alert.retailer));
  const favorites = { ...guest?.favorites.items, ...profile.favorites.items };
  if (!readPersisted(FAVORITES_KEY, userId)) {
    for (const item of remote.favorites) {
      favorites[item.trade_item_id] ??= {
        tradeItemId: item.trade_item_id,
        name: item.cached_name,
        imageThumbUrl: item.image_thumb_url,
        departmentSlug: item.department_slug ?? undefined,
        savedAt: item.saved_at,
      };
    }
  }

  if (consumeGuest) {
    applyLocalData(null, {
      basket: migrateBasketState(null, 1),
      favorites: { items: {} },
      alerts: { alerts: [], lastEmail: "" },
      pantry: { items: {} },
    });
  }

  const walletDirty = readStorage(scope("canastape-wallet-pending", userId)) === true;
  const cards = walletDirty
    ? basketCards([...cardsToApiList(profile.basket.cards), ...cardsToApiList(guest?.basket.cards ?? basketCards([]))])
    : basketCards(remote.cards_held);
  const pantry = mapPantryItems(remote.pantry);
  for (const local of Object.values({ ...guest?.pantry.items, ...profile.pantry.items })) {
    const current = pantry[local.tradeItemId];
    if (!current || (profile.pantry.items[local.tradeItemId]?.syncPending &&
      (local.name !== current.name || local.defaultQty !== current.defaultQty))) {
      pantry[local.tradeItemId] = { ...local, remoteId: current?.remoteId ?? local.remoteId, syncPending: true };
    }
  }
  applyLocalData(userId, {
    basket: { ...remoteBasket, ...(savedDraft ? profile.basket : undefined), items, cards },
    favorites: { items: favorites },
    alerts: { alerts: [...remoteAlerts, ...pendingAlerts], lastEmail: profile.alerts.lastEmail || guest?.alerts.lastEmail || "" },
    pantry: { items: pantry },
  });
  return walletDirty;
}

let transition: Promise<void> | null = null;
let walletQueue = Promise.resolve();
let pantryQueue = Promise.resolve();
let sessionRevision = 0;
let rehydratingStorage = false;

function runTransition(operation: () => Promise<void>): Promise<void> {
  if (transition) return transition;
  transition = operation().finally(() => { transition = null; });
  return transition;
}

function resetGuestSession() {
  sessionRevision += 1;
  writeStorage(SESSION_KEY, null);
  applyLocalData(null, readLocalData(null));
  useAuthStore.setState({ status: "guest", user: null, syncError: null, walletError: null, pantryError: null });
}

async function synchronize(user: AccountUser, mergeGuest: boolean) {
  const revision = sessionRevision;
  useAuthStore.setState({ status: "syncing", user, syncError: null });
  try {
    let payload = mergeGuest ? guestPayload() : {};
    let snapshot = await mergeGuestAccount(payload);
    if (revision !== sessionRevision) return;
    if (mergeGuest) {
      let latest = guestPayload();
      while (JSON.stringify(latest) !== JSON.stringify(payload)) {
        payload = latest;
        snapshot = await mergeGuestAccount(payload);
        if (revision !== sessionRevision) return;
        latest = guestPayload();
      }
    }
    const walletDirty = reconcileAccount(user.user_id, snapshot, mergeGuest);
    writeStorage(SESSION_KEY, { userId: user.user_id, mergeGuest: false });
    useAuthStore.setState({ status: "authenticated", syncError: null });
    if (walletDirty) void syncWallet(user.user_id, useAuthStore.getState().cardsHeld);
    if (Object.values(usePantryStore.getState().items).some((item) => item.syncPending)) void syncPantry(user.user_id);
  } catch (error) {
    if (revision !== sessionRevision) return;
    if (error instanceof ApiError && error.status === 401) {
      resetGuestSession();
      useAuthStore.setState({ syncError: "Tu sesión venció. Vuelve a iniciar sesión para sincronizar." });
      return;
    }
    useAuthStore.setState({ syncError: "No se pudo sincronizar. Puedes volver a intentarlo." });
  }
}

function syncWallet(userId: string, cards: CardProgram[]): Promise<void> {
  const revision = sessionRevision;
  const key = scope("canastape-wallet-pending", userId);
  writeStorage(key, true);
  walletQueue = walletQueue.then(async () => {
    const state = useAuthStore.getState();
    if (revision !== sessionRevision || state.status !== "authenticated" || state.user?.user_id !== userId) return;
    try {
      await replaceCardWallet(cards);
      if (revision === sessionRevision && useAuthStore.getState().cardsHeld === cards) {
        writeStorage(key, null);
        useAuthStore.setState({ walletError: null });
      }
    } catch {
      if (revision === sessionRevision) {
        useAuthStore.setState({ walletError: "No se pudieron sincronizar las tarjetas. Puedes reintentar." });
      }
    }
  });
  return walletQueue;
}

function syncPantry(userId: string): Promise<void> {
  const revision = sessionRevision;
  const hasSession = () => {
    const state = useAuthStore.getState();
    return revision === sessionRevision && state.status === "authenticated" && state.user?.user_id === userId;
  };
  pantryQueue = pantryQueue.then(async () => {
    if (!hasSession()) return;
    const items = usePantryStore.getState().items;
    let failed = false;
    for (const item of Object.values(items)) {
      if (!item.syncPending) continue;
      if (!hasSession()) return;
      const body = { trade_item_id: item.tradeItemId, custom_label: item.name, quantity: item.defaultQty };
      try {
        let saved;
        if (item.remoteId) {
          saved = await updatePantryItem(item.remoteId, body);
        } else {
          try {
            saved = await createPantryItem(body);
          } catch (error) {
            if (!(error instanceof ApiError && error.status === 409) || !hasSession()) throw error;
            const existing = (await listPantryItems()).find((row) => row.trade_item_id === item.tradeItemId);
            if (!existing || !hasSession()) throw error;
            saved = await updatePantryItem(existing.pantry_item_id, body);
          }
        }
        if (revision !== sessionRevision) return;
        usePantryStore.setState((state) => {
          const current = state.items[item.tradeItemId];
          if (!current) return state;
          const synced = { ...current, remoteId: saved.pantry_item_id, syncPending: current !== item };
          return { items: { ...state.items, [item.tradeItemId]: synced } };
        });
      } catch {
        failed = true;
      }
    }
    if (revision === sessionRevision) {
      useAuthStore.setState({ pantryError: failed ? "No se pudo sincronizar la despensa. Puedes reintentar." : null });
    }
  });
  return pantryQueue;
}

async function restoreSession() {
  const marker = sessionMarker();
  if (!marker) return;
  const revision = sessionRevision;
  useAuthStore.setState({ status: "syncing", syncError: null });
  try {
    const user = await getAccountUser();
    if (revision !== sessionRevision) return;
    await synchronize(user, marker.userId === user.user_id && marker.mergeGuest);
  } catch (error) {
    if (revision !== sessionRevision) return;
    if (error instanceof ApiError && error.status === 401) resetGuestSession();
    else useAuthStore.setState({ syncError: "No se pudo recuperar la sesión. Puedes reintentar." });
  }
}

function authenticate(request: () => Promise<AccountUser>) {
  if (useAuthStore.getState().status !== "guest") return Promise.resolve();
  return runTransition(async () => {
    const revision = sessionRevision;
    useAuthStore.setState({ status: "syncing", syncError: null });
    let user: AccountUser;
    try {
      user = await request();
    } catch (error) {
      if (revision === sessionRevision) useAuthStore.setState({ status: "guest" });
      throw error;
    }
    if (revision !== sessionRevision) return;
    const mergeGuest = Object.keys(guestPayload()).length > 0;
    writeStorage(SESSION_KEY, { userId: user.user_id, mergeGuest });
    await synchronize(user, mergeGuest);
  });
}

export const useAuthStore = create<AuthStore>((set, get) => ({
  status: sessionMarker() ? "syncing" : "guest",
  user: null,
  cardsHeld: cardsToApiList(useBasketStore.getState().cards),
  syncError: null,
  walletError: null,
  pantryError: null,
  initialize: () => get().status === "authenticated" ? Promise.resolve() : runTransition(restoreSession),
  login: (input) => authenticate(() => loginAccount(input)),
  register: (input) => authenticate(() => registerAccount(input)),
  syncFromServer: () => runTransition(async () => {
    const { status, user } = get();
    const marker = sessionMarker();
    if (status === "syncing" && user && (!marker || marker.userId === user.user_id)) {
      await synchronize(user, marker?.mergeGuest ?? Boolean(Object.keys(guestPayload()).length));
    }
    else await restoreSession();
  }),
  setCardsHeld: (cards) => {
    const previous = get().cardsHeld;
    if (previous.length !== cards.length || cards.some((card) => !previous.includes(card))) {
      useBasketStore.setState({ cards: basketCards(cards) });
      return walletQueue;
    }
    const { user, cardsHeld, status } = get();
    return user && status === "authenticated" ? syncWallet(user.user_id, cardsHeld) : Promise.resolve();
  },
  syncPantry: () => {
    const { status, user } = get();
    return user && status === "authenticated" ? syncPantry(user.user_id) : Promise.resolve();
  },
  logout: () => runTransition(async () => {
    const previous = get().status;
    const revision = sessionRevision;
    set({ status: "syncing", syncError: null });
    try {
      await Promise.all([walletQueue, pantryQueue]);
      if (revision !== sessionRevision) return;
      await logoutAccount();
    } catch (error) {
      if (revision !== sessionRevision) return;
      if (!(error instanceof ApiError && error.status === 401)) {
        set({ status: previous, syncError: "No se pudo cerrar la sesión. Puedes reintentar." });
        return;
      }
    }
    if (revision === sessionRevision) resetGuestSession();
  }),
}));

useBasketStore.subscribe((state, previous) => {
  if (state.cards === previous.cards) return;
  const cards = cardsToApiList(state.cards);
  const { cardsHeld, status, user } = useAuthStore.getState();
  if (cards.length === cardsHeld.length && cards.every((card) => cardsHeld.includes(card))) return;
  useAuthStore.setState({ cardsHeld: cards });
  if (!rehydratingStorage && status === "authenticated" && user) void syncWallet(user.user_id, cards);
});

usePantryStore.subscribe((state, previous) => {
  const { status, user } = useAuthStore.getState();
  if (rehydratingStorage || status !== "authenticated" || !user) return;
  const changes = Object.values(state.items).some((item) => {
    const before = previous.items[item.tradeItemId];
    return item.syncPending && (item.name !== before?.name || item.defaultQty !== before.defaultQty);
  });
  if (changes) void syncPantry(user.user_id);
});

function handleSessionChange(event: StorageEvent) {
  if (event.key !== SESSION_KEY) {
    const stores = [useBasketStore, useFavoritesStore, useAlertsStore, usePantryStore];
    const store = stores.find((candidate) => candidate.persist?.getOptions().name === event.key);
    if (store) {
      rehydratingStorage = true;
      try {
        void store.persist.rehydrate();
      } finally {
        rehydratingStorage = false;
      }
    }
    return;
  }
  const marker = sessionMarker();
  const state = useAuthStore.getState();
  if (marker && state.user?.user_id === marker.userId) return;

  sessionRevision += 1;
  useAuthStore.setState({ status: marker ? "syncing" : "guest", user: null, syncError: null, walletError: null, pantryError: null });
  applyLocalData(null, readLocalData(null));
  if (marker) {
    const revision = sessionRevision;
    const initialize = () => {
      if (revision === sessionRevision) void useAuthStore.getState().initialize();
    };
    if (transition) void transition.then(initialize, initialize);
    else initialize();
  }
}

if (typeof window !== "undefined") {
  window.addEventListener("storage", handleSessionChange);
  import.meta.hot?.dispose(() => window.removeEventListener("storage", handleSessionChange));
}
