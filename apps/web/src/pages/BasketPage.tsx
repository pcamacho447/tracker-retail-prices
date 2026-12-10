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
  Search,
  Share2,
  ShoppingBasket,
  Sparkles,
  Trash2,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  fetchSearch,
  postOptimizeBasket,
  type BasketOptimizeRequest,
  type LineBreakdown,
} from "@/api/client";
import { AdSlot } from "@/components/AdSlot";
import { RetailerBadge } from "@/components/RetailerBadge";
import { Badge } from "@/components/ui/badge";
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
import {
  cardsToApiList,
  type CardKey,
  useBasketStore,
} from "@/store/basketStore";

function QuickAddSearch() {
  const addItem = useBasketStore((s) => s.addItem);
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");

  useEffect(() => {
    const trimmed = query.trim();
    if (trimmed.length < 2) {
      setDebouncedQuery("");
      return;
    }
    const timer = window.setTimeout(() => {
      setDebouncedQuery(trimmed);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [query]);

  const searchQuery = useQuery({
    queryKey: ["quick-add-search", debouncedQuery],
    queryFn: () => fetchSearch({ q: debouncedQuery, page_size: 5 }),
    enabled: debouncedQuery.length >= 2,
  });

  const results = searchQuery.data?.items ?? [];
  const showResults = debouncedQuery.length >= 2;

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 text-left space-y-3">
      <div className="relative">
        <Search
          className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B]"
          aria-hidden="true"
        />
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Buscar producto para agregar (ej. arroz, leche, detergente)..."
          aria-label="Buscar producto para agregar a la lista"
          className="min-h-11 w-full rounded-lg border border-slate-300 bg-white pl-9 pr-3 text-sm text-[#0F172A] placeholder:text-[#64748B] focus:border-[#0F766E] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/20"
        />
      </div>

      {showResults ? (
        searchQuery.isLoading ? (
          <div className="flex items-center gap-2 py-2 text-xs text-[#475569]">
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            Buscando productos...
          </div>
        ) : searchQuery.isError ? (
          <p className="text-xs text-red-700">
            No se pudo buscar productos. Intenta nuevamente.
          </p>
        ) : results.length === 0 ? (
          <p className="text-xs text-[#475569]">
            No encontramos productos para &ldquo;{debouncedQuery}&rdquo;.
          </p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {results.map((item) => (
              <li
                key={item.trade_item_id}
                className="flex flex-wrap items-center justify-between gap-2 py-2"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-[#0F172A]">
                    {item.canonical_name}
                  </p>
                  <p className="text-xs text-[#475569]">
                    {item.n_retailers} {item.n_retailers === 1 ? "tienda" : "tiendas"} · desde{" "}
                    <span className="price-pen font-semibold text-[#0F172A]">
                      {formatPEN(item.min_effective_cents)}
                    </span>
                  </p>
                </div>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => addItem(item.trade_item_id, 1, item.canonical_name)}
                  className="min-h-11 sm:min-h-9 shrink-0"
                >
                  + Agregar
                </Button>
              </li>
            ))}
          </ul>
        )
      ) : null}
    </div>
  );
}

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
  const search = useSearch({ from: "/lista" });
  const navigate = useNavigate({ from: "/lista" });

  const items = useBasketStore((s) => s.items);
  const cards = useBasketStore((s) => s.cards);
  const includeListedUnknown = useBasketStore((s) => s.includeListedUnknown);
  const maxStores = useBasketStore((s) => s.maxStores);

  const setQty = useBasketStore((s) => s.setQty);
  const removeItem = useBasketStore((s) => s.removeItem);
  const replaceItem = useBasketStore((s) => s.replaceItem);
  const loadItems = useBasketStore((s) => s.loadItems);
  const toggleCard = useBasketStore((s) => s.toggleCard);
  const setCard = useBasketStore((s) => s.setCard);
  const setIncludeListedUnknown = useBasketStore((s) => s.setIncludeListedUnknown);
  const setMaxStores = useBasketStore((s) => s.setMaxStores);

  const [loadingPresetId, setLoadingPresetId] = useState<PresetBasketId | null>(null);
  const [presetError, setPresetError] = useState<string | null>(null);
  const [copiedLink, setCopiedLink] = useState(false);

  const hydratedUrlKeyRef = useRef<string | null>(null);
  const copyTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  const handleSelectPreset = useCallback(
    async (presetId: PresetBasketId) => {
      setLoadingPresetId(presetId);
      setPresetError(null);
      try {
        const resolved = await resolvePresetBasket(presetId);
        if (resolved.length === 0) {
          setPresetError(
            "No pudimos encontrar productos disponibles para esa canasta en este momento.",
          );
          return;
        }
        loadItems(resolved, "replace");
      } catch {
        setPresetError(
          "Ocurrió un error al cargar la canasta prearmada. Intenta nuevamente.",
        );
      } finally {
        setLoadingPresetId(null);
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

  const data = optimizeQuery.data;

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
    return buildWhatsAppSharePayload(data, origin, cards);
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

  if (itemEntries.length === 0) {
    return (
      <div className="space-y-6">
        <div className="rounded-2xl border border-slate-200 bg-white p-6 sm:p-8 text-center space-y-5">
          <div>
            <h1 className="text-xl font-bold text-[#0F172A]">Tu lista está vacía</h1>
            <p className="mt-2 text-sm text-[#475569]">
              Busca productos o carga una canasta prearmada en 1 clic para comparar el costo total en PlazaVea, Metro, Wong y Tottus.
            </p>
          </div>

          <QuickAddSearch />

          {presetError ? (
            <div
              role="alert"
              className="flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-left text-sm text-[#92400E]"
            >
              <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{presetError}</span>
            </div>
          ) : null}

          <div className="text-left space-y-3 pt-2">
            <div className="flex items-center gap-2">
              <ShoppingBasket className="h-4 w-4 text-[#0F766E]" aria-hidden="true" />
              <h2 className="text-sm font-bold text-[#0F172A]">
                Canastas prearmadas en 1 clic
              </h2>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {PRESET_BASKETS.map((preset) => {
                const isLoading = loadingPresetId === preset.id;
                return (
                  <div
                    key={preset.id}
                    className="flex flex-col justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50/60 p-4"
                  >
                    <div>
                      <h3 className="text-sm font-bold text-[#0F172A]">
                        {preset.title}
                      </h3>
                      <p className="mt-1 text-xs text-[#475569]">
                        {preset.subtitle}
                      </p>
                    </div>
                    <Button
                      type="button"
                      variant="primary"
                      size="md"
                      disabled={loadingPresetId !== null}
                      onClick={() => void handleSelectPreset(preset.id)}
                      className="min-h-11 w-full"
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

          <div className="pt-2">
            <Link
              to="/"
              search={DEFAULT_HOME_SEARCH}
              className="inline-flex min-h-11 items-center rounded-lg border border-slate-300 bg-white px-5 text-sm font-semibold text-[#0F172A] hover:bg-slate-50"
            >
              Explorar catálogo
            </Link>
          </div>
        </div>
      </div>
    );
  }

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

        <div className="flex flex-wrap items-center gap-2">
          {optimizeQuery.isPlaceholderData ? (
            <span className="text-xs font-medium text-[#0F766E]">
              Actualizando precios...
            </span>
          ) : null}
          {sharePayload ? (
            <>
              <a
                href={sharePayload.whatsappUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-[#047857] px-4 text-sm font-semibold text-white transition-colors hover:bg-[#065F46]"
              >
                <Share2 className="h-4 w-4" aria-hidden="true" />
                Compartir por WhatsApp
              </a>
              <Button
                type="button"
                variant="secondary"
                size="md"
                onClick={() => void handleCopyLink()}
                className="min-h-11"
              >
                {copiedLink ? (
                  <>
                    <Check className="h-4 w-4 text-[#047857]" aria-hidden="true" />
                    Enlace copiado
                  </>
                ) : (
                  <>
                    <Copy className="h-4 w-4" aria-hidden="true" />
                    Copiar enlace
                  </>
                )}
              </Button>
            </>
          ) : null}
        </div>
      </div>

      <QuickAddSearch />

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
                <p className="price-pen text-2xl font-bold text-[#0F172A]">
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
                <Badge className="price-pen border border-[#A7F3D0] bg-[#ECFDF5] text-[#047857]">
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
              <p className="price-pen text-2xl font-bold text-[#0F172A]">
                {formatPEN(data.best_split.total_cents)}
              </p>
            </div>
          </div>
        </section>
      ) : null}

      {data && data.single_store_ranking.length > 1 ? (
        <section
          aria-label="Comparación en una sola tienda"
          className="rounded-xl border border-slate-200 bg-white p-4"
        >
          <h2 className="text-xs font-semibold uppercase tracking-wider text-[#475569]">
            Comparación en una sola tienda
          </h2>
          <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {data.single_store_ranking.map((store) => {
              const isCheapest = bestSingle?.retailer === store.retailer;
              const diffCents = bestSingle ? store.total_cents - bestSingle.total_cents : 0;
              return (
                <div
                  key={store.retailer}
                  className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50/60 px-3 py-2"
                >
                  <div className="min-w-0 space-y-1">
                    <RetailerBadge retailer={store.retailer} />
                    <p className="text-xs text-[#475569] tabular-nums">
                      {store.covered_items}/{store.covered_items + store.missing_items_count} productos
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="price-pen text-sm font-bold text-[#0F172A]">
                      {formatPEN(store.total_cents)}
                    </p>
                    {isCheapest ? (
                      <p className="text-xs font-semibold text-[#047857]">Más barata</p>
                    ) : diffCents > 0 ? (
                      <p className="price-pen text-xs font-medium text-[#64748B]">
                        +{formatPEN(diffCents)}
                      </p>
                    ) : !store.complete ? (
                      <p className="text-xs font-medium text-[#92400E]">Incompleta</p>
                    ) : null}
                  </div>
                </div>
              );
            })}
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
            <span className="price-pen text-sm font-bold text-[#0F172A]">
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
                      <Badge
                        className={
                          line.applied_mechanism === "card"
                            ? "bg-[#EEF2FF] text-[#4338CA]"
                            : line.applied_mechanism === "promo"
                              ? "bg-[#FFFBEB] text-[#92400E]"
                              : "bg-slate-100 text-[#475569]"
                        }
                      >
                        {line.applied_mechanism === "card"
                          ? "Tarjeta"
                          : line.applied_mechanism === "promo"
                            ? "Promo"
                            : "Normal"}
                      </Badge>
                      {line.warnings.includes("STOCK_UNCONFIRMED_ONLINE") ? (
                        <span className="inline-flex items-center gap-1">
                          <span className="inline-flex items-center gap-1 rounded-md border border-[#FDE68A] bg-[#FFFBEB] px-2 py-0.5 text-xs font-medium text-[#92400E]">
                            <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                            Stock sin confirmar
                          </span>
                          <InfoPopover label={`Información de stock para ${line.canonical_name}`}>
                            Esta tienda no confirma stock exacto online en el catálogo. Verifica disponibilidad al comprar.
                          </InfoPopover>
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

                  <div className="text-right">
                    <p className="price-pen text-base font-bold text-[#0F172A]">
                      {formatPEN(line.line_total_cents)}
                    </p>
                    <p className="price-pen text-xs text-[#475569]">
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
                      <span className="price-pen">
                        Agrega +{line.next_tier_hint.add_qty} para llevar{" "}
                        {line.next_tier_hint.target_qty} y ahorrar{" "}
                        {formatPEN(line.next_tier_hint.potential_savings_cents)}
                      </span>
                    ) : (
                      <span className="price-pen">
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
          {data.missing_items.map((miss) => {
            const knownName = items[miss.trade_item_id]?.name;
            return (
              <div key={miss.trade_item_id} className="space-y-2 rounded-lg bg-white p-3">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <span className="text-sm font-medium text-[#0F172A]">
                      {knownName ?? "Producto no disponible"} (x{miss.qty})
                    </span>
                    {!knownName ? (
                      <p className="text-xs text-[#64748B]">ID: {miss.trade_item_id}</p>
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
                        <div className="flex items-center gap-2">
                          <span className="price-pen font-bold">
                            {formatPEN(sub.selling_price_cents)}
                          </span>
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() =>
                              replaceItem(miss.trade_item_id, sub.trade_item_id, sub.canonical_name)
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
        </section>
      ) : null}

      {data && !optimizeQuery.isError ? (
        <AdSlot slotId="basket-post-list" variant="post-list" />
      ) : null}
    </div>
  );
}
