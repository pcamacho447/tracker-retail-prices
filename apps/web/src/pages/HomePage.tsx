import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { Search, SlidersHorizontal, TrendingDown, X } from "lucide-react";
import { useEffect, useState } from "react";

import { fetchDeals, fetchMeta, fetchSearch, type Retailer } from "@/api/client";
import { AdSlot } from "@/components/AdSlot";
import { CategoryStrip } from "@/components/CategoryStrip";
import { ProductCard } from "@/components/ProductCard";
import { ProductImage } from "@/components/ProductImage";
import { RetailerBadge } from "@/components/RetailerBadge";
import { Button } from "@/components/ui/button";
import { FilterDrawer } from "@/components/ui/drawer";
import { ALL_RETAILERS, formatDropPct, formatPEN, RETAILER_META } from "@/lib/format";
import { useDocumentMeta } from "@/lib/seo";
import type { HomeSearchParams } from "@/router";
import { useBasketStore } from "@/store/basketStore";

const QUICK_SUGGESTIONS = ["palta", "arroz", "leche", "aceite"];

export function HomePage() {
  const search = useSearch({ from: "/" });
  const navigate = useNavigate({ from: "/" });
  const [inputVal, setInputVal] = useState(search.q ?? "");
  const [drawerOpen, setDrawerOpen] = useState(false);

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
        page_size: 24,
      }),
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
    !search.q &&
    activeFilterCount === 0 &&
    search.page === 1 &&
    search.sort === "relevance";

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
    <div className="space-y-8">
      <section className="pt-2">
        <div className="max-w-2xl">
          <h1 className="text-2xl sm:text-4xl font-semibold tracking-tight text-[var(--ink)] max-w-2xl">
            Compara precios reales en supermercados del Perú
          </h1>
          <p className="mt-2 text-sm text-[var(--ink-muted)]">
            PlazaVea, Metro, Wong y Tottus en un solo lugar. Detecta descuentos reales vs mediana de 30 días y optimiza tu lista.
          </p>
          {metaQuery.data ? (
            <p className="mt-2.5 text-xs font-medium text-[var(--ink-muted)] price-num tabular-nums">
              4 supermercados · {metaQuery.data.trade_items.toLocaleString("es-PE")} productos ·{" "}
              {metaQuery.data.comparable_2plus.toLocaleString("es-PE")} comparables
            </p>
          ) : null}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            updateSearch({ q: inputVal.trim() || undefined });
          }}
          className="mt-6 flex max-w-2xl flex-col gap-2 sm:flex-row"
        >
          <div className="relative flex-1">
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
              className="min-h-11 w-full rounded-md border border-[var(--hairline-strong)] bg-transparent pl-10 pr-10 text-sm text-[var(--ink)] placeholder:text-[var(--ink-faint)] focus:border-[var(--ink)] focus:outline-none"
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
              className="flex flex-col gap-3 border-t border-[var(--hairline)] pt-8 sm:flex-row sm:items-center sm:justify-between"
            >
              <p className="text-sm font-semibold text-[var(--ink)]">
                ¿Compras de la semana? Prueba una canasta lista en 1 clic
              </p>
              <div className="flex flex-wrap gap-2">
                {(
                  [
                    ["canasta-basica", "Canasta Básica INEI"],
                    ["desayuno", "Desayuno"],
                    ["limpieza", "Limpieza"],
                    ["bebe", "Bebé"],
                  ] as const
                ).map(([id, label]) => (
                  <Link
                    key={id}
                    to="/lista"
                    search={{ preset: id }}
                    className="inline-flex min-h-10 items-center rounded-md border border-[var(--hairline-strong)] bg-transparent px-3 text-xs sm:text-sm font-medium text-[var(--ink)] transition-colors hover:border-[var(--ink)] hover:bg-[var(--surface-subtle)]"
                  >
                    {label}
                  </Link>
                ))}
              </div>
            </section>
          </>
        ) : null}

        {searchQuery.data && searchQuery.data.items.length >= 3 && !searchQuery.isError ? (
          <AdSlot slotId="home-in-feed" variant="in-feed" />
        ) : null}

        <section className="space-y-6 border-t border-[var(--hairline)] pt-10">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--hairline)] pb-3">
            <div className="flex items-center gap-3">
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
              <p className="text-sm text-[var(--ink-muted)] price-num tabular-nums">
                {searchQuery.data
                  ? `${searchQuery.data.total.toLocaleString("es-PE")} productos`
                  : "Cargando catálogo..."}
              </p>
            </div>

            <div className="flex items-center gap-2">
              <label htmlFor="sort-select" className="text-xs font-medium text-[var(--ink-muted)]">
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
                className="min-h-9 rounded-md border border-[var(--hairline-strong)] bg-transparent px-2.5 text-sm text-[var(--ink)] focus:border-[var(--ink)] focus:outline-none"
              >
                <option value="relevance">Relevancia</option>
                <option value="price_asc">Menor precio</option>
                <option value="spread_desc">Mayor diferencia</option>
                <option value="drop_desc">Mayor bajada 30d</option>
              </select>
            </div>
          </div>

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

          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-x-5 gap-y-10">
            {(searchQuery.data?.items ?? []).map((item) => (
              <ProductCard
                key={item.trade_item_id}
                item={item}
                qtyInList={itemsInBasket[item.trade_item_id]?.qty ?? 0}
                onAdd={addItem}
                onSetQty={setQty}
              />
            ))}
          </div>

          {searchQuery.data && searchQuery.data.total > 24 ? (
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
                disabled={search.page * 24 >= searchQuery.data.total}
                onClick={() => updateSearch({ page: search.page + 1 })}
              >
                Siguiente
              </Button>
            </div>
          ) : null}
        </section>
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
