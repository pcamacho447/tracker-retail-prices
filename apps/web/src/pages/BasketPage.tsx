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
    <div className="space-y-3 text-left">
      <div className="relative">
        <Search
          className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--ink-faint)]"
          aria-hidden="true"
        />
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Buscar producto para agregar (ej. arroz, leche, detergente)..."
          aria-label="Buscar producto para agregar a la lista"
          className="min-h-11 w-full rounded-md border border-[var(--hairline-strong)] bg-transparent pl-9 pr-3 text-sm text-[var(--ink)] placeholder:text-[var(--ink-faint)] focus:border-[var(--ink)] focus:outline-none"
        />
      </div>

      {showResults ? (
        searchQuery.isLoading ? (
          <div className="flex items-center gap-2 py-2 text-xs text-[var(--ink-muted)]">
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            Buscando productos...
          </div>
        ) : searchQuery.isError ? (
          <p className="text-xs text-[var(--bad)]">
            No se pudo buscar productos. Intenta nuevamente.
          </p>
        ) : results.length === 0 ? (
          <p className="text-xs text-[var(--ink-muted)]">
            No encontramos productos para &ldquo;{debouncedQuery}&rdquo;.
          </p>
        ) : (
          <ul className="divide-y divide-[var(--hairline)]">
            {results.map((item) => (
              <li
                key={item.trade_item_id}
                className="flex flex-wrap items-center justify-between gap-2 py-2.5"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-[var(--ink)]">
                    {item.canonical_name}
                  </p>
                  <p className="text-xs text-[var(--ink-muted)]">
                    <span className="tabular-nums">{item.n_retailers}</span>{" "}
                    {item.n_retailers === 1 ? "tienda" : "tiendas"} · desde{" "}
                    <span className="price-num font-semibold tabular-nums text-[var(--ink)]">
                      {formatPEN(item.min_effective_cents)}
                    </span>
                  </p>
                </div>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => addItem(item.trade_item_id, 1, item.canonical_name)}
                  className="min-h-10 shrink-0"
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
        if (isCurrent()) setLoadingPresetId(null);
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
      <div className="space-y-8">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[var(--ink)]">
            Tu lista está vacía
          </h1>
          <p className="mt-2 text-sm text-[var(--ink-muted)]">
            Busca productos o carga una canasta prearmada en 1 clic para comparar el costo total en
            PlazaVea, Metro, Wong y Tottus.
          </p>
        </div>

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

  const bestSingle = data?.single_store_ranking[0];

  const groupedByRetailer = new Map<string, LineBreakdown[]>();
  for (const line of data?.per_item_breakdown ?? []) {
    const list = groupedByRetailer.get(line.retailer) ?? [];
    list.push(line);
    groupedByRetailer.set(line.retailer, list);
  }

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-3 border-b border-[var(--hairline)] pb-5">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[var(--ink)]">
            Mi Lista Inteligente
          </h1>
          <p className="mt-1 text-sm text-[var(--ink-muted)]">
            Cálculo exacto sin acumulación de tarjetas ni promos.
          </p>
        </div>

        {optimizeQuery.isPlaceholderData ? (
          <span className="text-xs font-medium text-[var(--ink-muted)]">
            Actualizando precios...
          </span>
        ) : null}
      </header>

      <div className="grid grid-cols-1 gap-10 lg:grid-cols-[1fr_360px] lg:items-start">
        <div className="min-w-0 space-y-6">
          <QuickAddSearch />

          <section
            aria-label="Preferencias de optimización"
            className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--hairline)] py-4"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]">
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
                  className={`min-h-9 cursor-pointer rounded-md border px-3 text-xs font-medium transition-colors ${
                    cards[key]
                      ? "border-[var(--ink)] bg-[var(--ink)] text-[var(--canvas)]"
                      : "border-[var(--hairline-strong)] bg-transparent text-[var(--ink)] hover:bg-[var(--surface-subtle)]"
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

          {Array.from(groupedByRetailer.entries()).map(([retailer, lines]) => (
            <section key={retailer} className="space-y-1">
              <div className="flex items-center justify-between border-b border-[var(--hairline-strong)] pb-2">
                <RetailerBadge retailer={retailer as keyof typeof RETAILER_META} />
                <span className="price-num text-sm font-semibold tabular-nums text-[var(--ink)]">
                  {formatPEN(lines.reduce((acc, l) => acc + l.line_total_cents, 0))}
                </span>
              </div>

              <div className="divide-y divide-[var(--hairline)]">
                {lines.map((line) => (
                  <div key={line.trade_item_id} className="space-y-2 py-3.5">
                    <div className="flex flex-wrap items-start justify-between gap-3">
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

                      <div className="flex items-center gap-1.5">
                        <Button
                          size="icon"
                          variant="secondary"
                          aria-label={`Disminuir ${line.canonical_name}`}
                          onClick={() => setQty(line.trade_item_id, line.qty - 1)}
                        >
                          <Minus className="h-4 w-4" aria-hidden="true" />
                        </Button>
                        <span className="price-num min-w-6 text-center text-sm font-semibold tabular-nums text-[var(--ink)]">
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
                          <Trash2 className="h-4 w-4" aria-hidden="true" />
                        </Button>
                      </div>

                      <div className="text-right">
                        <p className="price-num text-base font-semibold tabular-nums text-[var(--ink)]">
                          {formatPEN(line.line_total_cents)}
                        </p>
                        <p className="price-num text-xs tabular-nums text-[var(--ink-muted)]">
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
                        className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-medium text-[var(--good)] underline-offset-4 hover:underline"
                      >
                        <Sparkles className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                        {line.next_tier_hint.kind === "promo_tier" ? (
                          <span className="price-num tabular-nums">
                            Agrega +{line.next_tier_hint.add_qty} para llevar{" "}
                            {line.next_tier_hint.target_qty} y ahorrar{" "}
                            {formatPEN(line.next_tier_hint.potential_savings_cents)}
                          </span>
                        ) : (
                          <span className="price-num tabular-nums">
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
          {data ? (
            <>
              <div className="divide-y divide-[var(--hairline)] border-y border-[var(--hairline)]">
                <div className="space-y-2 py-4">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                      Split óptimo ({data.best_split.stores.length}{" "}
                      {data.best_split.stores.length === 1 ? "tienda" : "tiendas"})
                    </p>
                    {data.savings_vs_best_single_cents > 0 ? (
                      <span className="price-num text-xs font-medium tabular-nums text-[var(--good)]">
                        Ahorras {formatPEN(data.savings_vs_best_single_cents)}
                      </span>
                    ) : null}
                  </div>
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <div className="flex flex-wrap gap-1.5">
                      {data.best_split.stores.map((r) => (
                        <RetailerBadge key={r} retailer={r} />
                      ))}
                    </div>
                    <p className="price-num text-2xl font-semibold tabular-nums text-[var(--ink)]">
                      {formatPEN(data.best_split.total_cents)}
                    </p>
                  </div>
                </div>

                <div className="space-y-2 py-4">
                  <p className="text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                    Mejor tienda única
                  </p>
                  {bestSingle ? (
                    <div className="flex items-baseline justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <RetailerBadge retailer={bestSingle.retailer} />
                        <span className="text-xs tabular-nums text-[var(--ink-muted)]">
                          {bestSingle.covered_items}/
                          {bestSingle.covered_items + bestSingle.missing_items_count} productos
                        </span>
                      </div>
                      <p className="price-num text-xl font-semibold tabular-nums text-[var(--ink)]">
                        {formatPEN(bestSingle.total_cents)}
                      </p>
                    </div>
                  ) : null}
                </div>
              </div>

              {data.single_store_ranking.length > 1 ? (
                <section aria-label="Comparación en una sola tienda" className="space-y-3">
                  <h2 className="text-xs font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                    Comparación en una sola tienda
                  </h2>
                  <div className="divide-y divide-[var(--hairline)] border-y border-[var(--hairline)]">
                    {data.single_store_ranking.map((store) => {
                      const isCheapest = bestSingle?.retailer === store.retailer;
                      const diffCents = bestSingle
                        ? store.total_cents - bestSingle.total_cents
                        : 0;
                      return (
                        <div
                          key={store.retailer}
                          className="flex items-center justify-between gap-2 py-2.5"
                        >
                          <div className="min-w-0 space-y-0.5">
                            <RetailerBadge retailer={store.retailer} />
                            <p className="text-xs tabular-nums text-[var(--ink-muted)]">
                              {store.covered_items}/
                              {store.covered_items + store.missing_items_count} productos
                            </p>
                          </div>
                          <div className="text-right">
                            <p className="price-num text-sm font-semibold tabular-nums text-[var(--ink)]">
                              {formatPEN(store.total_cents)}
                            </p>
                            {isCheapest ? (
                              <p className="text-xs font-medium text-[var(--good)]">Más barata</p>
                            ) : diffCents > 0 ? (
                              <p className="price-num text-xs tabular-nums text-[var(--ink-muted)]">
                                +{formatPEN(diffCents)}
                              </p>
                            ) : !store.complete ? (
                              <p className="text-xs font-medium text-[var(--bad)]">Incompleta</p>
                            ) : null}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </section>
              ) : null}
            </>
          ) : null}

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
