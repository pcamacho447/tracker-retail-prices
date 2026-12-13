import { Dialog } from "@base-ui/react/dialog";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { Bell, X } from "lucide-react";
import { useEffect, useId, useState } from "react";

import { fetchSearch, type TradeItemSummary } from "@/api/client";
import { Button } from "@/components/ui/button";
import { removePriceAlert, savePriceAlert } from "@/lib/alertActions";
import { formatPEN, RETAILER_META } from "@/lib/format";
import { useAlertsStore, type PriceAlert, type UpsertPriceAlertInput } from "@/store/alertsStore";
import { useAuthStore } from "@/store/authStore";
import { useBasketStore } from "@/store/basketStore";

type AlertsDrawerProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onRequestAccount?: () => void;
};

const STATUS_LABELS: Record<PriceAlert["status"], string> = {
  local_saved: "Guardada aquí",
  synced: "Activa",
  triggered: "Meta alcanzada",
  paused: "Pausada",
};

type AlertTargetFormProps = {
  initialCents: number;
  submitLabel: string;
  disabled: boolean;
  onCancel: () => void;
  onSave: (targetPriceCents: number) => void;
};

function AlertTargetForm({ initialCents, submitLabel, disabled, onCancel, onSave }: AlertTargetFormProps) {
  const id = useId();
  const [target, setTarget] = useState(initialCents > 0 ? (initialCents / 100).toFixed(2) : "");
  const [invalid, setInvalid] = useState(false);

  return (
    <form noValidate onSubmit={(event) => {
      event.preventDefault();
      const input = target.trim();
      const cents = Math.round(Number(input.replace(",", ".")) * 100);
      if (!/^(?:\d+(?:[.,]\d{0,2})?|[.,]\d{1,2})$/.test(input) || !Number.isSafeInteger(cents) || cents <= 0) {
        setInvalid(true);
        return;
      }
      onSave(cents);
    }}>
      <fieldset disabled={disabled} className="space-y-2">
        <label htmlFor={id} className="block text-xs font-medium">Precio objetivo (S/)</label>
        <input
          id={id}
          autoFocus
          inputMode="decimal"
          value={target}
          aria-invalid={invalid || undefined}
          aria-describedby={invalid ? `${id}-error` : undefined}
          className="price-num min-h-11 w-full rounded-sm border border-border bg-canvas px-3 text-sm"
          onChange={(event) => {
            setTarget(event.target.value);
            setInvalid(false);
          }}
        />
        {invalid && <p id={`${id}-error`} role="alert" className="text-xs text-bad">Ingresa un precio mayor a S/ 0.00 con hasta dos decimales.</p>}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" size="sm" className="min-h-10">{submitLabel}</Button>
          <Button variant="ghost" size="sm" className="min-h-10" onClick={onCancel}>Cancelar</Button>
        </div>
      </fieldset>
    </form>
  );
}

