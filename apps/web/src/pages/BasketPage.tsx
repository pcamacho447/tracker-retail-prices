import { DEFAULT_HOME_SEARCH } from "@/router";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { AlertTriangle, Minus, Plus, Sparkles, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import {
  postOptimizeBasket,
  type BasketOptimizeRequest,
  type LineBreakdown,
} from "@/api/client";
import { RetailerBadge } from "@/components/RetailerBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { InfoPopover } from "@/components/ui/info-popover";
import { ToggleSwitch } from "@/components/ui/switch";
import { formatPEN, RETAILER_META } from "@/lib/format";
import {
  cardsToApiList,
  type CardKey,
  useBasketStore,
} from "@/store/basketStore";

function useDebouncedBasketRequest(req: BasketOptimizeRequest | null): BasketOptimizeRequest | null {
  const [debounced, setDebounced] = useState<BasketOptimizeRequest | null>(req);
  const itemsKey = JSON.stringify(req?.items ?? []);
  const prefsKey = JSON.stringify({
    cards: req?.cards_held ?? [],
    inc: req?.include_listed_unknown ?? true,
    max: req?.max_stores ?? 2,
  });

  // Immediate update on preference/card toggles or empty state
  useEffect(() => {
    setDebounced(req);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prefsKey]);

  // 300ms debounce on rapid qty changes
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebounced(req);
    }, 300);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [itemsKey]);

  return debounced;
}

