import { create } from "zustand";
import { persist } from "zustand/middleware";

import type { Retailer } from "@/api/client";
import { ALL_RETAILERS } from "@/lib/format";

export type PriceAlert = {
  id: string;
  tradeItemId: string;
  productName: string;
  targetPriceCents: number;
  retailer: "any" | Retailer;
  email: string;
  createdAt: string;
  status: "local_saved";
};

export type UpsertPriceAlertInput = {
  tradeItemId: string;
  productName: string;
  targetPriceCents: number;
  retailer: "any" | Retailer;
  email: string;
};

export type PersistedAlertsState = {
  alerts: PriceAlert[];
  lastEmail: string;
};

export type AlertsStore = PersistedAlertsState & {
  upsertAlert: (input: UpsertPriceAlertInput) => PriceAlert;
  removeAlert: (id: string) => void;
  clearAlerts: () => void;
};

const DEFAULT_STATE: PersistedAlertsState = {
  alerts: [],
  lastEmail: "",
};

function generateAlertId(): string {
  return `al_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

function isValidRetailer(value: unknown): value is "any" | Retailer {
  return (
    value === "any" ||
    (typeof value === "string" && (ALL_RETAILERS as readonly string[]).includes(value))
  );
}

export function migrateAlertsState(
  persisted: unknown,
  _version: number,
): PersistedAlertsState {
  if (!persisted || typeof persisted !== "object") {
    return { alerts: [], lastEmail: "" };
  }

  const raw = persisted as Record<string, unknown>;
  const rawAlerts = Array.isArray(raw.alerts) ? raw.alerts : [];
  const cleanAlerts: PriceAlert[] = [];

  for (const item of rawAlerts) {
    if (!item || typeof item !== "object") continue;
    const obj = item as Record<string, unknown>;

    const tradeItemId =
      typeof obj.tradeItemId === "string" ? obj.tradeItemId.trim() : "";
    const productName =
      typeof obj.productName === "string" ? obj.productName.trim() : "";
    const email = typeof obj.email === "string" ? obj.email.trim() : "";
    const rawCents = Number(obj.targetPriceCents);
    const targetPriceCents = Math.round(rawCents);

    if (!tradeItemId || !productName || !email) continue;
    if (!Number.isFinite(rawCents) || targetPriceCents <= 0) continue;
    if (!isValidRetailer(obj.retailer)) continue;
    if (typeof obj.createdAt !== "string") continue;
    if (obj.status !== "local_saved") continue;

    const id =
      typeof obj.id === "string" && obj.id.trim().length > 0
        ? obj.id.trim()
        : generateAlertId();

    cleanAlerts.push({
      id,
      tradeItemId,
      productName,
      targetPriceCents,
      retailer: obj.retailer,
      email,
      createdAt: obj.createdAt,
      status: "local_saved",
    });
  }

  const lastEmail = typeof raw.lastEmail === "string" ? raw.lastEmail : "";

  return {
    alerts: cleanAlerts,
    lastEmail,
  };
}

export const useAlertsStore = create<AlertsStore>()(
  persist(
    (set) => ({
      ...DEFAULT_STATE,
      upsertAlert: (input) => {
        const tradeItemId = input.tradeItemId.trim();
        const productName = input.productName.trim();
        const email = input.email.trim();
        const targetPriceCents = Math.round(input.targetPriceCents);
        const createdAt = new Date().toISOString();

        let savedAlert!: PriceAlert;

        set((state) => {
          const existingIndex = state.alerts.findIndex(
            (a) => a.tradeItemId === tradeItemId && a.retailer === input.retailer,
          );

          if (existingIndex >= 0) {
            const existing = state.alerts[existingIndex];
            savedAlert = {
              id: existing.id,
              tradeItemId,
              productName,
              targetPriceCents,
              retailer: input.retailer,
              email,
              createdAt,
              status: "local_saved",
            };
            const nextAlerts = [...state.alerts];
            nextAlerts[existingIndex] = savedAlert;
            return {
              alerts: nextAlerts,
              lastEmail: email,
            };
          }

          savedAlert = {
            id: generateAlertId(),
            tradeItemId,
            productName,
            targetPriceCents,
            retailer: input.retailer,
            email,
            createdAt,
            status: "local_saved",
          };
          return {
            alerts: [...state.alerts, savedAlert],
            lastEmail: email,
          };
        });

        return savedAlert;
      },
      removeAlert: (id) =>
        set((state) => ({
          alerts: state.alerts.filter((a) => a.id !== id),
        })),
      clearAlerts: () => set({ alerts: [] }),
    }),
    {
      name: "canastape-alerts",
      version: 1,
      migrate: migrateAlertsState,
      partialize: (s) => ({
        alerts: s.alerts,
        lastEmail: s.lastEmail,
      }),
    },
  ),
);