export function AlertsDrawer({ open, onOpenChange, onRequestAccount }: AlertsDrawerProps) {
  const alerts = useAlertsStore((state) => state.alerts);
  const addItem = useBasketStore((state) => state.addItem);
  const status = useAuthStore((state) => state.status);
  const syncError = useAuthStore((state) => state.syncError);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [product, setProduct] = useState<TradeItemSummary | null>(null);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");

  useEffect(() => {
    const timeout = window.setTimeout(() => setDebouncedSearch(search.trim()), 200);
    return () => window.clearTimeout(timeout);
  }, [search]);

  const searching = open && !product && debouncedSearch.length >= 2 && debouncedSearch === search.trim();
  const catalogQuery = useQuery({
    queryKey: ["alerts-drawer-catalog", debouncedSearch],
    queryFn: () => fetchSearch({ q: debouncedSearch, page_size: 5 }),
    enabled: searching,
    staleTime: 30_000,
  });

  const triggeredCount = alerts.filter((alert) => alert.status === "triggered").length;
  const disabled = pending || status === "syncing";
  let syncLabel = "Guardadas en este navegador";
  if (status === "syncing") syncLabel = syncError ? "Sincronización pendiente" : "Sincronización de la cuenta en curso";
  if (status === "authenticated") {
    syncLabel = alerts.some((alert) => !alert.remoteId)
      ? "Cuenta conectada · hay alertas locales"
      : "Sincronizadas con tu cuenta";
  }

  function changeOpen(nextOpen: boolean) {
    if (!nextOpen) {
      setEditingId(null);
      setError("");
      setProduct(null);
      setSearch("");
      setFeedback("");
    }
    onOpenChange(nextOpen);
  }

  async function mutateAlert(action: () => void | Promise<void>, failure: string) {
    if (disabled) return;
    setPending(true);
    setError("");
    setFeedback("");
    try {
      await action();
    } catch {
      setError(failure);
    } finally {
      setPending(false);
    }
  }

  function save(input: UpsertPriceAlertInput, existing?: PriceAlert) {
    void mutateAlert(async () => {
      if (!await savePriceAlert(input)) return;

      setEditingId(null);
      setProduct(null);
      setSearch("");
      setFeedback(existing ? "Alerta actualizada" : "Alerta guardada");
    }, "No pudimos guardar los cambios de la alerta. Intenta otra vez.");
  }

  function deleteAlert(alert: PriceAlert) {
    void mutateAlert(async () => {
      if (await removePriceAlert(alert)) setFeedback("Alerta eliminada");
    }, "No pudimos eliminar la alerta. Intenta otra vez.");
  }

  return (
    <Dialog.Root open={open} onOpenChange={changeOpen}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/40 transition-opacity duration-200 data-starting-style:opacity-0 data-ending-style:opacity-0" />
        <Dialog.Popup className="fixed inset-y-0 right-0 z-50 flex w-full max-w-md flex-col border-l border-hairline bg-canvas text-ink transition-transform duration-200 data-starting-style:translate-x-full data-ending-style:translate-x-full">
          <header className="flex h-16 shrink-0 items-center justify-between gap-2 border-b border-hairline px-5">
            <div className="flex items-center gap-2.5">
              <Bell className="size-4" aria-hidden="true" />
              <Dialog.Title className="font-display text-lg font-bold">Alertas de precio</Dialog.Title>
              <span className="rounded-sm bg-accent px-2 py-0.5 text-xs font-bold tabular-nums text-accent-ink">
                {alerts.length}<span className="sr-only"> {alerts.length === 1 ? "alerta" : "alertas"}</span>
              </span>
            </div>
            <Dialog.Close aria-label="Cerrar alertas" className="grid size-11 cursor-pointer place-items-center text-muted hover:text-ink">
              <X className="size-5" aria-hidden="true" />
            </Dialog.Close>
          </header>

          <div className="flex min-h-11 shrink-0 items-center justify-between gap-3 bg-ink px-5 py-2 text-xs text-canvas">
            <p role="status">{syncLabel}</p>
            {(status === "guest" || (status === "syncing" && syncError)) && onRequestAccount && (
              <button type="button" className="min-h-8 cursor-pointer text-accent underline focus-visible:outline-accent" onClick={() => {
                changeOpen(false);
                onRequestAccount();
              }}>
                {status === "guest" ? "Crear cuenta" : "Abrir cuenta"}
              </button>
            )}
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain pb-[env(safe-area-inset-bottom)]">
            <div className="space-y-2 border-b border-hairline bg-surface px-5 py-4">
              <h3 className="text-xs font-medium uppercase tracking-wide text-muted">Crear una alerta</h3>
              {product ? (
                <div className="space-y-2">
                  <p className="break-words text-sm font-semibold">{product.canonical_name}</p>
                  <AlertTargetForm
                    key={product.trade_item_id}
                    initialCents={Math.round(product.min_selling_cents * 0.9)}
                    submitLabel="Guardar alerta"
                    disabled={disabled}
                    onCancel={() => {
                      setProduct(null);
                      setError("");
                    }}
                    onSave={(targetPriceCents) => save({
                      tradeItemId: product.trade_item_id,
                      productName: product.canonical_name,
                      targetPriceCents,
                      retailer: "any",
                      email: "",
                    })}
                  />
                </div>
              ) : (
                <>
                  <label htmlFor="alerts-drawer-search" className="sr-only">Buscar producto</label>
                  <input
                    id="alerts-drawer-search"
                    type="search"
                    value={search}
                    disabled={disabled}
                    placeholder="Buscar producto"
                    className="min-h-11 w-full rounded-sm border border-border bg-canvas px-3 text-sm placeholder:text-muted"
                    onChange={(event) => setSearch(event.target.value)}
                  />
                  {searching && catalogQuery.isFetching && <p role="status" className="text-xs text-muted">Buscando productos…</p>}
                  {searching && catalogQuery.isError && <p role="status" className="text-xs text-bad">No pudimos buscar productos.</p>}
                  {searching && catalogQuery.data && (
                    catalogQuery.data.items.length > 0 ? (
                      <ul className="divide-y divide-hairline">
                        {catalogQuery.data.items.map((item) => (
                          <li key={item.trade_item_id}>
                            <button type="button" disabled={disabled} className="flex min-h-11 w-full cursor-pointer items-center justify-between gap-2 px-2 text-left text-sm hover:bg-surface-subtle" onClick={() => {
                              const existing = alerts.find((alert) => alert.tradeItemId === item.trade_item_id && alert.retailer === "any");
                              setError("");
                              if (existing) {
                                setEditingId(existing.id);
                                setSearch("");
                              } else {
                                setEditingId(null);
                                setProduct(item);
                              }
                            }}>
                              <span className="min-w-0 break-words">{item.canonical_name}</span>
                              {item.min_selling_cents > 0 && <span className="price-num shrink-0 text-xs text-muted">{formatPEN(item.min_selling_cents)}</span>}
                            </button>
                          </li>
                        ))}
                      </ul>
                    ) : <p role="status" className="text-xs text-muted">No encontramos productos.</p>
                  )}
                </>
              )}
            </div>

            <div className="px-5 py-3">
              <p role="status" className="sr-only">{feedback}</p>
              {error && <p role="alert" className="py-2 text-sm text-bad">{error}</p>}
              {triggeredCount > 0 && <p className="py-2 text-xs font-medium text-muted">{triggeredCount} {triggeredCount === 1 ? "alerta con meta alcanzada" : "alertas con meta alcanzada"}</p>}
              {alerts.length === 0 ? (
                <p className="py-8 text-center text-sm text-muted">Aún no tienes alertas de precio.</p>
              ) : (
                <ul className="divide-y divide-hairline">
                  {alerts.map((alert) => (
                    <li key={alert.id} className="space-y-2.5 py-3">
                      <div className="space-y-1.5">
                        <span className={`inline-flex rounded-sm px-1.5 py-0.5 text-xs font-semibold ${alert.status === "triggered" ? "bg-accent text-accent-ink" : "bg-surface-subtle text-muted"}`}>
                          {STATUS_LABELS[alert.status]}
                        </span>
                        <Link to="/producto/$tradeItemId" params={{ tradeItemId: alert.tradeItemId }} onClick={() => changeOpen(false)} className="block break-words text-sm font-semibold hover:underline">
                          {alert.productName}
                        </Link>
                        <p className="text-xs text-muted">
                          Meta <strong className="price-num text-ink">{formatPEN(alert.targetPriceCents)}</strong> · {alert.retailer === "any" ? "Cualquier supermercado" : RETAILER_META[alert.retailer].label}
                        </p>
                      </div>
                      {editingId === alert.id ? (
                        <AlertTargetForm
                          initialCents={alert.targetPriceCents}
                          submitLabel="Guardar cambios"
                          disabled={disabled}
                          onCancel={() => {
                            setEditingId(null);
                            setError("");
                          }}
                          onSave={(targetPriceCents) => save({ ...alert, targetPriceCents }, alert)}
                        />
                      ) : (
                        <div className="flex flex-wrap items-center gap-2">
                          <Button size="sm" className="min-h-10" aria-label={`Agregar ${alert.productName} a mi lista`} onClick={() => {
                            addItem(alert.tradeItemId, 1, alert.productName);
                            setFeedback(`${alert.productName} en tu lista · ${useBasketStore.getState().items[alert.tradeItemId].qty}`);
                          }}>
                            + Mi Lista
                          </Button>
                          <Button size="sm" variant="secondary" className="min-h-10" disabled={disabled} aria-label={`Editar alerta de ${alert.productName}`} onClick={() => {
                            setEditingId(alert.id);
                            setProduct(null);
                            setError("");
                          }}>
                            Editar
                          </Button>
                          <Button size="sm" variant="ghost" className="min-h-10 hover:text-bad" disabled={disabled} aria-label={`Eliminar alerta de ${alert.productName}`} onClick={() => deleteAlert(alert)}>
                            Eliminar
                          </Button>
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