export function BasketPage() {
  const items = useBasketStore((s) => s.items);
  const cards = useBasketStore((s) => s.cards);
  const includeListedUnknown = useBasketStore((s) => s.includeListedUnknown);
  const maxStores = useBasketStore((s) => s.maxStores);

  const setQty = useBasketStore((s) => s.setQty);
  const removeItem = useBasketStore((s) => s.removeItem);
  const replaceItem = useBasketStore((s) => s.replaceItem);
  const toggleCard = useBasketStore((s) => s.toggleCard);
  const setCard = useBasketStore((s) => s.setCard);
  const setIncludeListedUnknown = useBasketStore((s) => s.setIncludeListedUnknown);
  const setMaxStores = useBasketStore((s) => s.setMaxStores);

  const itemEntries = Object.entries(items);

  const rawRequest = useMemo<BasketOptimizeRequest | null>(() => {
    if (itemEntries.length === 0) return null;
    return {
      items: itemEntries.map(([trade_item_id, meta]) => ({
        trade_item_id,
        qty: meta.qty,
      })),
      cards_held: cardsToApiList(cards),
      include_listed_unknown: includeListedUnknown,
      max_stores: maxStores,
      suggest_substitutes: true,
    };
  }, [itemEntries, cards, includeListedUnknown, maxStores]);

  const debouncedReq = useDebouncedBasketRequest(rawRequest);

  const optimizeQuery = useQuery({
    queryKey: ["basket-optimize", debouncedReq],
    queryFn: () => postOptimizeBasket(debouncedReq!),
    enabled: debouncedReq !== null,
    placeholderData: keepPreviousData,
  });

  if (itemEntries.length === 0) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center">
        <h1 className="text-xl font-bold text-[#0F172A]">Tu lista está vacía</h1>
        <p className="mt-2 text-sm text-[#475569]">
          Agrega productos desde el buscador para comparar el costo total en PlazaVea, Metro, Wong y Tottus.
        </p>
        <Link
          to="/"
          search={DEFAULT_HOME_SEARCH}
          className="mt-5 inline-flex min-h-11 items-center rounded-lg bg-[#0F766E] px-5 text-sm font-semibold text-white hover:bg-[#0D5D57]"
        >
          Explorar productos
        </Link>
      </div>
    );
  }

  const data = optimizeQuery.data;
  const bestSingle = data?.single_store_ranking[0];

  const groupedByRetailer = new Map<string, LineBreakdown[]>();
  for (const line of data?.per_item_breakdown ?? []) {
    const list = groupedByRetailer.get(line.retailer) ?? [];
    list.push(line);
    groupedByRetailer.set(line.retailer, list);
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-[#0F172A]">Mi Lista Inteligente</h1>
          <p className="text-sm text-[#475569]">
            Cálculo exacto sin acumulación de tarjetas ni promos.
          </p>
        </div>
        {optimizeQuery.isPlaceholderData ? (
          <span className="text-xs font-medium text-[#0F766E]">
            Actualizando precios...
          </span>
        ) : null}
      </div>

      <section
        aria-label="Preferencias de optimización"
        className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white p-4"
      >
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-[#475569]">
            Mis tarjetas:
          </span>
          {(
            [
              ["oh", "Oh!"],
              ["cencosud", "Cencosud"],
              ["cmr", "CMR"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              aria-pressed={cards[key]}
              onClick={() => toggleCard(key)}
              className={`min-h-9 rounded-lg border px-3 text-xs font-semibold cursor-pointer ${
                cards[key]
                  ? "border-[#0F766E] bg-[#0F766E] text-white"
                  : "border-slate-300 bg-white text-[#0F172A] hover:bg-slate-50"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-4">
          <div className="flex items-center gap-2">
            <label
              htmlFor="toggle-listed-unknown"
              className="text-xs font-medium text-[#0F172A]"
            >
              Incluir Tottus sin stock online confirmado
            </label>
            <ToggleSwitch
              id="toggle-listed-unknown"
              checked={includeListedUnknown}
              onCheckedChange={setIncludeListedUnknown}
            />
            <InfoPopover label="Qué significa stock sin confirmar">
              Tottus no reporta stock exacto online en este catálogo. Activa esta opción para incluir sus precios con advertencia.
            </InfoPopover>
          </div>

          <div className="flex items-center gap-2">
            <label htmlFor="max-stores-select" className="text-xs font-medium text-[#475569]">
              Máx. tiendas:
            </label>
            <select
              id="max-stores-select"
              value={maxStores}
              onChange={(e) => setMaxStores(Number(e.target.value) as 1 | 2 | 3 | 4)}
              className="min-h-9 rounded-lg border border-slate-300 bg-white px-2.5 text-sm text-[#0F172A]"
            >
              <option value={1}>1 tienda</option>
              <option value={2}>2 tiendas</option>
              <option value={3}>3 tiendas</option>
              <option value={4}>4 tiendas</option>
            </select>
          </div>
        </div>
      </section>

      {data ? (
        <section className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <p className="text-xs font-semibold uppercase tracking-wider text-[#475569]">
              Mejor tienda única
            </p>
            {bestSingle ? (
              <div className="mt-2 flex items-baseline justify-between">
                <div className="flex items-center gap-2">
                  <RetailerBadge retailer={bestSingle.retailer} />
                  <span className="text-xs text-[#475569]">
                    {bestSingle.covered_items}/{bestSingle.covered_items + bestSingle.missing_items_count} productos
                  </span>
                </div>
                <p className="text-2xl font-bold text-[#0F172A] tabular-nums">
                  {formatPEN(bestSingle.total_cents)}
                </p>
              </div>
            ) : null}
          </div>

          <div className="rounded-xl border-2 border-[#0F766E] bg-white p-4">
            <div className="flex items-center justify-between gap-2">
              <p className="text-xs font-semibold uppercase tracking-wider text-[#0F766E]">
                Split óptimo ({data.best_split.stores.length}{" "}
                {data.best_split.stores.length === 1 ? "tienda" : "tiendas"})
              </p>
              {data.savings_vs_best_single_cents > 0 ? (
                <Badge className="bg-[#DCFCE7] text-[#15803D] tabular-nums">
                  Ahorras {formatPEN(data.savings_vs_best_single_cents)}
                </Badge>
              ) : null}
            </div>
            <div className="mt-2 flex flex-wrap items-baseline justify-between gap-2">
              <div className="flex flex-wrap gap-1.5">
                {data.best_split.stores.map((r) => (
                  <RetailerBadge key={r} retailer={r} />
                ))}
              </div>
              <p className="text-2xl font-bold text-[#0F172A] tabular-nums">
                {formatPEN(data.best_split.total_cents)}
              </p>
            </div>
          </div>
        </section>
      ) : null}

      {Array.from(groupedByRetailer.entries()).map(([retailer, lines]) => (
        <section
          key={retailer}
          className="rounded-xl border border-slate-200 bg-white p-4 space-y-3"
        >
          <div className="flex items-center justify-between border-b border-slate-100 pb-2.5">
            <RetailerBadge retailer={retailer as keyof typeof RETAILER_META} />
            <span className="text-sm font-bold text-[#0F172A] tabular-nums">
              {formatPEN(lines.reduce((acc, l) => acc + l.line_total_cents, 0))}
            </span>
          </div>

          <div className="divide-y divide-slate-100">
            {lines.map((line) => (
              <div key={line.trade_item_id} className="py-3 space-y-2">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <Link
                      to="/producto/$tradeItemId"
                      params={{ tradeItemId: line.trade_item_id }}
                      className="text-sm font-semibold text-[#0F172A] hover:text-[#0F766E]"
                    >
                      {line.canonical_name}
                    </Link>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5">
                      <Badge className="bg-slate-100 text-[#0F172A]">
                        {line.applied_mechanism === "card"
                          ? "Tarjeta"
                          : line.applied_mechanism === "promo"
                            ? "Promo"
                            : "Normal"}
                      </Badge>
                      {line.warnings.includes("STOCK_UNCONFIRMED_ONLINE") ? (
                        <span className="inline-flex items-center gap-1 rounded bg-amber-100 px-2 py-0.5 text-xs font-medium text-[#B45309]">
                          <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                          STOCK_UNCONFIRMED_ONLINE
                        </span>
                      ) : null}
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    <Button
                      size="icon"
                      variant="secondary"
                      aria-label={`Disminuir ${line.canonical_name}`}
                      onClick={() => setQty(line.trade_item_id, line.qty - 1)}
                    >
                      <Minus className="h-4 w-4" aria-hidden="true" />
                    </Button>
                    <span className="min-w-6 text-center text-sm font-bold tabular-nums">
                      {line.qty}
                    </span>
                    <Button
                      size="icon"
                      variant="secondary"
                      aria-label={`Aumentar ${line.canonical_name}`}
                      onClick={() => setQty(line.trade_item_id, line.qty + 1)}
                    >
                      <Plus className="h-4 w-4" aria-hidden="true" />
                    </Button>
                    <Button
                      size="icon"
                      variant="ghost"
                      aria-label={`Eliminar ${line.canonical_name}`}
                      onClick={() => removeItem(line.trade_item_id)}
                    >
                      <Trash2 className="h-4 w-4 text-[#475569]" aria-hidden="true" />
                    </Button>
                  </div>

                  <div className="text-right tabular-nums">
                    <p className="text-base font-bold text-[#0F172A]">
                      {formatPEN(line.line_total_cents)}
                    </p>
                    <p className="text-xs text-[#475569]">
                      {formatPEN(line.unit_effective_cents)} c/u
                    </p>
                  </div>
                </div>

                {line.next_tier_hint ? (
                  <button
                    type="button"
                    onClick={() => {
                      const hint = line.next_tier_hint!;
                      if (hint.kind === "promo_tier") {
                        setQty(line.trade_item_id, hint.target_qty);
                      } else if (hint.card_program) {
                        const map: Record<string, CardKey> = {
                          "Oh!": "oh",
                          CMR: "cmr",
                          Cencosud: "cencosud",
                        };
                        const k = map[hint.card_program];
                        if (k) setCard(k, true);
                      }
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[#CCFBF1] px-3 py-1.5 text-xs font-semibold text-[#0F766E] hover:bg-[#99F6E4] cursor-pointer"
                  >
                    <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                    {line.next_tier_hint.kind === "promo_tier" ? (
                      <span>
                        Agrega +{line.next_tier_hint.add_qty} para llevar{" "}
                        {line.next_tier_hint.target_qty} y ahorrar{" "}
                        {formatPEN(line.next_tier_hint.potential_savings_cents)}
                      </span>
                    ) : (
                      <span>
                        Activar tarjeta {line.next_tier_hint.card_program} y ahorrar{" "}
                        {formatPEN(line.next_tier_hint.potential_savings_cents)}
                      </span>
                    )}
                  </button>
                ) : null}
              </div>
            ))}
          </div>
        </section>
      ))}

      {data && data.missing_items.length > 0 ? (
        <section className="rounded-xl border border-amber-200 bg-amber-50/50 p-4 space-y-3">
          <h2 className="text-base font-bold text-[#0F172A]">
            Productos no disponibles ({data.missing_items.length})
          </h2>
          {data.missing_items.map((miss) => (
            <div key={miss.trade_item_id} className="space-y-2 rounded-lg bg-white p-3">
              <div className="flex items-center justify-between">
                <span className="text-sm font-medium text-[#0F172A]">
                  {miss.trade_item_id} (x{miss.qty})
                </span>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => removeItem(miss.trade_item_id)}
                >
                  Quitar
                </Button>
              </div>
              {miss.substitutes.length > 0 ? (
                <div className="space-y-1.5 border-t border-slate-100 pt-2">
                  <p className="text-xs font-medium text-[#475569]">
                    Sustitutos sugeridos:
                  </p>
                  {miss.substitutes.slice(0, 3).map((sub) => (
                    <div
                      key={`${sub.trade_item_id}-${sub.retailer}`}
                      className="flex flex-wrap items-center justify-between gap-2 text-xs"
                    >
                      <div className="flex items-center gap-2">
                        <RetailerBadge retailer={sub.retailer} />
                        <span className="font-medium text-[#0F172A]">
                          {sub.canonical_name}
                        </span>
                      </div>
                      <div className="flex items-center gap-2 tabular-nums">
                        <span className="font-bold">{formatPEN(sub.selling_price_cents)}</span>
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => replaceItem(miss.trade_item_id, sub.trade_item_id)}
                        >
                          Reemplazar
                        </Button>
                      </div>
                    </div>
                  ))}
                </div>
              ) : null}
            </div>
          ))}
        </section>
      ) : null}
    </div>
  );
}
