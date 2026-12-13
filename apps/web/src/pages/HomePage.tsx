import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { Search, SlidersHorizontal, TrendingDown, X } from "lucide-react";
import { useEffect, useState } from "react";

import { fetchDeals, fetchMeta, fetchSearch, type Retailer } from "@/api/client";
import { AdSlot } from "@/components/AdSlot";
import { CategoryStrip } from "@/components/CategoryStrip";
import { CatalogFilterButton, PantryStrip, usePantryCatalog } from "@/components/PantryStrip";
import { CatalogLayoutToggle, ProductCard, type CatalogLayout } from "@/components/ProductCard";
import { ProductImage } from "@/components/ProductImage";
import { RetailerBadge } from "@/components/RetailerBadge";
import { Button } from "@/components/ui/button";
import { FilterDrawer } from "@/components/ui/drawer";
import { ALL_RETAILERS, formatDropPct, formatPEN, RETAILER_META } from "@/lib/format";
import { PRESET_BASKETS } from "@/lib/presetBaskets";
import { useDocumentMeta } from "@/lib/seo";
import type { HomeSearchParams } from "@/router";
import { useBasketStore } from "@/store/basketStore";

const QUICK_SUGGESTIONS = ["palta", "arroz", "leche", "aceite"];
const PAGE_SIZE = 24;

