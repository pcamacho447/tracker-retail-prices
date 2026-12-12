import { beforeEach, describe, expect, it } from "vitest";

import { migrateAlertsState, useAlertsStore } from "@/store/alertsStore";

describe("alertsStore", () => {
  beforeEach(() => {
    useAlertsStore.setState({ alerts: [], lastEmail: "" });
  });

  it("upsertAlert normalizes input, sets status local_saved, updates lastEmail, and returns alert", () => {
    const saved = useAlertsStore.getState().upsertAlert({
      tradeItemId: " ti_arroz ",
      productName: " Arroz Costeño 5kg ",
      targetPriceCents: 1899.6,
      retailer: "any",
      email: " comprador@example.com ",
    });

    expect(saved.id).toMatch(/^al_/);
    expect(saved.tradeItemId).toBe("ti_arroz");
    expect(saved.productName).toBe("Arroz Costeño 5kg");
    expect(saved.targetPriceCents).toBe(1900);
    expect(saved.retailer).toBe("any");
    expect(saved.email).toBe("comprador@example.com");
    expect(saved.status).toBe("local_saved");
    expect(typeof saved.createdAt).toBe("string");

    const state = useAlertsStore.getState();
    expect(state.alerts).toHaveLength(1);
    expect(state.alerts[0]).toEqual(saved);
    expect(state.lastEmail).toBe("comprador@example.com");
  });

  it("replaces existing alert for the same tradeItemId and retailer while preserving id", () => {
    const first = useAlertsStore.getState().upsertAlert({
      tradeItemId: "ti_arroz",
      productName: "Arroz Costeño 5kg",
      targetPriceCents: 2000,
      retailer: "plazavea",
      email: "uno@example.com",
    });

    const updated = useAlertsStore.getState().upsertAlert({
      tradeItemId: "ti_arroz",
      productName: "Arroz Costeño Extra 5kg",
      targetPriceCents: 1850,
      retailer: "plazavea",
      email: "dos@example.com",
    });

    const state = useAlertsStore.getState();
    expect(state.alerts).toHaveLength(1);
    expect(updated.id).toBe(first.id);
    expect(updated.productName).toBe("Arroz Costeño Extra 5kg");
    expect(updated.targetPriceCents).toBe(1850);
    expect(updated.email).toBe("dos@example.com");
    expect(state.lastEmail).toBe("dos@example.com");
  });

  it("allows coexisting alerts for the same tradeItemId with different retailers", () => {
    useAlertsStore.getState().upsertAlert({
      tradeItemId: "ti_leche",
      productName: "Leche Gloria 400g",
      targetPriceCents: 380,
      retailer: "any",
      email: "user@example.com",
    });
    useAlertsStore.getState().upsertAlert({
      tradeItemId: "ti_leche",
      productName: "Leche Gloria 400g",
      targetPriceCents: 360,
      retailer: "metro",
      email: "user@example.com",
    });

    const { alerts } = useAlertsStore.getState();
    expect(alerts).toHaveLength(2);
    expect(alerts.map((a) => a.retailer)).toEqual(["any", "metro"]);
  });

  it("removeAlert and clearAlerts preserve lastEmail", () => {
    const first = useAlertsStore.getState().upsertAlert({
      tradeItemId: "ti_1",
      productName: "Producto 1",
      targetPriceCents: 500,
      retailer: "any",
      email: "persist@example.com",
    });
    const second = useAlertsStore.getState().upsertAlert({
      tradeItemId: "ti_2",
      productName: "Producto 2",
      targetPriceCents: 700,
      retailer: "wong",
      email: "persist@example.com",
    });

    useAlertsStore.getState().removeAlert(first.id);
    expect(useAlertsStore.getState().alerts).toEqual([second]);
    expect(useAlertsStore.getState().lastEmail).toBe("persist@example.com");

    useAlertsStore.getState().clearAlerts();
    expect(useAlertsStore.getState().alerts).toEqual([]);
    expect(useAlertsStore.getState().lastEmail).toBe("persist@example.com");
  });

  it("migrateAlertsState tolerates null/corrupted data and filters invalid entries", () => {
    expect(migrateAlertsState(null, 1)).toEqual({ alerts: [], lastEmail: "" });
    expect(migrateAlertsState("bad-data", 1)).toEqual({ alerts: [], lastEmail: "" });

    const migrated = migrateAlertsState(
      {
        lastEmail: "saved@example.com",
        alerts: [
          {
            id: "al_valid",
            tradeItemId: "ti_ok",
            productName: "Aceite Primor 1L",
            targetPriceCents: 890.4,
            retailer: "tottus",
            email: "saved@example.com",
            createdAt: "2026-12-10T00:00:00.000Z",
            status: "local_saved",
          },
          {
            id: "al_bad_price",
            tradeItemId: "ti_bad1",
            productName: "Aceite",
            targetPriceCents: 0,
            retailer: "any",
            email: "a@b.com",
            createdAt: "2026-12-10T00:00:00.000Z",
            status: "local_saved",
          },
          {
            id: "al_bad_retailer",
            tradeItemId: "ti_bad2",
            productName: "Aceite",
            targetPriceCents: 500,
            retailer: "vivanda",
            email: "a@b.com",
            createdAt: "2026-12-10T00:00:00.000Z",
            status: "local_saved",
          },
          {
            id: "al_bad_status",
            tradeItemId: "ti_bad3",
            productName: "Aceite",
            targetPriceCents: 500,
            retailer: "any",
            email: "a@b.com",
            createdAt: "2026-12-10T00:00:00.000Z",
            status: "active",
          },
          {
            id: "al_empty_email",
            tradeItemId: "ti_bad4",
            productName: "Aceite",
            targetPriceCents: 500,
            retailer: "any",
            email: "   ",
            createdAt: "2026-12-10T00:00:00.000Z",
            status: "local_saved",
          },
          null,
        ],
      },
      1,
    );

    expect(migrated.lastEmail).toBe("saved@example.com");
    expect(migrated.alerts).toHaveLength(1);
    expect(migrated.alerts[0]).toEqual({
      id: "al_valid",
      tradeItemId: "ti_ok",
      productName: "Aceite Primor 1L",
      targetPriceCents: 890,
      retailer: "tottus",
      email: "saved@example.com",
      createdAt: "2026-12-10T00:00:00.000Z",
      status: "local_saved",
    });

    const fallbackEmail = migrateAlertsState({ alerts: [], lastEmail: 123 }, 1);
    expect(fallbackEmail.lastEmail).toBe("");
  });

  it("preserves v2 alert identities and sync states", () => {
    const statuses = ["local_saved", "synced", "triggered", "paused"] as const;
    const alerts = statuses.map((status, index) => ({
      id: `local_${index}`,
      remoteId: index === 0 ? undefined : `remote_${index}`,
      tradeItemId: `ti_${index}`,
      productName: "Arroz",
      targetPriceCents: 500,
      retailer: "any",
      email: "",
      createdAt: "2026-12-10T00:00:00Z",
      status,
    }));

    expect(migrateAlertsState({ alerts }, 2).alerts).toEqual(alerts);
    expect(useAlertsStore.persist.getOptions().version).toBe(2);
  });
});
