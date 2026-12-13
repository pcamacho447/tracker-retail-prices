import { Dialog } from "@base-ui/react/dialog";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { Minus, Plus, X } from "lucide-react";

import { fetchSearch, MAX_BASKET_ITEMS, postOptimizeBasket, type BasketOptimizeRequest, type TradeItemSummary } from "@/api/client";
import { Button } from "@/components/ui/button";
import { formatDropPct, formatPEN, RETAILER_META } from "@/lib/format";
import { buildWhatsAppSharePayload, serializeBasketToQuery } from "@/lib/whatsappShare";
import { useAuthStore } from "@/store/authStore";
import { cardsToApiList, useBasketStore } from "@/store/basketStore";

const DELIVERY_GOAL_CENTS = 990;

type BasketDrawerProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onRequestAccount?: () => void;
};

export function BasketDrawer({ open, onOpenChange, onRequestAccount }: BasketDrawerProps) {
  const items = useBasketStore((state) => state.items);
  const cards = useBasketStore((state) => state.cards);
  const maxStores = useBasketStore((state) => state.maxStores);
  const includeListedUnknown = useBasketStore((state) => state.includeListedUnknown);
  const addItem = useBasketStore((state) => state.addItem);
  const setQty = useBasketStore((state) => state.setQty);
  const clearBasket = useBasketStore((state) => state.clearBasket);
  const accountStatus = useAuthStore((state) => state.status);
  const syncError = useAuthStore((state) => state.syncError);

  let accountLabel = "Guardada en este navegador";
  if (accountStatus === "authenticated") accountLabel = "Cuenta conectada";
  if (accountStatus === "syncing") accountLabel = syncError ? "Sincronización pendiente" : "Sincronizando la cuenta…";
  const accountAction = accountStatus === "syncing"
    ? (syncError ? "Abrir cuenta" : undefined)
    : accountStatus === "guest" ? "Guardar en cuenta" : "Guardar como lista";

  const entries = Object.entries(items);
  const itemCount = entries.reduce((total, [, item]) => total + item.qty, 0);
  const exceedsLimit = entries.length > MAX_BASKET_ITEMS;
  const request: BasketOptimizeRequest = {
    items: entries.map(([trade_item_id, item]) => ({ trade_item_id, qty: item.qty })),
    cards_held: cardsToApiList(cards),
    include_listed_unknown: includeListedUnknown,
    max_stores: maxStores,
    suggest_substitutes: true,
  };
  const optimizeQuery = useQuery({
    queryKey: ["basket-optimize", request],
    queryFn: () => postOptimizeBasket(request),
    enabled: open && itemCount > 0 && !exceedsLimit,
  });
  const dropsQuery = useQuery({
    queryKey: ["basket-drawer-catalog-drops"],
    queryFn: () => fetchSearch({ has_real_drop: true, sort: "drop_desc", page_size: 20 }),
    enabled: open && itemCount > 0 && entries.length < MAX_BASKET_ITEMS,
    staleTime: 60_000,
  });

  const result = optimizeQuery.data;
  const savingsCents = Math.max(0, result?.savings_vs_best_single_cents ?? 0);
  const coveragePct = Math.round(Math.min(savingsCents / DELIVERY_GOAL_CENTS, 1) * 100);
  const lines = new Map(result?.per_item_breakdown.map((line) => [line.trade_item_id, line]));
  const tiers = (result?.per_item_breakdown ?? []).flatMap((line) => {
    const hint = line.next_tier_hint;
    const item = items[line.trade_item_id];
    return hint?.kind === "promo_tier" && hint.add_qty > 0 && hint.potential_savings_cents > 0 &&
      item && hint.target_qty === item.qty + hint.add_qty && hint.target_qty <= 99
      ? [{ line, hint }]
      : [];
  });
  const tier = tiers.sort((a, b) => b.hint.potential_savings_cents - a.hint.potential_savings_cents)[0];

  const upsells = new Map<string, TradeItemSummary>();
  for (const item of dropsQuery.data?.items ?? []) {
    if (entries.length < MAX_BASKET_ITEMS && item.has_real_drop && item.min_selling_cents > 0 && !items[item.trade_item_id]) {
      upsells.set(item.trade_item_id, item);
      if (upsells.size === 2) break;
    }
  }

  let coverageHeadline = `Meta de ahorro para delivery ${formatPEN(DELIVERY_GOAL_CENTS)}`;
  if (result) {
    coverageHeadline = savingsCents >= DELIVERY_GOAL_CENTS
      ? `Meta de ahorro para delivery alcanzada · ${formatPEN(savingsCents)}`
      : `Faltan ${formatPEN(DELIVERY_GOAL_CENTS - savingsCents)} de ahorro para cubrir tu delivery`;
  } else if (optimizeQuery.isFetching) {
    coverageHeadline = "Calculando el ahorro de tu lista…";
  }

  let whatsAppUrl: string | undefined;
  if (open && itemCount > 0) {
    const origin = window.location.origin;
    if (result && lines.size > 0 && result.missing_items.length === 0) {
      whatsAppUrl = buildWhatsAppSharePayload(result, origin, cards).whatsappUrl;
    } else {
      const query = new URLSearchParams(serializeBasketToQuery(items, cards));
      const products = entries.map(([id, item]) => `• ${item.qty} x ${item.name ?? id}`);
      const message = ["Mi lista (CanastaPE)", ...products, `${origin}/lista?${query}`].join("\n");
      whatsAppUrl = `https://wa.me/?text=${encodeURIComponent(message)}`;
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/40 transition-opacity duration-200 data-starting-style:opacity-0 data-ending-style:opacity-0" />
        <Dialog.Popup className="fixed inset-y-0 right-0 z-50 flex w-full max-w-md flex-col border-l border-hairline bg-canvas text-ink transition-transform duration-200 data-starting-style:translate-x-full data-ending-style:translate-x-full">
          <header className="flex h-16 shrink-0 items-center justify-between gap-2 border-b border-hairline px-5">
            <div className="flex items-center gap-2.5">
              <Dialog.Title className="font-display text-lg font-bold">Mi Lista</Dialog.Title>
              <span className="rounded-sm bg-accent px-2 py-0.5 text-xs font-bold tabular-nums text-accent-ink">
                {itemCount} {itemCount === 1 ? "ítem" : "ítems"}
              </span>
            </div>
            <Dialog.Close aria-label="Cerrar lista" className="grid size-11 cursor-pointer place-items-center text-muted hover:text-ink">
              <X className="size-5" aria-hidden="true" />
            </Dialog.Close>
          </header>

          <div className="shrink-0 space-y-2 bg-ink px-5 py-3.5 text-canvas">
            <div className="flex items-center justify-between gap-3 text-xs tabular-nums">
              <p role="status">{coverageHeadline}</p>
              <span className="font-bold text-accent" aria-hidden="true">{coveragePct}%</span>
            </div>
            <div
              role="progressbar"
              aria-label="Meta de ahorro para delivery"
              aria-valuenow={coveragePct}
              className="h-1.5 overflow-hidden bg-white/20"
            >
              <div className="h-full bg-accent transition-[width] duration-300" style={{ width: `${coveragePct}%` }} />
            </div>
          </div>

          <div className="min-h-0 flex-1 space-y-4 overflow-y-auto overscroll-contain px-5 py-4">
            {itemCount === 0 && <p className="py-9 text-center text-sm text-muted">Tu lista está vacía.</p>}
            {exceedsLimit && <p role="status" className="text-sm text-ink">Quita productos hasta tener {MAX_BASKET_ITEMS} distintos para calcular el ahorro.</p>}

            {optimizeQuery.isError && !result && (
              <p role="status" className="text-sm text-bad">No pudimos calcular el ahorro de tu lista.</p>
            )}

            {result && result.single_store_ranking.length > 0 && (
              <section>
                <h3 className="text-xs font-medium uppercase tracking-wide text-muted">Total por supermercado</h3>
                <ul className="mt-2 divide-y divide-hairline border-y border-hairline">
                  {result.single_store_ranking.map((store, index) => (
                    <li key={store.retailer} className="flex items-baseline justify-between gap-2 py-2.5 text-sm">
                      <div className="flex items-center gap-2">
                        <span className={`size-2 shrink-0 rounded-full ${RETAILER_META[store.retailer].dotClass}`} aria-hidden="true" />
                        <span className="font-medium">{RETAILER_META[store.retailer].label}</span>
                        {index === 0 && store.complete && result.single_store_ranking[1]?.complete && (
                          <span className="rounded-sm bg-accent px-1.5 py-0.5 text-xs font-semibold text-accent-ink">Más barata</span>
                        )}
                      </div>
                      <span className="text-right">
                        <strong className="price-pen">{formatPEN(store.total_cents)}</strong>
                        {!store.complete && <span className="ml-2 text-xs text-muted">{store.missing_items_count} sin precio</span>}
                      </span>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {itemCount > 0 && (
              <section>
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-xs font-medium uppercase tracking-wide text-muted">Productos en tu lista</h3>
                  <button type="button" onClick={clearBasket} className="min-h-10 cursor-pointer text-xs text-muted underline hover:text-bad">Vaciar lista</button>
                </div>
                <ul className="divide-y divide-hairline border-y border-hairline">
                  {entries.map(([id, item]) => {
                    const line = lines.get(id);
                    const name = line?.canonical_name ?? item.name ?? id;
                    return (
                      <li key={id} className="flex items-center justify-between gap-2 py-2">
                        <div className="min-w-0">
                          <Link to="/producto/$tradeItemId" params={{ tradeItemId: id }} onClick={() => onOpenChange(false)} className="block break-words text-sm font-semibold hover:underline">
                            {name}
                          </Link>
                          {line && (
                            <p className="mt-0.5 text-xs text-muted">
                              <span className="price-num">{formatPEN(line.unit_effective_cents)}</span> por unidad · {RETAILER_META[line.retailer].label}
                            </p>
                          )}
                          {result && !line && <p className="mt-0.5 text-xs text-muted">Sin precio disponible</p>}
                        </div>
                        <div className="flex shrink-0 items-center gap-1">
                          <Button size="icon" variant="ghost" aria-label={`Quitar una unidad de ${name}`} onClick={() => setQty(id, item.qty - 1)}>
                            <Minus className="size-4" aria-hidden="true" />
                          </Button>
                          <span className="min-w-5 text-center text-sm font-semibold tabular-nums">{item.qty}</span>
                          <Button size="icon" variant="ghost" aria-label={`Agregar una unidad de ${name}`} disabled={item.qty >= 99} onClick={() => addItem(id)}>
                            <Plus className="size-4" aria-hidden="true" />
                          </Button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </section>
            )}

            {tier && (
              <section className="space-y-2 border-y border-hairline bg-surface px-3 py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="rounded-sm bg-accent px-1.5 py-0.5 text-xs font-bold text-accent-ink">PROMO TIER</h3>
                  <span className="price-num text-xs font-semibold text-good">Ahorro de {formatPEN(tier.hint.potential_savings_cents)}</span>
                </div>
                <p className="text-sm">
                  {tier.hint.promo_type && `${tier.hint.promo_type} · `}{tier.hint.target_qty} de {tier.line.canonical_name} por {formatPEN(tier.hint.next_total_cents)} en {RETAILER_META[tier.line.retailer].label}.
                </p>
                <Button className="w-full" onClick={() => addItem(tier.line.trade_item_id, tier.hint.add_qty, tier.line.canonical_name)}>
                  +{tier.hint.add_qty} {tier.hint.add_qty === 1 ? "unidad" : "unidades"}
                </Button>
              </section>
            )}

            {upsells.size > 0 && (
              <section>
                <h3 className="text-xs font-medium uppercase tracking-wide text-muted">Bajadas reales para tu lista</h3>
                <ul className="mt-2 divide-y divide-hairline border-y border-hairline">
                  {Array.from(upsells.values(), (item) => (
                    <li key={item.trade_item_id} className="flex items-center justify-between gap-3 py-2.5">
                      <div className="min-w-0">
                        <p className="break-words text-sm font-semibold">{item.canonical_name}</p>
                        <p className="price-num mt-0.5 text-xs text-muted">
                          {formatPEN(item.min_selling_cents)}
                          {item.best_drop_pct != null && <strong className="ml-2 text-good">{formatDropPct(item.best_drop_pct)}</strong>}
                        </p>
                      </div>
                      <Button
                        size="sm"
                        variant="secondary"
                        className="min-h-10 shrink-0"
                        aria-label={`Sumar ${item.canonical_name}`}
                        onClick={() => addItem(item.trade_item_id, 1, item.canonical_name)}
                      >
                        + Sumar
                      </Button>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </div>

          <footer className="shrink-0 space-y-2.5 border-t border-hairline bg-surface px-5 pt-4 pb-[max(1rem,env(safe-area-inset-bottom))]">
            {itemCount > 0 && (
              <div className="flex items-center justify-between gap-3 text-xs text-muted">
                <span>{accountLabel}</span>
                {onRequestAccount && accountAction && (
                  <button
                    type="button"
                    className="min-h-9 cursor-pointer font-semibold text-ink underline"
                    onClick={() => {
                      onOpenChange(false);
                      onRequestAccount();
                    }}
                  >
                    {accountAction}
                  </button>
                )}
              </div>
            )}
            {result && lines.size > 0 && (
              <p className="flex items-baseline justify-between gap-3 text-xs text-muted">
                {result.missing_items.length > 0 ? "Total de productos encontrados" : "Canasta óptima"}
                <strong className="price-pen text-xl text-ink">{formatPEN(result.best_split.total_cents)}</strong>
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <Link
                to="/lista"
                onClick={() => onOpenChange(false)}
                className="inline-flex min-h-11 flex-1 items-center justify-center rounded-sm border border-ink px-3 text-center text-xs font-semibold hover:bg-surface-subtle"
              >
                Optimizador y Duelo
              </Link>
              {whatsAppUrl && (
                <a
                  href={whatsAppUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex min-h-11 flex-1 items-center justify-center rounded-sm border border-accent-border bg-accent px-3 text-center text-xs font-semibold text-accent-ink hover:bg-accent-surface"
                >
                  Compartir por WhatsApp
                </a>
              )}
              {itemCount === 0 && (
                <Link
                  to="/lista"
                  search={{ preset: "canasta-basica" }}
                  onClick={() => onOpenChange(false)}
                  className="inline-flex min-h-11 flex-1 items-center justify-center rounded-sm border border-accent-border bg-accent px-3 text-center text-xs font-semibold text-accent-ink hover:bg-accent-surface"
                >
                  Cargar Canasta Básica INEI
                </Link>
              )}
            </div>
          </footer>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
