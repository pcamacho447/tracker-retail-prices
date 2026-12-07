import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { Plus, Search, SlidersHorizontal, TrendingDown, X } from "lucide-react";
import { useEffect, useState } from "react";

import { fetchDeals, fetchMeta, fetchSearch, type Retailer } from "@/api/client";
import { ProductImage } from "@/components/ProductImage";
import { RetailerBadge } from "@/components/RetailerBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FilterDrawer } from "@/components/ui/drawer";
import { ALL_RETAILERS, formatDropPct, formatPEN, RETAILER_META } from "@/lib/format";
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

  const activeFilterCount = [
    search.department,
    search.retailer,
    search.only_comparable ? "1" : undefined,
    search.has_card ? "1" : undefined,
    search.has_promo ? "1" : undefined,
    search.has_real_drop ? "1" : undefined,
  ].filter(Boolean).length;

  const filterContent = (
    <div className="space-y-5">
      <div>
        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-[#475569]">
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
                className={`min-h-9 rounded-lg border px-2.5 text-xs font-medium cursor-pointer ${
                  active
                    ? "border-[#0F766E] bg-[#0F766E] text-white"
                    : "border-slate-300 bg-white text-[#0F172A] hover:bg-slate-50"
                }`}
              >
                {RETAILER_META[ret].label}
              </button>
            );
          })}
        </div>
      </div>

      <div>
        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-[#475569]">
          Opciones
        </h3>
        <div className="space-y-2 text-sm">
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
                  className="h-4 w-4 rounded border-slate-300 accent-[#0F766E]"
                />
                <span className="text-[#0F172A]">{label}</span>
              </label>
            );
          })}
        </div>
      </div>

      <div>
        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-[#475569]">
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
                className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-sm cursor-pointer ${
                  active
                    ? "bg-[#0F766E] font-medium text-white"
                    : "text-[#0F172A] hover:bg-slate-100"
                }`}
              >
                <span className="truncate">{dept.label}</span>
                <span
                  className={`ml-2 text-xs tabular-nums ${
                    active ? "text-white/90" : "text-[#475569]"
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
      <section className="rounded-2xl border border-slate-200 bg-white p-4 sm:p-6">
        <div className="max-w-2xl">
          <h1 className="text-2xl font-bold tracking-tight text-[#0F172A] sm:text-3xl">
            Compara precios reales en supermercados del Perú
          </h1>
          <p className="mt-1.5 text-sm text-[#475569]">
            PlazaVea, Metro, Wong y Tottus en un solo lugar. Detecta descuentos reales vs mediana de 30 días y optimiza tu lista.
          </p>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            updateSearch({ q: inputVal.trim() || undefined });
          }}
          className="mt-4 flex flex-col gap-2 sm:flex-row"
        >
          <div className="relative flex-1">
            <Search
              className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#475569]"
              aria-hidden="true"
            />
            <input
              type="search"
              aria-label="Buscar productos"
              value={inputVal}
              onChange={(e) => setInputVal(e.target.value)}
              placeholder="Busca arroz, leche, palta, aceite..."
              className="min-h-11 w-full rounded-lg border border-slate-300 bg-white pl-10 pr-10 text-sm text-[#0F172A] placeholder:text-[#475569]"
            />
            {inputVal ? (
              <button
                type="button"
                aria-label="Limpiar búsqueda"
                onClick={() => {
                  setInputVal("");
                  updateSearch({ q: undefined });
                }}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1.5 text-[#475569] hover:bg-slate-100 cursor-pointer"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            ) : null}
          </div>
          <Button type="submit">Buscar</Button>
        </form>

        <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
          <span className="text-[#475569]">Búsquedas rápidas:</span>
          {QUICK_SUGGESTIONS.map((term) => (
            <button
              key={term}
              type="button"
              onClick={() => {
                setInputVal(term);
                updateSearch({ q: term });
              }}
              className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 font-medium text-[#0F172A] hover:bg-slate-100 cursor-pointer"
            >
              {term}
            </button>
          ))}
        </div>
      </section>

      <div className="flex items-start gap-6">
        <aside className="hidden w-64 shrink-0 rounded-xl border border-slate-200 bg-white p-4 md:block">
          {filterContent}
        </aside>

        <div className="min-w-0 flex-1 space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                className="md:hidden"
                onClick={() => setDrawerOpen(true)}
              >
                <SlidersHorizontal className="h-4 w-4" aria-hidden="true" />
                <span>Filtros</span>
                {activeFilterCount > 0 ? (
                  <span className="rounded-full bg-[#0F766E] px-1.5 text-xs text-white">
                    {activeFilterCount}
                  </span>
                ) : null}
              </Button>
              <p className="text-sm text-[#475569] tabular-nums">
                {searchQuery.data
                  ? `${searchQuery.data.total.toLocaleString("es-PE")} productos`
                  : "Cargando catálogo..."}
              </p>
            </div>

            <div className="flex items-center gap-2">
              <label htmlFor="sort-select" className="text-xs font-medium text-[#475569]">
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
                className="min-h-9 rounded-lg border border-slate-300 bg-white px-2.5 text-sm text-[#0F172A]"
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
                  className="inline-flex items-center gap-1 rounded-full bg-slate-200 px-3 py-1 text-xs font-medium text-[#0F172A] cursor-pointer"
                >
                  <span>Tienda: {RETAILER_META[search.retailer as Retailer].label}</span>
                  <X className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              ) : null}
              {search.department ? (
                <button
                  type="button"
                  onClick={() => updateSearch({ department: undefined })}
                  className="inline-flex items-center gap-1 rounded-full bg-slate-200 px-3 py-1 text-xs font-medium text-[#0F172A] cursor-pointer"
                >
                  <span>Depto: {search.department}</span>
                  <X className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              ) : null}
              {search.only_comparable ? (
                <button
                  type="button"
                  onClick={() => updateSearch({ only_comparable: false })}
                  className="inline-flex items-center gap-1 rounded-full bg-slate-200 px-3 py-1 text-xs font-medium text-[#0F172A] cursor-pointer"
                >
                  <span>2+ tiendas</span>
                  <X className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              ) : null}
              {search.has_card ? (
                <button
                  type="button"
                  onClick={() => updateSearch({ has_card: false })}
                  className="inline-flex items-center gap-1 rounded-full bg-slate-200 px-3 py-1 text-xs font-medium text-[#0F172A] cursor-pointer"
                >
                  <span>Con tarjeta</span>
                  <X className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              ) : null}
              {search.has_promo ? (
                <button
                  type="button"
                  onClick={() => updateSearch({ has_promo: false })}
                  className="inline-flex items-center gap-1 rounded-full bg-slate-200 px-3 py-1 text-xs font-medium text-[#0F172A] cursor-pointer"
                >
                  <span>Con promo</span>
                  <X className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              ) : null}
              {search.has_real_drop ? (
                <button
                  type="button"
                  onClick={() => updateSearch({ has_real_drop: false })}
                  className="inline-flex items-center gap-1 rounded-full bg-slate-200 px-3 py-1 text-xs font-medium text-[#0F172A] cursor-pointer"
                >
                  <span>Bajada real 30d</span>
                  <X className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              ) : null}
            </div>
          ) : null}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {(searchQuery.data?.items ?? []).map((item) => {
              const inListQty = itemsInBasket[item.trade_item_id]?.qty ?? 0;
              return (
                <article
                  key={item.trade_item_id}
                  className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-3.5"
                >
                  <div>
                    <Link
                      to="/producto/$tradeItemId"
                      params={{ tradeItemId: item.trade_item_id }}
                      className="block"
                    >
                      <ProductImage
                        src={item.image_thumb_url}
                        fallbackUrls={item.fallback_image_urls}
                        departmentSlug={item.department_slug}
                        alt={item.canonical_name}
                        className="mb-3 border border-slate-100"
                      />
                      <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
                        <Badge className="bg-slate-100 text-[#0F172A]">
                          {item.n_retailers} {item.n_retailers === 1 ? "tienda" : "tiendas"}
                        </Badge>
                        {item.has_real_drop && item.best_drop_pct != null ? (
                          <Badge className="bg-[#DCFCE7] text-[#15803D]">
                            {formatDropPct(item.best_drop_pct)}
                          </Badge>
                        ) : null}
                      </div>
                      <h2 className="line-clamp-2 text-sm font-semibold text-[#0F172A] hover:text-[#0F766E]">
                        {item.canonical_name}
                      </h2>
                    </Link>
                    {item.brand ? (
                      <p className="mt-0.5 text-xs text-[#475569]">{item.brand}</p>
                    ) : null}
                  </div>

                  <div className="mt-3 flex items-end justify-between gap-2 border-t border-slate-100 pt-3">
                    <div>
                      <p className="text-xs text-[#475569]">Desde</p>
                      <p className="text-lg font-bold text-[#0F172A] tabular-nums">
                        {formatPEN(item.min_selling_cents)}
                      </p>
                      {item.min_effective_cents < item.min_selling_cents ? (
                        <p className="text-[11px] font-medium text-[#0F766E] tabular-nums">
                          Con tarjeta/promo: {formatPEN(item.min_effective_cents)}
                        </p>
                      ) : null}
                    </div>
                    <Button
                      size="sm"
                      variant={inListQty > 0 ? "secondary" : "primary"}
                      onClick={() => addItem(item.trade_item_id, 1)}
                    >
                      <Plus className="h-4 w-4" aria-hidden="true" />
                      <span>{inListQty > 0 ? `En lista (${inListQty})` : "Lista"}</span>
                    </Button>
                  </div>
                </article>
              );
            })}
          </div>

          {searchQuery.data && searchQuery.data.total > 24 ? (
            <div className="flex items-center justify-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={search.page <= 1}
                onClick={() => updateSearch({ page: search.page - 1 })}
              >
                Anterior
              </Button>
              <span className="text-sm text-[#475569] tabular-nums">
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

          <section aria-label="Bajadas reales de hoy" className="space-y-3 pt-2">
            <div className="flex items-center gap-2">
              <TrendingDown className="h-5 w-5 text-[#15803D]" aria-hidden="true" />
              <h2 className="text-lg font-bold text-[#0F172A]">
                Bajadas reales de hoy
              </h2>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {(dealsQuery.data?.items ?? []).map((deal) => (
                <article
                  key={`${deal.trade_item_id}-${deal.retailer}`}
                  className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-3.5"
                >
                  <div className="flex gap-3">
                    <ProductImage
                      src={deal.image_thumb_url}
                      departmentSlug={deal.department_slug}
                      alt={deal.canonical_name}
                      className="h-20 w-20 shrink-0 border border-slate-100"
                    />
                    <div className="min-w-0 flex-1">
                      <div className="mb-1 flex flex-wrap items-center gap-1.5">
                        <RetailerBadge retailer={deal.retailer} />
                        <Badge className="bg-[#DCFCE7] text-[#15803D] tabular-nums">
                          {formatDropPct(deal.drop_vs_median_pct)}
                        </Badge>
                        {deal.deal_tier === "new_low" || deal.is_new_30d_low ? (
                          <Badge className="bg-[#CCFBF1] text-[#0F766E]">
                            Mínimo 30d
                          </Badge>
                        ) : (
                          <Badge className="bg-amber-100 text-[#B45309]">
                            Volvió a oferta
                          </Badge>
                        )}
                      </div>
                      <Link
                        to="/producto/$tradeItemId"
                        params={{ tradeItemId: deal.trade_item_id }}
                        className="line-clamp-2 text-sm font-semibold text-[#0F172A] hover:text-[#0F766E]"
                      >
                        {deal.canonical_name}
                      </Link>
                    </div>
                  </div>

                  <div className="mt-3 flex items-end justify-between border-t border-slate-100 pt-2.5">
                    <div className="tabular-nums">
                      <span className="text-xs text-[#475569]">
                        Mediana 30d:{" "}
                        <span className="line-through">
                          {formatPEN(deal.ref_price_cents ?? deal.median_30d_cents)}
                        </span>{" "}
                        ({deal.n_obs_30d}d)
                      </span>
                      <p className="text-base font-bold text-[#0F172A]">
                        {formatPEN(deal.selling_price_cents)}
                      </p>
                    </div>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => addItem(deal.trade_item_id, 1)}
                    >
                      + Lista
                    </Button>
                  </div>
                </article>
              ))}
            </div>
          </section>
        </div>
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
