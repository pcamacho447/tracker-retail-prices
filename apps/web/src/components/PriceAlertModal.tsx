import { Dialog } from "@base-ui/react/dialog";
import { Bell, CheckCircle2, Trash2, X } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";

import type { Retailer } from "@/api/client";
import { Button } from "@/components/ui/button";
import { removePriceAlert, savePriceAlert } from "@/lib/alertActions";
import { formatPEN, RETAILER_META } from "@/lib/format";
import { useAlertsStore, type PriceAlert } from "@/store/alertsStore";
import { useAuthStore } from "@/store/authStore";

export type PriceAlertModalProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  tradeItemId: string;
  productName: string;
  currentMinCents: number;
  min30dCents?: number | null;
  availableRetailers: Retailer[];
  initialTargetCents?: number;
};

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function PriceAlertModal({
  open,
  onOpenChange,
  tradeItemId,
  productName,
  currentMinCents,
  min30dCents,
  availableRetailers,
  initialTargetCents,
}: PriceAlertModalProps) {
  const allAlerts = useAlertsStore((s) => s.alerts);
  const status = useAuthStore((s) => s.status);
  const account = useAuthStore((s) => s.user);
  const syncError = useAuthStore((s) => s.syncError);

  const productAlerts = useMemo(
    () => allAlerts.filter((a) => a.tradeItemId === tradeItemId),
    [allAlerts, tradeItemId],
  );

  const preset10Cents =
    currentMinCents > 1
      ? Math.min(currentMinCents - 1, Math.max(1, Math.round(currentMinCents * 0.9)))
      : 0;
  const preset15Cents =
    currentMinCents > 1
      ? Math.min(currentMinCents - 1, Math.max(1, Math.round(currentMinCents * 0.85)))
      : 0;
  const hasMin30dPreset =
    min30dCents != null && min30dCents > 0 && min30dCents < currentMinCents;
  const presetMin30dCents = hasMin30dPreset ? Math.round(min30dCents) : 0;

  const [priceInput, setPriceInput] = useState("");
  const [retailer, setRetailer] = useState<"any" | Retailer>("any");
  const [email, setEmail] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [savedAlert, setSavedAlert] = useState<PriceAlert | null>(null);
  const [pending, setPending] = useState<"save" | "delete" | null>(null);
  const disabled = pending !== null || status === "syncing";

  useEffect(() => {
    if (!open) return;

    const initialCents =
      initialTargetCents != null &&
      Number.isFinite(initialTargetCents) &&
      initialTargetCents > 0 &&
      initialTargetCents < currentMinCents
        ? Math.round(initialTargetCents)
        : preset10Cents;

    setPriceInput(initialCents > 0 ? (initialCents / 100).toFixed(2) : "");
    setRetailer("any");
    setEmail(useAlertsStore.getState().lastEmail);
    setErrorMsg(null);
    setSavedAlert(null);
  }, [open, tradeItemId, initialTargetCents, currentMinCents, preset10Cents, account, status]);

  function applyPreset(cents: number) {
    if (cents <= 0) return;
    setPriceInput((cents / 100).toFixed(2));
    setErrorMsg(null);
  }

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (disabled) return;
    setErrorMsg(null);

    const parsedPen = Number(priceInput.replace(",", "."));
    const targetCents = Math.round(parsedPen * 100);

    if (!Number.isFinite(parsedPen) || !Number.isFinite(targetCents) || targetCents <= 0) {
      setErrorMsg("Ingresa un precio objetivo mayor a S/ 0.00.");
      return;
    }

    if (targetCents >= currentMinCents) {
      setErrorMsg(
        `El precio objetivo debe ser menor al mínimo actual (${formatPEN(currentMinCents)}).`,
      );
      return;
    }

    const trimmedEmail = status === "guest" ? email.trim() : "";
    if (status === "guest" && !EMAIL_RE.test(trimmedEmail)) {
      setErrorMsg("Ingresa un correo electrónico válido.");
      return;
    }

    setPending("save");
    try {
      const saved = await savePriceAlert({
        tradeItemId,
        productName,
        targetPriceCents: targetCents,
        retailer,
        email: trimmedEmail,
      });
      if (saved) setSavedAlert(saved);
    } catch {
      setErrorMsg("No pudimos guardar la alerta. Intenta otra vez.");
    } finally {
      setPending(null);
    }
  }

  async function handleDelete(alert: PriceAlert) {
    if (disabled) return;
    setErrorMsg(null);
    setPending("delete");
    try {
      await removePriceAlert(alert);
    } catch {
      setErrorMsg("No pudimos eliminar la alerta. Intenta otra vez.");
    } finally {
      setPending(null);
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/25" />
        <Dialog.Popup className="fixed left-1/2 top-1/2 z-50 w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 max-h-[90vh] overflow-y-auto rounded-lg border border-[var(--hairline-strong)] bg-[var(--surface-elevated)] p-6 shadow-lg">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-2">
              <Bell className="h-5 w-5 text-[var(--ink)]" aria-hidden="true" />
              <Dialog.Title className="text-base font-semibold text-[var(--ink)]">
                Alerta de bajada de precio
              </Dialog.Title>
            </div>
            <Dialog.Close
              aria-label="Cerrar modal de alerta"
              className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-md text-[var(--ink-muted)] hover:bg-[var(--surface-subtle)] hover:text-[var(--ink)] cursor-pointer"
            >
              <X className="h-5 w-5" aria-hidden="true" />
            </Dialog.Close>
          </div>

          {savedAlert ? (
            <div className="mt-4 space-y-4">
              <div className="border-y border-[var(--hairline)] py-4 text-sm text-[var(--ink)]">
                <div className="flex items-center gap-2 font-semibold">
                  <CheckCircle2 className="h-5 w-5 text-[var(--good)]" aria-hidden="true" />
                  <span>Alerta guardada</span>
                </div>
                <p className="mt-2 text-[var(--ink-muted)]">
                  {savedAlert.remoteId ? "Guardada en tu cuenta." : "Guardada en este navegador."}{" "}
                  La meta para{" "}
                  <span className="font-medium text-[var(--ink)]">{savedAlert.productName}</span>{" es "}
                  <span className="price-num tabular-nums font-semibold text-[var(--ink)]">
                    {formatPEN(savedAlert.targetPriceCents)}
                  </span>
                  .
                </p>
                {!savedAlert.remoteId && savedAlert.email && (
                  <p className="mt-1 text-[var(--ink-muted)]">
                    Correo guardado <span className="font-medium text-[var(--ink)]">{savedAlert.email}</span>.
                  </p>
                )}
              </div>
              <Button
                type="button"
                className="w-full min-h-11"
                onClick={() => onOpenChange(false)}
              >
                Listo
              </Button>
            </div>
          ) : (
            <>
              <div className="mt-3 border-b border-[var(--hairline)] pb-3 text-sm">
                <p className="font-medium text-[var(--ink)]">{productName}</p>
                <p className="mt-0.5 text-xs text-[var(--ink-muted)]">
                  Mínimo actual:{" "}
                  <span className="price-num tabular-nums font-semibold text-[var(--ink)]">
                    {formatPEN(currentMinCents)}
                  </span>
                </p>
              </div>

              <form noValidate onSubmit={handleSubmit} className="mt-4 space-y-4">
                <div>
                  <span className="block text-xs font-medium text-[var(--ink-muted)]">
                    Atajos de precio objetivo
                  </span>
                  <div className="mt-1.5 flex flex-wrap gap-2">
                    {preset10Cents > 0 && (
                      <button
                        type="button"
                        disabled={disabled}
                        onClick={() => applyPreset(preset10Cents)}
                        className="price-num tabular-nums inline-flex min-h-10 items-center rounded-md border border-[var(--hairline-strong)] bg-transparent px-3 text-xs font-medium text-[var(--ink)] hover:bg-[var(--surface-subtle)] cursor-pointer"
                      >
                        -10% ({formatPEN(preset10Cents)})
                      </button>
                    )}
                    {preset15Cents > 0 && (
                      <button
                        type="button"
                        disabled={disabled}
                        onClick={() => applyPreset(preset15Cents)}
                        className="price-num tabular-nums inline-flex min-h-10 items-center rounded-md border border-[var(--hairline-strong)] bg-transparent px-3 text-xs font-medium text-[var(--ink)] hover:bg-[var(--surface-subtle)] cursor-pointer"
                      >
                        -15% ({formatPEN(preset15Cents)})
                      </button>
                    )}
                    {hasMin30dPreset && (
                      <button
                        type="button"
                        disabled={disabled}
                        onClick={() => applyPreset(presetMin30dCents)}
                        className="price-num tabular-nums inline-flex min-h-10 items-center rounded-md border border-[var(--hairline-strong)] bg-transparent px-3 text-xs font-medium text-[var(--ink)] hover:bg-[var(--surface-subtle)] cursor-pointer"
                      >
                        Mínimo 30d ({formatPEN(presetMin30dCents)})
                      </button>
                    )}
                  </div>
                </div>

                <div>
                  <label
                    htmlFor="alert-target-price"
                    className="block text-sm font-medium text-[var(--ink)]"
                  >
                    Avísame cuando baje de (S/)
                  </label>
                  <input
                    id="alert-target-price"
                    type="number"
                    step="0.01"
                    inputMode="decimal"
                    disabled={disabled}
                    value={priceInput}
                    onChange={(e) => {
                      setPriceInput(e.target.value);
                      setErrorMsg(null);
                    }}
                    className="mt-1 block w-full min-h-11 rounded-md border border-[var(--hairline-strong)] bg-transparent px-3 text-sm text-[var(--ink)] focus:border-[var(--ink)] focus:outline-none price-num tabular-nums"
                  />
                </div>

                <div>
                  <label
                    htmlFor="alert-retailer"
                    className="block text-sm font-medium text-[var(--ink)]"
                  >
                    Supermercado
                  </label>
                  <select
                    id="alert-retailer"
                    disabled={disabled}
                    value={retailer}
                    onChange={(e) => setRetailer(e.target.value as "any" | Retailer)}
                    className="mt-1 block w-full min-h-11 rounded-md border border-[var(--hairline-strong)] bg-transparent px-3 text-sm text-[var(--ink)] focus:border-[var(--ink)] focus:outline-none price-num"
                  >
                    <option value="any">Cualquier supermercado</option>
                    {availableRetailers.map((r) => (
                      <option key={r} value={r}>
                        {RETAILER_META[r].label}
                      </option>
                    ))}
                  </select>
                </div>

                {status === "guest" && (
                  <div>
                    <label
                      htmlFor="alert-email"
                      className="block text-sm font-medium text-[var(--ink)]"
                    >
                      Correo electrónico
                    </label>
                    <input
                      id="alert-email"
                      type="email"
                      disabled={disabled}
                      value={email}
                      onChange={(e) => {
                        setEmail(e.target.value);
                        setErrorMsg(null);
                      }}
                      placeholder="tu@correo.com"
                      className="mt-1 block w-full min-h-11 rounded-md border border-[var(--hairline-strong)] bg-transparent px-3 text-sm text-[var(--ink)] placeholder:text-[var(--ink-faint)] focus:border-[var(--ink)] focus:outline-none price-num"
                    />
                  </div>
                )}

                {errorMsg && (
                  <p role="alert" className="text-xs font-medium text-[var(--bad)]">
                    {errorMsg}
                  </p>
                )}

                {status === "syncing" ? (
                  <p role="status" className="text-xs text-[var(--ink-muted)]">
                    {syncError ? "Abre Cuenta para reintentar la sincronización." : "Sincronizando tu cuenta…"}
                  </p>
                ) : (
                  <p className="text-xs text-[var(--ink-muted)]">
                    {status === "guest" ? "Guardaremos tu alerta en este navegador." : "Guardaremos tu alerta en tu cuenta."}{" "}
                    El envío de notificaciones por correo está pendiente de activación.
                  </p>
                )}
                {pending === "delete" && <p role="status" className="text-xs text-[var(--ink-muted)]">Eliminando alerta…</p>}

                <Button type="submit" disabled={disabled} className="w-full min-h-11">
                  {pending === "save" ? "Guardando alerta…" : "Guardar alerta"}
                </Button>
              </form>

              {productAlerts.length > 0 && (
                <div className="mt-5 border-t border-[var(--hairline)] pt-4">
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-[var(--ink-muted)]">
                    Alertas guardadas para este producto
                  </h3>
                  <ul className="mt-2 divide-y divide-[var(--hairline)]">
                    {productAlerts.map((alert) => {
                      const retailerLabel =
                        alert.retailer === "any"
                          ? "Cualquier supermercado"
                          : RETAILER_META[alert.retailer].label;
                      const formattedPrice = formatPEN(alert.targetPriceCents);

                      return (
                        <li
                          key={alert.id}
                          className="flex items-center justify-between gap-2 py-2.5 text-xs"
                        >
                          <div className="min-w-0">
                            <p className="font-medium text-[var(--ink)]">
                              <span className="price-num tabular-nums">{formattedPrice}</span> · {retailerLabel}
                            </p>
                            {!alert.remoteId && alert.email && (
                              <p className="truncate text-[var(--ink-muted)]">{alert.email}</p>
                            )}
                          </div>
                          <button
                            type="button"
                            disabled={disabled}
                            onClick={() => void handleDelete(alert)}
                            aria-label={`Eliminar alerta de ${formattedPrice} en ${retailerLabel}`}
                            className="inline-flex min-h-10 min-w-10 shrink-0 items-center justify-center rounded-md text-[var(--ink-muted)] hover:bg-[var(--surface-subtle)] hover:text-[var(--bad)] cursor-pointer"
                          >
                            <Trash2 className="h-4 w-4" aria-hidden="true" />
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              )}
            </>
          )}
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