export function HomePage() {
  const search = useSearch({ from: "/" });
  const navigate = useNavigate({ from: "/" });
  const [inputVal, setInputVal] = useState(search.q ?? "");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [layout, setLayout] = useState<CatalogLayout>("grid");
  const [showPantry, setShowPantry] = useState(false);
  const pantry = usePantryCatalog(showPantry, search);

  const itemsInBasket = useBasketStore((s) => s.items);
  const addItem = useBasketStore((s) => s.addItem);
  const setQty = useBasketStore((s) => s.setQty);

  useEffect(() => {
    setInputVal(search.q ?? "");
  }, [search.q]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const trimmed = inputVal.trim();
      const current = (search.q ?? "").trim();
      if (trimmed !== current) {
        void navigate({
          search: (prev: HomeSearchParams) => ({
            ...prev,
            q: trimmed || undefined,
            page: 1,
          }),
          replace: true,
        });
      }
    }, 250);
    return () => window.clearTimeout(timer);
  }, [inputVal, navigate, search.q]);

  const metaQuery = useQuery({
    queryKey: ["meta"],
    queryFn: fetchMeta,
    staleTime: 5 * 60_000,
  });

  const searchQuery = useQuery({
    queryKey: ["search", search],
    queryFn: () =>
      fetchSearch({
        q: search.q ?? "",
        department: search.department,
        retailer: search.retailer,
        only_comparable: search.only_comparable,
        has_card: search.has_card,
        has_promo: search.has_promo,
        has_real_drop: search.has_real_drop,
        sort: search.sort,
        page: search.page,
        page_size: PAGE_SIZE,
      }),
    enabled: !showPantry,
  });

  const dealsQuery = useQuery({
    queryKey: ["deals", search.department, search.retailer],
    queryFn: () =>
      fetchDeals({
        department: search.department,
        retailer: search.retailer,
        min_drop_pct: 5,
        only_fmcg: true,
        page: 1,
        page_size: 12,
      }),
  });

  const updateSearch = (patch: Partial<HomeSearchParams>) => {
    void navigate({
      search: (prev: HomeSearchParams) => ({
        ...prev,
        ...patch,
        page: patch.page ?? 1,
      }),
    });
  };

  const activeDepartmentLabel = search.department
    ? (metaQuery.data?.departments.find((d) => d.slug === search.department)?.label ??
      search.department)
    : undefined;

  const trimmedQuery = (search.q ?? "").trim();
  const seoTitle = trimmedQuery
    ? `Resultados para "${trimmedQuery}" en supermercados`
    : activeDepartmentLabel
      ? `Precios de ${activeDepartmentLabel} en supermercados`
      : "Comparador de Supermercados en Perú";
  const seoDescription = trimmedQuery
    ? `Compara precios de ${trimmedQuery} en PlazaVea, Metro, Wong y Tottus en Perú.`
    : activeDepartmentLabel
      ? `Compara precios de ${activeDepartmentLabel} en PlazaVea, Metro, Wong y Tottus en Perú.`
      : "Compara precios reales en PlazaVea, Metro, Wong y Tottus en Perú. Detecta descuentos reales frente a la mediana de 30 días y optimiza tu lista de compras.";

  useDocumentMeta({
    title: seoTitle,
    description: seoDescription,
    canonicalPath: "/",
  });

  const activeFilterCount = [
    search.department,
    search.retailer,
    search.only_comparable ? "1" : undefined,
    search.has_card ? "1" : undefined,
    search.has_promo ? "1" : undefined,
    search.has_real_drop ? "1" : undefined,
  ].filter(Boolean).length;

  const isDiscoveryMode =
    !showPantry &&
    !search.q &&
    activeFilterCount === 0 &&
    search.page === 1 &&
    search.sort === "relevance";
  const catalogCount = showPantry ? pantry.items.length : searchQuery.data?.total;
  const catalogPending = showPantry ? pantry.loading : searchQuery.isLoading;
  const pageItems = showPantry
    ? pantry.items.slice((search.page - 1) * PAGE_SIZE, search.page * PAGE_SIZE)
    : searchQuery.data?.items ?? [];

  const filterContent = (
    <div className="space-y-6">
      <div>
        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
          Supermercado
        </h3>
        <div className="flex flex-wrap gap-1.5">
          {ALL_RETAILERS.map((ret) => {
            const active = search.retailer === ret;
            return (
              <button
                key={ret}
                type="button"
                onClick={() =>
                  updateSearch({ retailer: active ? undefined : ret })
                }
                className={`min-h-9 rounded-md border px-2.5 text-xs font-medium cursor-pointer transition-colors ${
                  active
                    ? "border-[var(--ink)] bg-[var(--ink)] text-[var(--canvas)]"
                    : "border-[var(--hairline-strong)] bg-transparent text-[var(--ink)] hover:bg-[var(--surface-subtle)]"
                }`}
              >
                {RETAILER_META[ret].label}
              </button>
            );
          })}
        </div>
      </div>

      <div>
        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
          Opciones
        </h3>
        <div className="space-y-2.5 text-sm">
          {(
            [
              ["only_comparable", "Solo comparables (2+ tiendas)"],
              ["has_card", "Con precio tarjeta"],
              ["has_promo", "Con promoción multi-unidad"],
              ["has_real_drop", "Solo bajadas reales 30d"],
            ] as const
          ).map(([key, label]) => {
            const checked = Boolean(search[key]);
            return (
              <label key={key} className="flex cursor-pointer items-center gap-2.5">
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={(e) => updateSearch({ [key]: e.target.checked })}
                  className="h-4 w-4 rounded-sm border-[var(--hairline-strong)] accent-[#141413]"
                />
                <span className="text-[var(--ink)]">{label}</span>
              </label>
            );
          })}
        </div>
      </div>

      <div>
        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
          Departamentos
        </h3>
        <div className="space-y-1">
          {(metaQuery.data?.departments ?? []).map((dept) => {
            const active = search.department === dept.slug;
            return (
              <button
                key={dept.slug}
                type="button"
                onClick={() =>
                  updateSearch({ department: active ? undefined : dept.slug })
                }
                className={`flex w-full items-center justify-between rounded-md px-2.5 py-1.5 text-left text-sm cursor-pointer transition-colors ${
                  active
                    ? "bg-[var(--ink)] font-medium text-[var(--canvas)]"
                    : "text-[var(--ink)] hover:bg-[var(--surface-subtle)]"
                }`}
              >
                <span className="truncate">{dept.label}</span>
                <span
                  className={`ml-2 text-xs price-num tabular-nums ${
                    active ? "text-[var(--canvas)]/80" : "text-[var(--ink-muted)]"
                  }`}
                >
                  {dept.count}
                </span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );

  return (
    <div className="space-y-5 sm:space-y-10">
      <section className="border-b border-[var(--hairline)] pb-5 pt-1 sm:pb-8 sm:pt-2">
        <div className="max-w-3xl space-y-3">
          {metaQuery.data ? (
            <p className="font-mono-num text-xs font-medium uppercase tracking-wide text-[var(--ink-muted)]">
              4 supermercados · {metaQuery.data.trade_items.toLocaleString("es-PE")} productos ·{" "}
              {metaQuery.data.comparable_2plus.toLocaleString("es-PE")} comparables
            </p>
          ) : null}
          <h1 className="max-w-3xl text-3xl font-extrabold leading-[1.05] text-[var(--ink)] sm:text-5xl">
            Compara precios reales. Paga menos por la misma canasta.
          </h1>
          <p className="max-w-2xl text-sm text-[var(--ink-muted)] sm:text-base">
            Compara PlazaVea, Metro, Wong y Tottus frente a su mediana de 30 días y encuentra bajadas reales para tu lista de compras.
          </p>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            updateSearch({ q: inputVal.trim() || undefined });
          }}
          className="mt-4 flex max-w-2xl gap-2 sm:mt-5"
        >
          <div className="relative min-w-0 flex-1">
            <Search
              className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--ink-faint)]"
              aria-hidden="true"
            />
            <input
              type="search"
              aria-label="Buscar productos"
              value={inputVal}
              onChange={(e) => setInputVal(e.target.value)}
              placeholder="Busca arroz, leche, palta, aceite..."
              className="min-h-[46px] w-full rounded-sm border border-[var(--hairline-strong)] bg-[var(--surface-elevated)] pl-10 pr-10 text-sm text-[var(--ink)] placeholder:text-[var(--ink-muted)] focus:border-[var(--ink)] focus:outline-none"
            />
            {inputVal ? (
              <button
                type="button"
                aria-label="Limpiar búsqueda"
                onClick={() => {
                  setInputVal("");
                  updateSearch({ q: undefined });
                }}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded-md p-1.5 text-[var(--ink-muted)] hover:bg-[var(--surface-subtle)] hover:text-[var(--ink)] cursor-pointer"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            ) : null}
          </div>
          <Button type="submit" variant="primary">
            Buscar
          </Button>
        </form>

        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
          <span className="text-[var(--ink-muted)]">Búsquedas rápidas:</span>
          {QUICK_SUGGESTIONS.map((term) => (
            <button
              key={term}
              type="button"
              onClick={() => {
                setInputVal(term);
                updateSearch({ q: term });
              }}
              className="font-medium text-[var(--ink)] underline-offset-4 hover:underline cursor-pointer"
            >
              {term}
            </button>
          ))}
        </div>
      </section>

      <CategoryStrip
        departments={metaQuery.data?.departments ?? []}
        activeSlug={search.department}
        onSelect={(slug) => updateSearch({ department: slug })}
      />

      <div className="space-y-8">
        <section aria-label="Catálogo de productos" className="space-y-4 sm:space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-2 border-y border-[var(--hairline)] py-2 sm:gap-3 sm:py-3">
            <div role="group" aria-label="Supermercado" className="flex max-w-full items-center gap-1.5 overflow-x-auto sm:flex-wrap">
              <CatalogFilterButton pressed={!search.retailer} onClick={() => updateSearch({ retailer: undefined })}>
                Todas
              </CatalogFilterButton>
              {ALL_RETAILERS.map((retailer) => (
                <CatalogFilterButton
                  key={retailer}
                  pressed={search.retailer === retailer}
                  onClick={() => updateSearch({ retailer: search.retailer === retailer ? undefined : retailer })}
                >
                  <span className={`size-1.5 rounded-full ${RETAILER_META[retailer].dotClass}`} aria-hidden="true" />
                  {RETAILER_META[retailer].label}
                </CatalogFilterButton>
              ))}
            </div>
            <div className="flex max-w-full items-center gap-1.5 overflow-x-auto sm:flex-wrap">
              <CatalogFilterButton pressed={search.has_real_drop} onClick={() => updateSearch({ has_real_drop: !search.has_real_drop })}>
                Solo bajadas reales 30d
              </CatalogFilterButton>
              <CatalogFilterButton pressed={search.has_card} onClick={() => updateSearch({ has_card: !search.has_card })}>
                Con precio tarjeta
              </CatalogFilterButton>
              <CatalogFilterButton pressed={showPantry} onClick={() => {
                setShowPantry(!showPantry);
                updateSearch({ page: 1 });
              }}>
                Mi Despensa ({pantry.count})
              </CatalogFilterButton>
            </div>
            <div className="flex flex-wrap items-center gap-2 sm:gap-3">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setDrawerOpen(true)}
              >
                <SlidersHorizontal className="h-4 w-4" aria-hidden="true" />
                <span>Filtros</span>
                {activeFilterCount > 0 ? (
                  <span className="rounded-sm bg-[var(--ink)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--canvas)] price-num tabular-nums">
                    {activeFilterCount}
                  </span>
                ) : null}
              </Button>
              <p aria-live="polite" className="sr-only font-mono-num text-xs text-[var(--ink-muted)] sm:not-sr-only">
                {catalogPending ? "Cargando catálogo…" : catalogCount != null ? `${catalogCount.toLocaleString("es-PE")} productos` : ""}
              </p>
            </div>

            <div className="flex items-center gap-2">
              <label htmlFor="sort-select" className="sr-only text-xs font-medium text-[var(--ink-muted)] sm:not-sr-only">
                Ordenar:
              </label>
              <select
                id="sort-select"
                value={search.sort}
                onChange={(e) =>
                  updateSearch({
                    sort: e.target.value as HomeSearchParams["sort"],
                  })
                }
                className="min-h-9 max-w-36 rounded-sm border border-[var(--hairline-strong)] bg-transparent px-1.5 text-xs text-[var(--ink)] focus:border-[var(--ink)] focus:outline-none sm:max-w-none sm:px-2.5 sm:text-sm"
              >
                <option value="relevance">Relevancia</option>
                <option value="price_asc">Menor precio</option>
                <option value="spread_desc">Mayor diferencia</option>
                <option value="drop_desc">Mayor bajada 30d</option>
              </select>
              <CatalogLayoutToggle layout={layout} onChange={setLayout} />
            </div>
          </div>

          {showPantry ? <PantryStrip {...pantry} /> : null}

          {activeFilterCount > 0 ? (
            <div className="flex flex-wrap items-center gap-2">
              {search.retailer ? (
                <button
                  type="button"
                  onClick={() => updateSearch({ retailer: undefined })}
                  className="inline-flex items-center gap-1 rounded-sm border border-[var(--hairline-strong)] px-2 py-0.5 text-xs font-medium text-[var(--ink)] hover:border-[var(--ink)] cursor-pointer"
                >
                  <span>Tienda: {RETAILER_META[search.retailer as Retailer].label}</span>
                  <X className="h-3.5 w-3.5 text-[var(--ink-faint)]" aria-hidden="true" />
                </button>
              ) : null}
              {search.department ? (
                <>
                  <button
                    type="button"
                    onClick={() => updateSearch({ department: undefined })}
                    className="inline-flex items-center gap-1 rounded-sm border border-[var(--hairline-strong)] px-2 py-0.5 text-xs font-medium text-[var(--ink)] hover:border-[var(--ink)] cursor-pointer"
                  >
                    <span>Depto: {activeDepartmentLabel}</span>
                    <X className="h-3.5 w-3.5 text-[var(--ink-faint)]" aria-hidden="true" />
                  </button>
                  {activeDepartmentLabel ? (
                    <Link
                      to="/categoria/$slug"
                      params={{ slug: search.department }}
                      className="inline-flex items-center text-xs font-medium text-[var(--ink)] underline-offset-4 hover:underline"
                    >
                      Ver página de {activeDepartmentLabel} →
                    </Link>
                  ) : null}
                </>
              ) : null}
              {search.only_comparable ? (
                <button
                  type="button"
                  onClick={() => updateSearch({ only_comparable: false })}
                  className="inline-flex items-center gap-1 rounded-sm border border-[var(--hairline-strong)] px-2 py-0.5 text-xs font-medium text-[var(--ink)] hover:border-[var(--ink)] cursor-pointer"
                >
                  <span>2+ tiendas</span>
                  <X className="h-3.5 w-3.5 text-[var(--ink-faint)]" aria-hidden="true" />
                </button>
              ) : null}
              {search.has_card ? (
                <button
                  type="button"
                  onClick={() => updateSearch({ has_card: false })}
                  className="inline-flex items-center gap-1 rounded-sm border border-[var(--hairline-strong)] px-2 py-0.5 text-xs font-medium text-[var(--ink)] hover:border-[var(--ink)] cursor-pointer"
                >
                  <span>Con tarjeta</span>
                  <X className="h-3.5 w-3.5 text-[var(--ink-faint)]" aria-hidden="true" />
                </button>
              ) : null}
              {search.has_promo ? (
                <button
                  type="button"
                  onClick={() => updateSearch({ has_promo: false })}
                  className="inline-flex items-center gap-1 rounded-sm border border-[var(--hairline-strong)] px-2 py-0.5 text-xs font-medium text-[var(--ink)] hover:border-[var(--ink)] cursor-pointer"
                >
                  <span>Con promo</span>
                  <X className="h-3.5 w-3.5 text-[var(--ink-faint)]" aria-hidden="true" />
                </button>
              ) : null}
              {search.has_real_drop ? (
                <button
                  type="button"
                  onClick={() => updateSearch({ has_real_drop: false })}
                  className="inline-flex items-center gap-1 rounded-sm border border-[var(--hairline-strong)] px-2 py-0.5 text-xs font-medium text-[var(--ink)] hover:border-[var(--ink)] cursor-pointer"
                >
                  <span>Bajada real 30d</span>
                  <X className="h-3.5 w-3.5 text-[var(--ink-faint)]" aria-hidden="true" />
                </button>
              ) : null}
            </div>
          ) : null}

          {!catalogPending && !showPantry && searchQuery.isError ? (
            <p className="py-8 text-center text-sm text-[var(--bad)]">No pudimos cargar los productos.</p>
          ) : null}
          {!catalogPending && catalogCount === 0 && (!showPantry || pantry.count > 0) ? (
            <p className="py-8 text-center text-sm text-[var(--ink-muted)]">No hay productos que coincidan con los filtros seleccionados.</p>
          ) : null}
          <div className={layout === "grid"
            ? "grid grid-cols-2 gap-x-4 gap-y-8 md:grid-cols-3 lg:grid-cols-4 lg:gap-x-6 lg:gap-y-10"
            : "divide-y divide-[var(--hairline)] border-y border-[var(--hairline)]"
          }>
            {pageItems.map((item) => (
              <ProductCard
                key={item.trade_item_id}
                item={item}
                layout={layout}
                qtyInList={itemsInBasket[item.trade_item_id]?.qty ?? 0}
                onAdd={addItem}
                onSetQty={setQty}
              />
            ))}
          </div>

          {catalogCount != null && catalogCount > PAGE_SIZE ? (
            <div className="flex items-center justify-center gap-3 pt-4">
              <Button
                variant="secondary"
                size="sm"
                disabled={search.page <= 1}
                onClick={() => updateSearch({ page: search.page - 1 })}
              >
                Anterior
              </Button>
              <span className="text-sm text-[var(--ink-muted)] price-num tabular-nums">
                Página {search.page}
              </span>
              <Button
                variant="secondary"
                size="sm"
                disabled={search.page * PAGE_SIZE >= catalogCount}
                onClick={() => updateSearch({ page: search.page + 1 })}
              >
                Siguiente
              </Button>
            </div>
          ) : null}
        </section>

        {isDiscoveryMode ? (
          <>
            <section
              aria-label="Bajadas reales de hoy"
              className="space-y-6 border-t border-[var(--hairline)] pt-10"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <TrendingDown className="h-5 w-5 text-[var(--good)]" aria-hidden="true" />
                  <h2 className="text-lg font-semibold tracking-tight text-[var(--ink)]">
                    Bajadas reales de hoy
                  </h2>
                </div>
                <Link
                  to="/ofertas"
                  className="inline-flex min-h-9 items-center text-sm font-medium text-[var(--ink)] underline-offset-4 hover:underline"
                >
                  Ver todas las bajadas →
                </Link>
              </div>
              <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-x-5 gap-y-10">
                {(dealsQuery.data?.items ?? []).slice(0, 8).map((deal) => (
                  <article
                    key={`${deal.trade_item_id}-${deal.retailer}`}
                    className="flex flex-col justify-between"
                  >
                    <div>
                      <ProductImage
                        src={deal.image_thumb_url}
                        departmentSlug={deal.department_slug}
                        alt={deal.canonical_name}
                        className="aspect-square w-full"
                      />
                      <div className="mt-3">
                        <RetailerBadge retailer={deal.retailer} />
                        <Link
                          to="/producto/$tradeItemId"
                          params={{ tradeItemId: deal.trade_item_id }}
                          className="mt-1 block line-clamp-2 min-h-[2.5rem] text-sm font-medium leading-snug text-[var(--ink)] hover:underline underline-offset-4"
                        >
                          {deal.canonical_name}
                        </Link>
                      </div>
                    </div>

                    <div className="mt-3">
                      <div className="flex items-baseline gap-2">
                        <p className="price-num tabular-nums text-[18px] font-semibold leading-tight text-[var(--ink)]">
                          {formatPEN(deal.selling_price_cents)}
                        </p>
                        <span className="price-num tabular-nums text-xs font-semibold text-[var(--good)]">
                          {formatDropPct(deal.drop_vs_median_pct)}
                        </span>
                      </div>
                      <span className="mt-0.5 block text-xs text-[var(--ink-muted)] price-num tabular-nums">
                        Mediana 30d:{" "}
                        <span className="line-through">
                          {formatPEN(deal.ref_price_cents ?? deal.median_30d_cents)}
                        </span>{" "}
                        ({deal.n_obs_30d}d)
                      </span>
                      <Button
                        size="sm"
                        variant="secondary"
                        className="mt-2.5 w-full"
                        onClick={() => addItem(deal.trade_item_id, 1, deal.canonical_name)}
                      >
                        + Lista
                      </Button>
                    </div>
                  </article>
                ))}
              </div>
            </section>

            <section
              aria-label="Canastas listas en 1 clic"
              className="space-y-5 border-t border-[var(--hairline)] pt-8"
            >
              <h2 className="text-xl font-extrabold text-[var(--ink)] sm:text-2xl">
                ¿Compras de la semana? Prueba una canasta lista en 1 clic
              </h2>
              <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
                {PRESET_BASKETS.map((preset) => (
                  <article key={preset.id} className="space-y-2 border-t border-[var(--hairline)] pt-3">
                    <h3 className="text-base font-bold text-[var(--ink)]">{preset.title}</h3>
                    <p className="text-xs text-[var(--ink-muted)]">{preset.subtitle}</p>
                    <Link
                      to="/lista"
                      search={{ preset: preset.id }}
                      className="inline-flex min-h-10 w-full items-center justify-center rounded-sm border border-[var(--hairline-strong)] px-3 text-sm font-semibold text-[var(--ink)] transition-colors hover:border-[var(--ink)] hover:bg-[var(--ink)] hover:text-[var(--canvas)]"
                    >
                      <span>Cargar y comparar <span aria-hidden="true">→</span></span>
                      <span className="sr-only">{preset.title}</span>
                    </Link>
                  </article>
                ))}
              </div>
            </section>
          </>
        ) : null}

        {!showPantry && searchQuery.data && searchQuery.data.items.length >= 3 && !searchQuery.isError ? (
          <AdSlot slotId="home-in-feed" variant="in-feed" />
        ) : null}
      </div>

      <FilterDrawer
        open={drawerOpen}
        onOpenChange={setDrawerOpen}
        title="Filtrar productos"
      >
        {filterContent}
      </FilterDrawer>
    </div>
  );
}
