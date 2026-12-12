import { DEFAULT_HOME_SEARCH } from "@/router";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import {
  AlertTriangle,
  Check,
  Copy,
  Loader2,
  Minus,
  Plus,
  Share2,
  Trash2,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  MAX_BASKET_ITEMS,
  postOptimizeBasket,
  type BasketOptimizeRequest,
  type BasketOptimizeResponse,
  type LineBreakdown,
  type Retailer,
} from "@/api/client";
import { AdSlot } from "@/components/AdSlot";
import { OptimizerCardWallet, OptimizerDuelNav } from "@/components/OptimizerDuelNav";
import { PromoTierBanner } from "@/components/PromoTierBanner";
import { QuickAddSearch } from "@/components/QuickAddSearch";
import { SupermarketModeChecklist } from "@/components/SupermarketModeChecklist";
import { RetailerBadge } from "@/components/RetailerBadge";
import { Button } from "@/components/ui/button";
import { InfoPopover } from "@/components/ui/info-popover";
import { ToggleSwitch } from "@/components/ui/switch";
import { formatPEN, RETAILER_META } from "@/lib/format";
import {
  isPresetBasketId,
  PRESET_BASKETS,
  resolvePresetBasket,
  type PresetBasketId,
} from "@/lib/presetBaskets";
import { useDocumentMeta } from "@/lib/seo";
import { buildWhatsAppSharePayload, parseBasketFromQuery } from "@/lib/whatsappShare";
import { useAuthStore } from "@/store/authStore";
import {
  cardsToApiList,
  useBasketStore,
} from "@/store/basketStore";

const DELIVERY_OPTIONS = [0, 690, 990, 1490] as const;
type DeliveryFee = typeof DELIVERY_OPTIONS[number];

function useDebouncedBasketItems(items: BasketOptimizeRequest["items"]) {
  const [debounced, setDebounced] = useState(items);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(items), 300);
    return () => window.clearTimeout(timer);
  }, [items]);

  return debounced;
}

