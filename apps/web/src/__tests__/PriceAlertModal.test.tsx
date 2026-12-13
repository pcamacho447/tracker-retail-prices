import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { createPriceAlert, deletePriceAlert, updatePriceAlert } from "@/api/account";
import { PriceAlertModal } from "@/components/PriceAlertModal";
import { useAlertsStore } from "@/store/alertsStore";
import { useAuthStore } from "@/store/authStore";

vi.mock("@/api/account", () => ({
  createPriceAlert: vi.fn(),
  deletePriceAlert: vi.fn(),
  updatePriceAlert: vi.fn(),
}));

const now = "2026-12-10T21:00:00Z";
const remoteAlert = {
  alert_id: "remote-1",
  trade_item_id: "ti_arroz",
  product_name: "Arroz Costeño 5kg",
  target_price_cents: 1800,
  retailer: "any" as const,
  is_active: true,
  last_triggered_at: null,
  created_at: now,
  updated_at: now,
};

function authenticate(userId = "user-1") {
  useAuthStore.setState({ status: "authenticated", user: {
    user_id: userId, email: `${userId}@example.test`, display_name: null, created_at: now, updated_at: now,
  } });
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: Error) => void;
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, resolve, reject };
}

function renderAccountAlert() {
  render(
    <PriceAlertModal
      open
      onOpenChange={vi.fn()}
      tradeItemId={remoteAlert.trade_item_id}
      productName={remoteAlert.product_name}
      currentMinCents={2000}
      availableRetailers={["plazavea", "metro"]}
    />,
  );
}

