import { createPriceAlert, deletePriceAlert, updatePriceAlert, type AccountUser } from "@/api/account";
import { ApiError } from "@/api/client";
import { useAlertsStore, type PriceAlert, type UpsertPriceAlertInput } from "@/store/alertsStore";
import { useAuthStore } from "@/store/authStore";

async function applyRemoteAlertChange<T, Result>(
  user: AccountUser,
  request: Promise<T>,
  apply: (response: T) => Result,
): Promise<Result | undefined> {
  const isCurrentAccount = () => {
    const current = useAuthStore.getState();
    return current.status === "authenticated" && current.user === user;
  };

  let response: T;
  try {
    response = await request;
  } catch (error) {
    if (isCurrentAccount()) throw error;
    return;
  }

  if (isCurrentAccount()) return apply(response);
}

export async function savePriceAlert(input: UpsertPriceAlertInput): Promise<PriceAlert | undefined> {
  const { status, user } = useAuthStore.getState();
  const alertsStore = useAlertsStore.getState();
  if (status === "guest") return alertsStore.upsertAlert(input);
  if (status !== "authenticated" || !user) return;

  const existing = alertsStore.alerts.find((alert) =>
    alert.tradeItemId === input.tradeItemId && alert.retailer === input.retailer,
  );
  const request = existing?.remoteId
    ? updatePriceAlert(existing.remoteId, { target_price_cents: input.targetPriceCents })
    : createPriceAlert({
      trade_item_id: input.tradeItemId,
      product_name: input.productName,
      retailer: input.retailer,
      target_price_cents: input.targetPriceCents,
      is_active: existing?.status !== "paused",
    });

  return applyRemoteAlertChange(user, request, (remote) => alertsStore.saveRemoteAlert(remote, existing?.id));
}

export async function removePriceAlert(alert: PriceAlert): Promise<boolean | undefined> {
  const { status, user } = useAuthStore.getState();
  if (status === "syncing" || (status === "authenticated" && !user)) return;

  const removeLocalAlert = () => {
    useAlertsStore.getState().removeAlert(alert.id);
    return true;
  };

  if (!user || !alert.remoteId) return removeLocalAlert();

  const request = deletePriceAlert(alert.remoteId).catch((error: unknown) => {
    if (!(error instanceof ApiError) || error.status !== 404) throw error;
  });
  return applyRemoteAlertChange(user, request, removeLocalAlert);
}