export function BasketPage() {
  const search = useSearch({ from: "/lista" });
  const navigate = useNavigate({ from: "/lista" });

  const items = useBasketStore((s) => s.items);
  const cards = useBasketStore((s) => s.cards);
  const includeListedUnknown = useBasketStore((s) => s.includeListedUnknown);
  const maxStores = useBasketStore((s) => s.maxStores);

  const removeItem = useBasketStore((s) => s.removeItem);
  const replaceItem = useBasketStore((s) => s.replaceItem);
  const loadItems = useBasketStore((s) => s.loadItems);
  const setCard = useBasketStore((s) => s.setCard);
  const setIncludeListedUnknown = useBasketStore((s) => s.setIncludeListedUnknown);
  const setMaxStores = useBasketStore((s) => s.setMaxStores);

  const [loadingPresetId, setLoadingPresetId] = useState<PresetBasketId | null>(null);
  const [presetError, setPresetError] = useState<string | null>(null);
  const [copiedLink, setCopiedLink] = useState(false);
  const [deliveryFee, setDeliveryFee] = useState<DeliveryFee>(0);

  const hydratedUrlKeyRef = useRef<string | null>(null);
  const copyTimerRef = useRef<number | null>(null);
  const presetRequestRef = useRef(0);

  useEffect(() => {
    return () => {
      presetRequestRef.current += 1;
      hydratedUrlKeyRef.current = null;
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  const handleSelectPreset = useCallback(
    async (presetId: PresetBasketId) => {
      const requestId = ++presetRequestRef.current;
      const { status, user } = useAuthStore.getState();
      const isCurrent = () => {
        const session = useAuthStore.getState();
        return presetRequestRef.current === requestId && session.status === status && session.user === user;
      };
      setLoadingPresetId(presetId);
      setPresetError(null);
      try {
        const resolved = await resolvePresetBasket(presetId);
        if (!isCurrent()) return;
        if (resolved.length === 0) {
          setPresetError(
            "No pudimos encontrar productos disponibles para esa canasta en este momento.",
          );
          return;
        }
        loadItems(resolved, "replace");
      } catch {
        if (!isCurrent()) return;
        setPresetError(
          "Ocurrió un error al cargar la canasta prearmada. Intenta nuevamente.",
        );
      } finally {
        if (presetRequestRef.current === requestId) setLoadingPresetId(null);
      }
    },
    [loadItems],
  );

  useEffect(() => {
    const urlKey = search.items
      ? `items:${search.items}|${search.cards ?? ""}`
      : search.preset
        ? `preset:${search.preset}`
        : null;

    if (!urlKey || hydratedUrlKeyRef.current === urlKey) return;
    hydratedUrlKeyRef.current = urlKey;

    if (search.items) {
      const parsed = parseBasketFromQuery(search.items, search.cards);
      if (parsed.entries.length > 0) {
        loadItems(parsed.entries, "replace");
      }
      if (parsed.hasCardsParam) {
        setCard("oh", parsed.cards.oh);
        setCard("cmr", parsed.cards.cmr);
        setCard("cencosud", parsed.cards.cencosud);
      }
      void navigate({ search: {}, replace: true });
      return;
    }

    if (search.preset) {
      const presetParam = search.preset;
      void navigate({ search: {}, replace: true });
      if (isPresetBasketId(presetParam)) {
        void handleSelectPreset(presetParam);
      } else {
        setPresetError("La canasta prearmada solicitada no existe.");
      }
    }
  }, [
    search.items,
    search.cards,
    search.preset,
    loadItems,
    setCard,
    navigate,
    handleSelectPreset,
  ]);

  const requestItems = useMemo(
    () => Object.entries(items).map(([trade_item_id, meta]) => ({ trade_item_id, qty: meta.qty })),
    [items],
  );
  const debouncedItems = useDebouncedBasketItems(requestItems);
  const optimizeRequest: BasketOptimizeRequest = {
    items: debouncedItems,
    cards_held: cardsToApiList(cards),
    include_listed_unknown: includeListedUnknown,
    max_stores: maxStores,
    suggest_substitutes: true,
    delivery_cost_per_extra_store_cents: deliveryFee,
  };
  const hasItems = requestItems.length > 0;
  const overItemLimit = requestItems.length > MAX_BASKET_ITEMS;
  const optimizeQuery = useQuery({
    queryKey: ["basket-optimize", optimizeRequest],
    queryFn: () => postOptimizeBasket(optimizeRequest),
    enabled: hasItems && !overItemLimit && debouncedItems.length > 0 &&
      debouncedItems.length <= MAX_BASKET_ITEMS,
    placeholderData: keepPreviousData,
  });

  const waitingForItems = requestItems !== debouncedItems;
  const ready = !overItemLimit && !waitingForItems && !optimizeQuery.isPlaceholderData && !optimizeQuery.isError;
  const data = ready ? optimizeQuery.data : undefined;

  useDocumentMeta({
    title: "Mi Lista Inteligente",
    description:
      "Optimiza tu lista de compras en PlazaVea, Metro, Wong y Tottus con precios reales y descuentos de tarjetas.",
    canonicalPath: "/lista",
  });

  const sharePayload = useMemo(() => {
    if (!data) return null;
    const origin =
      typeof window !== "undefined" ? window.location.origin : "https://canastape.pe";
    return buildWhatsAppSharePayload(data, origin, cards, { includeDelivery: true });
  }, [data, cards]);

  const handleCopyLink = useCallback(async () => {
    if (!sharePayload) return;
    try {
      await navigator.clipboard?.writeText(sharePayload.shareUrl);
      setCopiedLink(true);
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
      copyTimerRef.current = window.setTimeout(() => {
        setCopiedLink(false);
        copyTimerRef.current = null;
      }, 2000);
    } catch {
      // Clipboard API unavailable or denied
    }
  }, [sharePayload]);

  if (!hasItems) {
    return (
      <div className="space-y-8">
        <OptimizerDuelNav active="optimizer" />
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[var(--ink)]">
            Tu lista está vacía
          </h1>
          <p className="mt-2 text-sm text-[var(--ink-muted)]">
            Busca productos o carga una canasta prearmada en 1 clic para comparar el costo total en
            PlazaVea, Metro, Wong y Tottus.
          </p>
        </div>

        <OptimizerCardWallet />
        <QuickAddSearch />

        {presetError ? (
          <div
            role="alert"
            className="flex items-center gap-2 border-l-2 border-[var(--bad)] py-1 pl-3 text-left text-sm text-[var(--bad)]"
          >
            <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{presetError}</span>
          </div>
        ) : null}

        <div className="space-y-3">
          <h2 className="text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]">
            Canastas prearmadas en 1 clic
          </h2>
          <div className="divide-y divide-[var(--hairline)] border-y border-[var(--hairline)]">
            {PRESET_BASKETS.map((preset) => {
              const isLoading = loadingPresetId === preset.id;
              return (
                <div
                  key={preset.id}
                  className="flex flex-col gap-3 py-4 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div>
                    <h3 className="text-sm font-semibold text-[var(--ink)]">{preset.title}</h3>
                    <p className="mt-0.5 text-xs text-[var(--ink-muted)]">{preset.subtitle}</p>
                  </div>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={loadingPresetId !== null}
                    onClick={() => void handleSelectPreset(preset.id)}
                    className="min-h-10 shrink-0"
                  >
                    {isLoading ? (
                      <>
                        <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                        Cargando canasta...
                      </>
                    ) : (
                      "Cargar canasta"
                    )}
                  </Button>
                </div>
              );
            })}
          </div>
        </div>

        <div>
          <Link
            to="/"
            search={DEFAULT_HOME_SEARCH}
            className="inline-flex min-h-10 items-center rounded-md border border-[var(--hairline-strong)] bg-transparent px-4 text-sm font-medium text-[var(--ink)] transition-colors hover:bg-[var(--surface-subtle)]"
          >
            Explorar catálogo
          </Link>
        </div>
      </div>
    );
  }

  const groupedByRetailer = new Map<Retailer, LineBreakdown[]>();
  for (const line of optimizeQuery.data?.per_item_breakdown ?? []) {
    if (!(line.trade_item_id in items)) continue;
    const list = groupedByRetailer.get(line.retailer) ?? [];
    list.push(line);
    groupedByRetailer.set(line.retailer, list);
  }

  return (
    <div className="space-y-8">
      <OptimizerDuelNav active="optimizer" />
      <header className="flex flex-wrap items-end justify-between gap-3 border-b border-[var(--hairline)] pb-5">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[var(--ink)]">
            Mi Lista Inteligente
          </h1>
          <p className="mt-1 text-sm text-[var(--ink-muted)]">
            Cálculo exacto sin acumulación de tarjetas ni promos.
          </p>
        </div>

        {!overItemLimit && (waitingForItems || optimizeQuery.isFetching) ? (
          <span role="status" className="text-xs font-medium text-[var(--ink-muted)]">
            Actualizando precios...
          </span>
        ) : null}
      </header>
      <OptimizerCardWallet />

      <div className="grid grid-cols-1 gap-10 lg:grid-cols-[1fr_360px] lg:items-start">
        <div className="min-w-0 space-y-6">
          <QuickAddSearch />

          <section
            aria-label="Preferencias de optimización"
            className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--hairline)] py-4"
          >
            <div className="flex flex-wrap items-center gap-4">
              <div className="flex items-center gap-2">
                <label
                  htmlFor="toggle-listed-unknown"
                  className="text-xs font-medium text-[var(--ink)]"
                >
                  Incluir Tottus sin stock online confirmado
                </label>
                <ToggleSwitch
                  id="toggle-listed-unknown"
                  checked={includeListedUnknown}
                  onCheckedChange={setIncludeListedUnknown}
                />
                <InfoPopover label="Qué significa stock sin confirmar">
                  Tottus no reporta stock exacto online en este catálogo. Activa esta opción para
                  incluir sus precios con advertencia.
                </InfoPopover>
              </div>

              <div className="flex items-center gap-2">
                <label
                  htmlFor="max-stores-select"
                  className="text-xs font-medium text-[var(--ink-muted)]"
                >
                  Máx. tiendas:
                </label>
                <select
                  id="max-stores-select"
                  value={maxStores}
                  onChange={(e) => setMaxStores(Number(e.target.value) as 1 | 2 | 3 | 4)}
                  className="min-h-9 rounded-md border border-[var(--hairline-strong)] bg-transparent px-2.5 text-sm text-[var(--ink)] focus:border-[var(--ink)] focus:outline-none"
                >
                  <option value={1}>1 tienda</option>
                  <option value={2}>2 tiendas</option>
                  <option value={3}>3 tiendas</option>
                  <option value={4}>4 tiendas</option>
                </select>
              </div>
            </div>
          </section>

          {overItemLimit || optimizeQuery.isError || (!data && groupedByRetailer.size === 0) ? (
            <section aria-label="Productos de tu lista" className="space-y-3">
              <h2 className="text-base font-semibold">Productos de tu lista</h2>
              {overItemLimit ? (
                <p role="status" className="text-sm text-[var(--ink-muted)]">
                  Tu lista tiene {requestItems.length} productos. Reduce la lista al límite de {MAX_BASKET_ITEMS} productos distintos para calcular precios.
                </p>
              ) : null}
              <ul className="divide-y divide-[var(--hairline)] border-y border-[var(--hairline)]">
                {Object.entries(items).map(([id, item]) => {
                  const name = item.name ?? id;
                  return (
                    <li key={id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                      <Link to="/producto/$tradeItemId" params={{ tradeItemId: id }} className="text-sm font-medium underline-offset-4 hover:underline">
                        {name}
                      </Link>
                      <BasketQuantityControls tradeItemId={id} name={name} qty={item.qty} />
                    </li>
                  );
                })}
              </ul>
            </section>
          ) : (
            <SupermarketModeChecklist groups={groupedByRetailer} items={items} ready={Boolean(data)}>
              {(checkboxFor) => Array.from(groupedByRetailer.entries()).map(([retailer, lines]) => (
                <section key={retailer} className="space-y-1">
                  <div className="flex items-center justify-between border-b border-[var(--hairline-strong)] pb-2">
                    <RetailerBadge retailer={retailer} />
                    <span className="price-num text-sm font-semibold tabular-nums text-[var(--ink)]">
                      {formatPEN(lines.reduce((acc, l) => acc + l.line_total_cents, 0))}
                    </span>
                  </div>

                  <div className="divide-y divide-[var(--hairline)]">
                    {lines.map((line) => {
                      const qty = items[line.trade_item_id].qty;
                      return (
                        <div key={line.trade_item_id} className="space-y-2 py-3.5">
                          <div className="flex flex-wrap items-start justify-between gap-3">
                            {checkboxFor(line)}
                            <div className="min-w-0 flex-1">
                              <Link
                                to="/producto/$tradeItemId"
                                params={{ tradeItemId: line.trade_item_id }}
                                className="text-sm font-medium text-[var(--ink)] underline-offset-4 hover:underline"
                              >
                                {line.canonical_name}
                              </Link>
                              <div className="mt-1 flex flex-wrap items-center gap-2">
                                <span className="text-xs font-medium text-[var(--ink-muted)]">
                                  {line.applied_mechanism === "card"
                                    ? "Tarjeta"
                                    : line.applied_mechanism === "promo"
                                      ? "Promo"
                                      : "Normal"}
                                </span>
                                {line.warnings.includes("STOCK_UNCONFIRMED_ONLINE") ? (
                                  <span className="inline-flex items-center gap-1">
                                    <span className="inline-flex items-center gap-1 text-xs font-medium text-[var(--bad)]">
                                      <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                                      Stock sin confirmar
                                    </span>
                                    <InfoPopover label={`Información de stock para ${line.canonical_name}`}>
                                      Esta tienda no confirma stock exacto online en el catálogo. Verifica
                                      disponibilidad al comprar.
                                    </InfoPopover>
                                  </span>
                                ) : null}
                              </div>
                            </div>

                            <BasketQuantityControls tradeItemId={line.trade_item_id} name={line.canonical_name} qty={qty} />

                            <div className="text-right">
                              <p className="price-num text-base font-semibold tabular-nums text-[var(--ink)]">
                                {formatPEN(line.line_total_cents)}
                              </p>
                              <p className="price-num text-xs tabular-nums text-[var(--ink-muted)]">
                                {formatPEN(line.unit_effective_cents)} c/u
                              </p>
                            </div>
                          </div>

                          {data ? <PromoTierBanner line={line} /> : null}
                        </div>
                      );
                    })}
                  </div>
                </section>
              ))}
            </SupermarketModeChecklist>
          )}

          {data && data.missing_items.length > 0 ? (
            <section className="space-y-3 border-t border-[var(--hairline)] pt-6">
              <h2 className="text-base font-semibold text-[var(--ink)]">
                Productos no disponibles (
                <span className="price-num tabular-nums">{data.missing_items.length}</span>)
              </h2>
              <div className="divide-y divide-[var(--hairline)]">
                {data.missing_items.map((miss) => {
                  const knownName = items[miss.trade_item_id]?.name;
                  return (
                    <div key={miss.trade_item_id} className="space-y-2 py-3">
                      <div className="flex items-center justify-between gap-2">
                        <div>
                          <span className="text-sm font-medium tabular-nums text-[var(--ink)]">
                            {knownName ?? "Producto no disponible"} (x{miss.qty})
                          </span>
                          {!knownName ? (
                            <p className="text-xs text-[var(--ink-muted)]">
                              ID: {miss.trade_item_id}
                            </p>
                          ) : null}
                        </div>
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => removeItem(miss.trade_item_id)}
                        >
                          Quitar
                        </Button>
                      </div>
                      {miss.substitutes.length > 0 ? (
                        <div className="space-y-1.5 border-t border-[var(--hairline)] pt-2">
                          <p className="text-xs font-medium text-[var(--ink-muted)]">
                            Sustitutos sugeridos:
                          </p>
                          {miss.substitutes.slice(0, 3).map((sub) => (
                            <div
                              key={`${sub.trade_item_id}-${sub.retailer}`}
                              className="flex flex-wrap items-center justify-between gap-2 text-xs"
                            >
                              <div className="flex items-center gap-2">
                                <RetailerBadge retailer={sub.retailer} />
                                <span className="font-medium text-[var(--ink)]">
                                  {sub.canonical_name}
                                </span>
                              </div>
                              <div className="flex items-center gap-2">
                                <span className="price-num font-semibold tabular-nums text-[var(--ink)]">
                                  {formatPEN(sub.selling_price_cents)}
                                </span>
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  onClick={() =>
                                    replaceItem(
                                      miss.trade_item_id,
                                      sub.trade_item_id,
                                      sub.canonical_name,
                                    )
                                  }
                                >
                                  Reemplazar
                                </Button>
                              </div>
                            </div>
                          ))}
                        </div>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            </section>
          ) : null}
        </div>

        <aside className="space-y-6 lg:sticky lg:top-20">
          <section aria-label="Resultado de la optimización" className="space-y-4 border-y border-[var(--hairline)] py-4">
            <div role="group" aria-label="Costo de envío o movilidad por tienda adicional">
              <h2 className="text-xs font-semibold text-[var(--ink-muted)]">
                Envío o movilidad por tienda adicional
              </h2>
              <div className="mt-2 grid grid-cols-2 gap-1.5 min-[400px]:grid-cols-4">
                {DELIVERY_OPTIONS.map((fee) => (
                  <Button
                    key={fee}
                    type="button"
                    size="sm"
                    variant={deliveryFee === fee ? "primary" : "secondary"}
                    aria-pressed={deliveryFee === fee}
                    onClick={() => setDeliveryFee(fee)}
                    className="price-num min-h-10 tabular-nums"
                  >
                    {fee === 0 ? "S/ 0" : formatPEN(fee)}
                  </Button>
                ))}
              </div>
            </div>
            {data ? <OptimizationVerdict data={data} /> : null}
            {optimizeQuery.isError && !waitingForItems && !overItemLimit ? (
              <div className="space-y-2">
                <p role="alert" className="text-sm text-[var(--bad)]">No pudimos calcular los precios de tu lista.</p>
                <Button type="button" variant="secondary" onClick={() => void optimizeQuery.refetch()}>Reintentar</Button>
              </div>
            ) : null}
          </section>
          {data ? <SingleStoreRanking data={data} /> : null}

          {sharePayload ? (
            <div className="space-y-2.5">
              <Button
                type="button"
                variant="primary"
                size="md"
                onClick={() => void handleCopyLink()}
                className="min-h-11 w-full"
              >
                {copiedLink ? (
                  <>
                    <Check className="h-4 w-4" aria-hidden="true" />
                    Enlace copiado
                  </>
                ) : (
                  <>
                    <Copy className="h-4 w-4" aria-hidden="true" />
                    Copiar enlace
                  </>
                )}
              </Button>
              <a
                href={sharePayload.whatsappUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-md border border-[var(--hairline-strong)] bg-transparent px-4 text-sm font-medium text-[var(--ink)] transition-colors hover:bg-[var(--surface-subtle)]"
              >
                <Share2 className="h-4 w-4" aria-hidden="true" />
                Compartir por WhatsApp
              </a>
            </div>
          ) : null}
        </aside>
      </div>

      {data && !optimizeQuery.isError ? (
        <AdSlot slotId="basket-post-list" variant="post-list" />
      ) : null}
    </div>
  );
}

function BasketQuantityControls({ tradeItemId, name, qty }: { tradeItemId: string; name: string; qty: number }) {
  const setQty = useBasketStore((state) => state.setQty);
  const removeItem = useBasketStore((state) => state.removeItem);

  return (
    <div className="flex items-center gap-1.5">
      <Button size="icon" variant="secondary" aria-label={`Disminuir ${name}`} onClick={() => setQty(tradeItemId, qty - 1)}>
        <Minus className="h-4 w-4" aria-hidden="true" />
      </Button>
      <span className="price-num min-w-6 text-center text-sm font-semibold tabular-nums text-[var(--ink)]">
        {qty}
      </span>
      <Button size="icon" variant="secondary" aria-label={`Aumentar ${name}`} onClick={() => setQty(tradeItemId, qty + 1)} disabled={qty >= 99}>
        <Plus className="h-4 w-4" aria-hidden="true" />
      </Button>
      <Button size="icon" variant="ghost" aria-label={`Eliminar ${name}`} onClick={() => removeItem(tradeItemId)}>
        <Trash2 className="h-4 w-4" aria-hidden="true" />
      </Button>
    </div>
  );
}

function OptimizationVerdict({ data }: { data: BasketOptimizeResponse }) {
  const bestSingle = data.single_store_ranking.find((store) => store.complete);
  const split = data.best_split;
  const covered = data.per_item_breakdown.length;
  const total = covered + data.missing_items.length;
  const coversList = covered > 0 && covered === total;
  const goesToSeveralStores = split.stores.length > 1;
  const recommendsSplit = coversList && goesToSeveralStores && bestSingle && data.split_recommended &&
    data.net_savings_vs_best_single_cents > 0;
  const verdict = !coversList
    ? "Cobertura incompleta"
    : !goesToSeveralStores
      ? "Mejor 1 sola tienda"
      : recommendsSplit
        ? "Conviene dividir"
        : "Varias tiendas cubren tu lista";

  return (
    <div className="space-y-3 bg-[var(--ink)] px-4 py-4 text-[var(--canvas)]" aria-live="polite">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="bg-[var(--accent)] px-2 py-1 text-xs font-semibold text-[var(--accent-ink)]">{verdict}</h3>
        <span className="text-xs">{covered}/{total} productos</span>
      </div>
      {covered > 0 ? (
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <p className="text-xs">{coversList ? "Total estimado" : "Subtotal de productos disponibles"}</p>
          <p className="price-num text-2xl font-semibold tabular-nums">{formatPEN(split.net_total_cents ?? split.total_cents)}</p>
        </div>
      ) : null}
      {goesToSeveralStores ? (
        <p className="text-xs">Incluye {formatPEN(split.delivery_cost_cents)} de envío o movilidad adicional.</p>
      ) : null}
      {recommendsSplit ? (
        <p className="text-sm font-semibold text-[var(--accent)]">
          Ahorro neto de {formatPEN(data.net_savings_vs_best_single_cents)} frente a {RETAILER_META[bestSingle.retailer].label}.
        </p>
      ) : coversList && goesToSeveralStores && !bestSingle ? (
        <p className="text-xs">Ninguna tienda cubre todos los productos por sí sola.</p>
      ) : null}
      {split.stores.length > 0 ? (
        <div className="flex flex-wrap gap-1.5">
          {split.stores.map((retailer) => (
            <RetailerBadge key={retailer} retailer={retailer} className="text-[var(--canvas)]" />
          ))}
        </div>
      ) : null}
    </div>
  );
}

function SingleStoreRanking({ data }: { data: BasketOptimizeResponse }) {
  const bestSingle = data.single_store_ranking.find((store) => store.complete);
  if (data.single_store_ranking.length === 0) return null;

  return (
    <section aria-label="Comparación en una sola tienda" className="space-y-3">
      <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
        Comparación en una sola tienda
      </h2>
      <div className="divide-y divide-[var(--hairline)] border-y border-[var(--hairline)]">
        {data.single_store_ranking.map((store) => {
          const diffCents = bestSingle && store.complete ? store.total_cents - bestSingle.total_cents : null;
          return (
            <div key={store.retailer} className="flex items-center justify-between gap-2 py-2.5">
              <div className="min-w-0 space-y-0.5">
                <RetailerBadge retailer={store.retailer} />
                <p className="text-xs tabular-nums text-[var(--ink-muted)]">
                  {store.covered_items}/{store.covered_items + store.missing_items_count} productos
                </p>
              </div>
              <div className="text-right">
                <p className="price-num text-sm font-semibold tabular-nums text-[var(--ink)]">
                  {store.covered_items > 0 ? formatPEN(store.total_cents) : "—"}
                </p>
                {!store.complete ? (
                  <p className="text-xs text-[var(--ink-muted)]">Incompleta</p>
                ) : diffCents === 0 ? (
                  <p className="text-xs font-medium text-[var(--good)]">Más barata</p>
                ) : diffCents !== null ? (
                  <p className="price-num text-xs tabular-nums text-[var(--ink-muted)]">+{formatPEN(diffCents)}</p>
                ) : null}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
