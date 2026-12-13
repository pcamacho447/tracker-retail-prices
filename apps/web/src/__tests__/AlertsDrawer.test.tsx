import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { createPriceAlert, deletePriceAlert, updatePriceAlert } from "@/api/account";
import { fetchSearch } from "@/api/client";
import { AlertsDrawer } from "@/components/AlertsDrawer";
import { useAlertsStore } from "@/store/alertsStore";
import { useAuthStore } from "@/store/authStore";
import { useBasketStore } from "@/store/basketStore";

vi.mock("@tanstack/react-router", () => ({
  Link: ({ to, children }: { to: string; children: ReactNode }) => <a href={to}>{children}</a>,
}));

vi.mock("@/api/account", () => ({
  createPriceAlert: vi.fn(),
  deletePriceAlert: vi.fn(),
  updatePriceAlert: vi.fn(),
}));

vi.mock("@/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/client")>()),
  fetchSearch: vi.fn(),
}));

const now = "2026-12-10T21:00:00Z";
const remoteAlert = {
  alert_id: "remote-1",
  trade_item_id: "arroz",
  product_name: "Arroz",
  target_price_cents: 950,
  retailer: "metro" as const,
  is_active: true,
  last_triggered_at: now,
  created_at: now,
  updated_at: now,
};

function authenticate() {
  useAuthStore.setState({ status: "authenticated", user: {
    user_id: "user-1", email: "user@example.test", display_name: null, created_at: now, updated_at: now,
  } });
}

function renderDrawer() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <AlertsDrawer open onOpenChange={vi.fn()} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.resetAllMocks();
  useAlertsStore.setState({ alerts: [], lastEmail: "" });
  useAuthStore.setState({ status: "guest", user: null });
  useBasketStore.getState().clearBasket();
});

describe("AlertsDrawer", () => {
  it("keeps guest edits and removals local and quick-adds an alert product", async () => {
    const user = userEvent.setup();
    const alert = useAlertsStore.getState().upsertAlert({
      tradeItemId: "arroz",
      productName: "Arroz",
      targetPriceCents: 950,
      retailer: "metro",
      email: "guest@example.test",
    });
    renderDrawer();

    expect(screen.getByRole("dialog", { name: "Alertas de precio" })).toBeInTheDocument();
    expect(screen.getByText(/Guardadas en este navegador/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Editar alerta de Arroz/i }));
    const target = screen.getByRole("textbox", { name: /Precio objetivo/i });
    await user.clear(target);
    await user.type(target, "8,45");
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));

    expect(await screen.findByText("S/ 8.45")).toBeInTheDocument();
    expect(useAlertsStore.getState().alerts).toEqual([expect.objectContaining({
      id: alert.id, email: "guest@example.test", targetPriceCents: 845,
    })]);
    await user.click(screen.getByRole("button", { name: /Agregar Arroz a mi lista/i }));
    expect(useBasketStore.getState().items.arroz.qty).toBe(1);

    await user.click(screen.getByRole("button", { name: /Eliminar alerta de Arroz/i }));
    expect(await screen.findByText(/Aún no tienes alertas/i)).toBeInTheDocument();
    expect(createPriceAlert).not.toHaveBeenCalled();
    expect(updatePriceAlert).not.toHaveBeenCalled();
    expect(deletePriceAlert).not.toHaveBeenCalled();
  });

  it("shows triggered alerts and keeps a synced alert until its remote deletion succeeds", async () => {
    const user = userEvent.setup();
    authenticate();
    useAlertsStore.getState().saveRemoteAlert(remoteAlert);
    vi.mocked(updatePriceAlert).mockResolvedValue({ ...remoteAlert, target_price_cents: 880 });
    vi.mocked(deletePriceAlert).mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(undefined);
    renderDrawer();

    expect(screen.getByText("Meta alcanzada")).toBeInTheDocument();
    expect(screen.getByText(/Sincronizadas con tu cuenta/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Editar alerta de Arroz/i }));
    const target = screen.getByRole("textbox", { name: /Precio objetivo/i });
    await user.clear(target);
    await user.type(target, "8.80");
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByText("S/ 8.80")).toBeInTheDocument();
    expect(updatePriceAlert).toHaveBeenCalledWith("remote-1", { target_price_cents: 880 });

    await user.click(screen.getByRole("button", { name: /Eliminar alerta de Arroz/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/No pudimos eliminar/i);
    expect(useAlertsStore.getState().alerts[0].remoteId).toBe("remote-1");
    await user.click(screen.getByRole("button", { name: /Eliminar alerta de Arroz/i }));
    expect(await screen.findByText(/Aún no tienes alertas/i)).toBeInTheDocument();
    expect(deletePriceAlert).toHaveBeenLastCalledWith("remote-1");
  });

  it("creates a synced alert from a catalog result and saves the server id", async () => {
    const user = userEvent.setup();
    authenticate();
    vi.mocked(fetchSearch).mockResolvedValue({
      snapshot_id: "snapshot", total: 1, page: 1, page_size: 5,
      items: [{
        trade_item_id: "arroz", slug: "arroz", canonical_name: "Arroz",
        department_slug: "abarrotes", department_label: "Abarrotes", fallback_image_urls: [],
        min_selling_cents: 1000, max_selling_cents: 1000, min_effective_cents: 1000,
        n_retailers: 1, spread_pct: 0, has_card_offer: false, has_promo_offer: false, has_real_drop: false,
      }],
    });
    vi.mocked(createPriceAlert).mockResolvedValue({
      ...remoteAlert, retailer: "any", target_price_cents: 900, last_triggered_at: null,
    });
    renderDrawer();

    await user.type(screen.getByRole("searchbox", { name: "Buscar producto" }), "Arroz");
    await user.click(await screen.findByRole("button", { name: /Arroz/ }));
    await user.click(screen.getByRole("button", { name: "Guardar alerta" }));

    expect(await screen.findByText("Activa")).toBeInTheDocument();
    expect(createPriceAlert).toHaveBeenCalledWith({
      trade_item_id: "arroz", product_name: "Arroz", target_price_cents: 900, retailer: "any", is_active: true,
    });
    expect(useAlertsStore.getState().alerts[0]).toMatchObject({ remoteId: "remote-1", status: "synced" });
  });
});
