import { beforeEach, expect, it, vi } from "vitest";

import * as account from "@/api/account";
import { useAlertsStore } from "@/store/alertsStore";
import { useAuthStore } from "@/store/authStore";
import { useBasketStore } from "@/store/basketStore";
import { useFavoritesStore } from "@/store/favoritesStore";
import { usePantryStore } from "@/store/pantryStore";

vi.mock("@/api/account", () => ({
  getAccountUser: vi.fn(),
  loginAccount: vi.fn(),
  logoutAccount: vi.fn(),
  mergeGuestAccount: vi.fn(),
  replaceCardWallet: vi.fn(),
}));

const user = {
  user_id: "alice",
  email: "alice@example.com",
  display_name: "Alice",
  created_at: "2026-12-11T00:00:00Z",
  updated_at: "2026-12-11T00:00:00Z",
};

const empty = { cards_held: [], active_list: null, favorites: [], pantry: [], alerts: [] };

beforeEach(() => {
  vi.resetAllMocks();
  localStorage.clear();
  useBasketStore.setState({ items: {}, cards: { oh: false, cmr: false, cencosud: false } });
  useFavoritesStore.setState({ items: {} });
  useAlertsStore.setState({ alerts: [], lastEmail: "" });
  usePantryStore.setState({ items: {} });
});

it("starts in guest mode without probing a missing cookie", async () => {
  await useAuthStore.getState().initialize();
  expect(useAuthStore.getState().status).toBe("guest");
  expect(account.getAccountUser).not.toHaveBeenCalled();
});

it("retries a failed merge without dropping guest data and isolates a later session", async () => {
  useBasketStore.getState().addItem("rice", 2, "Arroz");
  useBasketStore.getState().toggleCard("oh");
  useFavoritesStore.getState().toggleFavorite({ tradeItemId: "oil", name: "Aceite" });
  useAlertsStore.getState().upsertAlert({
    tradeItemId: "rice", productName: "Arroz", targetPriceCents: 500, retailer: "any", email: "local@example.com",
  });
  usePantryStore.getState().addItem({ tradeItemId: "milk", name: "Leche" });
  vi.mocked(account.loginAccount).mockResolvedValueOnce(user);
  vi.mocked(account.mergeGuestAccount).mockRejectedValueOnce(new Error("Offline"));

  await useAuthStore.getState().login({ email: user.email, password: "password" });
  expect(useAuthStore.getState()).toMatchObject({ status: "syncing", syncError: expect.any(String) });
  expect(useBasketStore.getState().items.rice.qty).toBe(2);
  expect(account.mergeGuestAccount).toHaveBeenCalledWith({
    basket: expect.objectContaining({ items: [{ trade_item_id: "rice", qty: 2, cached_name: "Arroz" }], cards_held: ["Oh!"] }),
    favorites: [{ trade_item_id: "oil", cached_name: "Aceite" }],
    pantry: [{ trade_item_id: "milk", custom_label: "Leche", quantity: 1 }],
    alerts: [{ trade_item_id: "rice", product_name: "Arroz", target_price_cents: 500, retailer: "any", is_active: true }],
  });

  vi.mocked(account.mergeGuestAccount).mockResolvedValueOnce({ ...empty, cards_held: ["Oh!"] });
  await useAuthStore.getState().syncFromServer();
  expect(useAuthStore.getState()).toMatchObject({ status: "authenticated", cardsHeld: ["Oh!"] });

  vi.mocked(account.replaceCardWallet).mockResolvedValueOnce({ cards_held: ["CMR"] });
  await useAuthStore.getState().setCardsHeld(["CMR"]);
  expect(account.replaceCardWallet).toHaveBeenCalledWith(["CMR"]);
  expect(useBasketStore.getState().cards.cmr).toBe(true);

  await useAuthStore.getState().logout();
  expect(useAuthStore.getState().status).toBe("guest");
  expect(useBasketStore.getState().items).toEqual({});
  expect(useFavoritesStore.getState().items).toEqual({});
  expect(useAlertsStore.getState().alerts).toEqual([]);
  expect(usePantryStore.getState().items).toEqual({});

  vi.mocked(account.loginAccount).mockResolvedValueOnce({ ...user, user_id: "bob", email: "bob@example.com" });
  vi.mocked(account.mergeGuestAccount).mockResolvedValueOnce(empty);
  await useAuthStore.getState().login({ email: "bob@example.com", password: "password" });
  expect(account.mergeGuestAccount).toHaveBeenLastCalledWith({});
  await useAuthStore.getState().logout();
});

it("keeps a cleared basket and a removed favorite cleared when restoring the account", async () => {
  const timestamp = user.created_at;
  const snapshot: account.AccountState = {
    ...empty,
    active_list: {
      list_id: "saved", name: "Lista remota", is_active: true, created_at: timestamp, updated_at: timestamp,
      items: [{ trade_item_id: "rice", qty: 2, cached_name: "Arroz", added_at: timestamp }],
    },
    favorites: [{ trade_item_id: "oil", cached_name: "Aceite", saved_at: timestamp }],
  };
  vi.mocked(account.loginAccount).mockResolvedValueOnce(user);
  vi.mocked(account.getAccountUser).mockResolvedValue(user);
  vi.mocked(account.mergeGuestAccount).mockResolvedValue(snapshot);
  await useAuthStore.getState().login({ email: user.email, password: "password" });
  expect(useBasketStore.getState().items.rice.qty).toBe(2);
  expect(useFavoritesStore.getState().items.oil.name).toBe("Aceite");

  useBasketStore.getState().clearBasket();
  useFavoritesStore.getState().removeFavorite("oil");
  await useAuthStore.getState().syncFromServer();

  expect(account.getAccountUser).toHaveBeenCalledOnce();
  expect(useBasketStore.getState().items).toEqual({});
  expect(useFavoritesStore.getState().items).toEqual({});
  await useAuthStore.getState().logout();
});

it("loads the active profile's updated draft when another tab writes it", async () => {
  vi.mocked(account.loginAccount).mockResolvedValueOnce(user);
  vi.mocked(account.mergeGuestAccount).mockResolvedValueOnce(empty);
  await useAuthStore.getState().login({ email: user.email, password: "password" });
  useBasketStore.getState().addItem("rice", 1, "Arroz");

  const key = "canastape-basket:alice";
  const newValue = JSON.stringify({ state: { items: {} }, version: 1 });
  localStorage.setItem(key, newValue);
  window.dispatchEvent(new StorageEvent("storage", { key, newValue }));

  useBasketStore.getState().addItem("milk", 1, "Leche");
  expect(Object.keys(useBasketStore.getState().items)).toEqual(["milk"]);
  expect(account.replaceCardWallet).not.toHaveBeenCalled();
  await useAuthStore.getState().logout();
});

it("resumes an interrupted guest merge when another tab publishes a pending session", async () => {
  vi.mocked(account.getAccountUser).mockResolvedValue(user);
  vi.mocked(account.mergeGuestAccount).mockResolvedValue(empty);
  const key = "canastape-session";
  const newValue = JSON.stringify({ userId: user.user_id, mergeGuest: true });
  localStorage.setItem(key, newValue);
  window.dispatchEvent(new StorageEvent("storage", { key, newValue }));

  await expect.poll(() => useAuthStore.getState().status).toBe("authenticated");
  expect(account.mergeGuestAccount).toHaveBeenCalledOnce();
  await useAuthStore.getState().logout();
});