describe("PriceAlertModal", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    useAuthStore.setState({ status: "guest", user: null, syncError: null });
    useAlertsStore.setState({ alerts: [], lastEmail: "" });
  });

  it("renders -10%, -15%, and Mínimo 30d presets when min30dCents < currentMinCents, and hides Mínimo 30d otherwise", async () => {
    const onOpenChange = vi.fn();
    const { rerender } = render(
      <PriceAlertModal
        open={true}
        onOpenChange={onOpenChange}
        tradeItemId="ti_arroz"
        productName="Arroz Costeño 5kg"
        currentMinCents={2000}
        min30dCents={1650}
        availableRetailers={["plazavea", "metro"]}
      />,
    );

    const btn10 = screen.getByRole("button", { name: /-10% \(S\/ 18\.00\)/i });
    const btn15 = screen.getByRole("button", { name: /-15% \(S\/ 17\.00\)/i });
    const btn30d = screen.getByRole("button", { name: /Mínimo 30d \(S\/ 16\.50\)/i });

    expect(btn10).toBeInTheDocument();
    expect(btn15).toBeInTheDocument();
    expect(btn30d).toBeInTheDocument();

    await userEvent.click(btn15);
    expect(screen.getByLabelText(/Avísame cuando baje de/i)).toHaveValue(17);

    await userEvent.click(btn30d);
    expect(screen.getByLabelText(/Avísame cuando baje de/i)).toHaveValue(16.5);

    rerender(
      <PriceAlertModal
        open={true}
        onOpenChange={onOpenChange}
        tradeItemId="ti_arroz"
        productName="Arroz Costeño 5kg"
        currentMinCents={2000}
        min30dCents={2000}
        availableRetailers={["plazavea", "metro"]}
      />,
    );
    expect(screen.queryByRole("button", { name: /Mínimo 30d/i })).not.toBeInTheDocument();

    rerender(
      <PriceAlertModal
        open={true}
        onOpenChange={onOpenChange}
        tradeItemId="ti_arroz"
        productName="Arroz Costeño 5kg"
        currentMinCents={2000}
        min30dCents={null}
        availableRetailers={["plazavea", "metro"]}
      />,
    );
    expect(screen.queryByRole("button", { name: /Mínimo 30d/i })).not.toBeInTheDocument();
  });

  it("validates target price (<= 0 and >= currentMinCents) and invalid email", async () => {
    render(
      <PriceAlertModal
        open={true}
        onOpenChange={vi.fn()}
        tradeItemId="ti_arroz"
        productName="Arroz Costeño 5kg"
        currentMinCents={2000}
        availableRetailers={["plazavea", "metro"]}
      />,
    );

    const priceInput = screen.getByLabelText(/Avísame cuando baje de/i);
    const emailInput = screen.getByLabelText(/Correo electrónico/i);
    const submitBtn = screen.getByRole("button", { name: /Guardar alerta/i });

    await userEvent.clear(priceInput);
    await userEvent.type(priceInput, "0");
    await userEvent.type(emailInput, "valido@example.com");
    await userEvent.click(submitBtn);
    expect(screen.getByRole("alert")).toHaveTextContent(/mayor a S\/ 0\.00/i);

    await userEvent.clear(priceInput);
    await userEvent.type(priceInput, "20.00");
    await userEvent.click(submitBtn);
    expect(screen.getByRole("alert")).toHaveTextContent(/menor al mínimo actual/i);

    await userEvent.clear(priceInput);
    await userEvent.type(priceInput, "18.00");
    await userEvent.clear(emailInput);
    await userEvent.type(emailInput, "correo-invalido");
    await userEvent.click(submitBtn);
    expect(screen.getByRole("alert")).toHaveTextContent(/correo electrónico válido/i);

    expect(useAlertsStore.getState().alerts).toHaveLength(0);
  });

  it("saves alert to store, updates lastEmail, shows confirmation with Listo, and closes on Listo", async () => {
    const onOpenChange = vi.fn();
    render(
      <PriceAlertModal
        open={true}
        onOpenChange={onOpenChange}
        tradeItemId="ti_aceite"
        productName="Aceite Primor 1L"
        currentMinCents={1000}
        availableRetailers={["plazavea", "wong"]}
      />,
    );

    const priceInput = screen.getByLabelText(/Avísame cuando baje de/i);
    const retailerSelect = screen.getByLabelText(/Supermercado/i);
    const emailInput = screen.getByLabelText(/Correo electrónico/i);

    fireEvent.change(priceInput, { target: { value: "8.50" } });
    await userEvent.selectOptions(retailerSelect, "wong");
    await userEvent.type(emailInput, "alerta@example.com");
    await userEvent.click(screen.getByRole("button", { name: /Guardar alerta/i }));

    const state = useAlertsStore.getState();
    expect(state.alerts).toHaveLength(1);
    expect(state.alerts[0]).toMatchObject({
      tradeItemId: "ti_aceite",
      productName: "Aceite Primor 1L",
      targetPriceCents: 850,
      retailer: "wong",
      email: "alerta@example.com",
      status: "local_saved",
    });
    expect(state.lastEmail).toBe("alerta@example.com");

    expect(screen.getByText(/Alerta guardada/i)).toBeInTheDocument();
    expect(screen.getByText("S/ 8.50")).toBeInTheDocument();
    expect(screen.getByText("alerta@example.com")).toBeInTheDocument();
    expect(screen.getByText(/Guardada en este navegador/i)).toBeInTheDocument();
    expect(createPriceAlert).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "Listo" }));
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("displays existing alerts for the product and allows deleting them", async () => {
    useAlertsStore.getState().upsertAlert({
      tradeItemId: "ti_leche",
      productName: "Leche Gloria 400g",
      targetPriceCents: 370,
      retailer: "metro",
      email: "yo@example.com",
    });

    render(
      <PriceAlertModal
        open={true}
        onOpenChange={vi.fn()}
        tradeItemId="ti_leche"
        productName="Leche Gloria 400g"
        currentMinCents={420}
        availableRetailers={["metro", "tottus"]}
      />,
    );

    expect(screen.getByText("S/ 3.70")).toBeInTheDocument();
    expect(screen.getByText("yo@example.com")).toBeInTheDocument();

    const deleteBtn = screen.getByRole("button", {
      name: /Eliminar alerta de S\/ 3\.70 en Metro/i,
    });
    await userEvent.click(deleteBtn);

    expect(useAlertsStore.getState().alerts).toHaveLength(0);
    expect(screen.queryByText("S/ 3.70")).not.toBeInTheDocument();
    expect(deletePriceAlert).not.toHaveBeenCalled();
  });

  it("saves a new account alert only after the server confirms it and can retry a failure", async () => {
    authenticate();
    const request = deferred<typeof remoteAlert>();
    vi.mocked(createPriceAlert).mockReturnValueOnce(request.promise).mockResolvedValueOnce(remoteAlert);
    renderAccountAlert();

    expect(screen.queryByLabelText(/Correo electrónico/i)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Guardar alerta" }));

    expect(createPriceAlert).toHaveBeenCalledWith({
      trade_item_id: "ti_arroz", product_name: "Arroz Costeño 5kg",
      target_price_cents: 1800, retailer: "any", is_active: true,
    });
    expect(screen.getByRole("button", { name: /Guardando alerta/i })).toBeDisabled();
    expect(screen.queryByText("Alerta guardada")).not.toBeInTheDocument();
    expect(useAlertsStore.getState().alerts).toEqual([]);

    await act(async () => request.reject(new Error("offline")));
    expect(screen.getByRole("alert")).toHaveTextContent(/No pudimos guardar/i);
    expect(useAlertsStore.getState().alerts).toEqual([]);

    await userEvent.click(screen.getByRole("button", { name: "Guardar alerta" }));
    expect(await screen.findByText("Alerta guardada")).toBeInTheDocument();
    expect(screen.getByText(/Guardada en tu cuenta/i)).toBeInTheDocument();
    expect(useAlertsStore.getState().alerts).toEqual([expect.objectContaining({
      remoteId: "remote-1", status: "synced", targetPriceCents: 1800,
    })]);
  });

  it("updates the server target for the existing product and retailer without duplicating it", async () => {
    authenticate();
    const existing = useAlertsStore.getState().saveRemoteAlert({ ...remoteAlert, retailer: "metro", is_active: false });
    vi.mocked(updatePriceAlert).mockResolvedValue({ ...remoteAlert, retailer: "metro", is_active: false, target_price_cents: 1600 });
    renderAccountAlert();

    await userEvent.selectOptions(screen.getByLabelText("Supermercado"), "metro");
    fireEvent.change(screen.getByLabelText(/Avísame cuando baje de/i), { target: { value: "16.00" } });
    await userEvent.click(screen.getByRole("button", { name: "Guardar alerta" }));

    expect(await screen.findByText("Alerta guardada")).toBeInTheDocument();
    expect(updatePriceAlert).toHaveBeenCalledWith("remote-1", { target_price_cents: 1600 });
    expect(createPriceAlert).not.toHaveBeenCalled();
    expect(useAlertsStore.getState().alerts).toEqual([expect.objectContaining({
      id: existing.id, remoteId: "remote-1", status: "paused", targetPriceCents: 1600,
    })]);
  });

  it("keeps a synced alert until its remote deletion succeeds after a failure", async () => {
    authenticate();
    useAlertsStore.getState().saveRemoteAlert(remoteAlert);
    const request = deferred<void>();
    vi.mocked(deletePriceAlert).mockReturnValueOnce(request.promise).mockResolvedValueOnce(undefined);
    renderAccountAlert();

    const deleteButton = screen.getByRole("button", { name: /Eliminar alerta/i });
    await userEvent.click(deleteButton);
    expect(deletePriceAlert).toHaveBeenCalledWith("remote-1");
    expect(deleteButton).toBeDisabled();
    expect(useAlertsStore.getState().alerts).toHaveLength(1);

    await act(async () => request.reject(new Error("offline")));
    expect(screen.getByRole("alert")).toHaveTextContent(/No pudimos eliminar/i);
    expect(useAlertsStore.getState().alerts).toHaveLength(1);

    await userEvent.click(deleteButton);
    await waitFor(() => expect(deleteButton).not.toBeInTheDocument());
    expect(useAlertsStore.getState().alerts).toEqual([]);
  });

  it("does not persist a delayed save response after the account changes", async () => {
    authenticate();
    const request = deferred<typeof remoteAlert>();
    vi.mocked(createPriceAlert).mockReturnValue(request.promise);
    renderAccountAlert();

    await userEvent.click(screen.getByRole("button", { name: "Guardar alerta" }));
    expect(createPriceAlert).toHaveBeenCalledOnce();
    await act(async () => {
      authenticate("user-2");
      request.resolve(remoteAlert);
    });

    expect(useAlertsStore.getState().alerts).toEqual([]);
    expect(screen.queryByText("Alerta guardada")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Guardar alerta" })).toBeEnabled();
  });
});
