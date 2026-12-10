import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { Minus, Plus, TrendingDown } from "lucide-react";

import { fetchDeals, fetchMeta, type Retailer } from "@/api/client";
import { AdSlot } from "@/components/AdSlot";
import { ProductImage } from "@/components/ProductImage";
import { RetailerBadge } from "@/components/RetailerBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  ALL_RETAILERS,
  formatDateShort,
  formatDropPct,
  formatPEN,
  RETAILER_META,
} from "@/lib/format";
import { buildBreadcrumbJsonLd, getSiteOrigin, useDocumentMeta } from "@/lib/seo";
import type { DealsSearchParams } from "@/router";
import { useBasketStore } from "@/store/basketStore";

const TABS: Array<{ id: "all" | "new_low" | "savings"; label: string }> = [
  { id: "all", label: "Bajadas reales de hoy" },
  { id: "new_low", label: "Mínimo 30 días" },
  { id: "savings", label: "Mayor ahorro en S/" },
];

export function DealsPage() {
  const search = useSearch({ from: "/ofertas" });
  const navigate = useNavigate({ from: "/ofertas" });

  const activeTab = search.tab ?? "all";
  const currentPage = search.page ?? 1;
  const pageSize = activeTab === "new_low" ? 48 : 24;

  const itemsInBasket = useBasketStore((s) => s.items);
  const addItem = useBasketStore((s) => s.addItem);
  const setQty = useBasketStore((s) => s.setQty);

  useDocumentMeta({
    title: "Ofertas y Bajadas Reales de Hoy en Supermercados",
    description:
      "Descuentos reales auditados frente a la mediana de 30 días en PlazaVea, Metro, Wong y Tottus en Perú.",
    canonicalPath: "/ofertas",
    jsonLd: buildBreadcrumbJsonLd(
      [
        { name: "Inicio", path: "/" },
        { name: "Ofertas", path: "/ofertas" },
      ],
      getSiteOrigin(),
    ),
  });

  const metaQuery = useQuery({
    queryKey: ["meta"],
    queryFn: fetchMeta,
    staleTime: 5 * 60_000,
  });

  const dealsQuery = useQuery({
    queryKey: [
      "deals-page",
      activeTab,
      search.retailer,
      search.department,
      currentPage,
    ],
    queryFn: () =>
      fetchDeals({
        department: search.department,
        retailer: search.retailer,
        min_drop_pct: 5,
        sort: activeTab === "savings" ? "savings_desc" : "drop_desc",
        page: currentPage,
        page_size: pageSize,
      }),
  });

  const updateSearch = (patch: Partial<DealsSearchParams>) => {
    void navigate({
      search: (prev: DealsSearchParams) => ({
        ...prev,
        ...patch,
        page: patch.page ?? 1,
      }),
    });
  };

  const rawItems = dealsQuery.data?.items ?? [];
  const visibleItems =
    activeTab === "new_low"
      ? rawItems.filter((d) => d.deal_tier === "new_low" || Boolean(d.is_new_30d_low))
      : rawItems;

  return (
    <div className="space-y-6">
      <header className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#047857]">
          <TrendingDown className="h-4 w-4" aria-hidden="true" />
          <span>Auditoría de precios 30d</span>
        </div>
        <h1 className="mt-2 text-2xl font-bold tracking-tight text-[#0F172A] sm:text-3xl">
          Ofertas y bajadas reales verificadas
        </h1>
        <p className="mt-1.5 text-sm text-[#475569]">
          Comparamos cada oferta frente a su mediana de los últimos 30 días para filtrar descuentos
          inflados en PlazaVea, Metro, Wong y Tottus.
          {metaQuery.data?.data_dt
            ? ` Corte del ${formatDateShort(metaQuery.data.data_dt)}.`
            : ""}
        </p>
      </header>

      <section
        aria-label="Filtros de ofertas"
        className="space-y-4 rounded-xl border border-slate-200 bg-white p-4"
      >
        <div role="tablist" aria-label="Tipo de oferta" className="flex flex-wrap gap-2">
          {TABS.map((tab) => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => updateSearch({ tab: tab.id, page: 1 })}
                className={`min-h-10 rounded-lg border px-3.5 text-sm font-semibold transition-colors cursor-pointer ${
                  active
                    ? "border-[#0F766E] bg-[#0F766E] text-white"
                    : "border-slate-300 bg-white text-[#0F172A] hover:bg-slate-50"
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => updateSearch({ retailer: undefined, page: 1 })}
              className={`min-h-9 rounded-lg border px-2.5 text-xs font-medium cursor-pointer ${
                !search.retailer
                  ? "border-[#0F766E] bg-[#0F766E] text-white"
                  : "border-slate-300 bg-white text-[#0F172A] hover:bg-slate-50"
              }`}
            >
              Todos
            </button>
            {ALL_RETAILERS.map((ret) => {
              const active = search.retailer === ret;
              return (
                <button
                  key={ret}
                  type="button"
                  onClick={() =>
                    updateSearch({ retailer: active ? undefined : (ret as Retailer), page: 1 })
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

          <div className="flex items-center gap-2">
            <label htmlFor="deals-dept-select" className="text-xs font-medium text-[#475569]">
              Departamento:
            </label>
            <select
              id="deals-dept-select"
              aria-label="Departamento"
              value={search.department ?? ""}
              onChange={(e) =>
                updateSearch({ department: e.target.value || undefined, page: 1 })
              }
              className="min-h-9 rounded-lg border border-slate-300 bg-white px-2.5 text-sm text-[#0F172A]"
            >
              <option value="">Todos los departamentos</option>
              {(metaQuery.data?.departments ?? []).map((dept) => (
                <option key={dept.slug} value={dept.slug}>
                  {dept.label}
                </option>
              ))}
            </select>
          </div>
        </div>
      </section>

      {dealsQuery.isLoading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-[#475569]">
          Cargando ofertas verificadas...
        </div>
      ) : dealsQuery.isError ? (
        <div className="rounded-xl border border-red-200 bg-red-50 p-6 text-center text-sm text-[#B91C1C]">
          No pudimos cargar las ofertas en este momento. Intenta nuevamente.
        </div>
      ) : visibleItems.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center space-y-3">
          <p className="text-sm font-medium text-[#0F172A]">
            No hay bajadas reales que coincidan con estos filtros.
          </p>
          <Button
            variant="secondary"
            size="sm"
            onClick={() =>
              updateSearch({
                tab: "all",
                retailer: undefined,
                department: undefined,
                page: 1,
              })
            }
          >
            Limpiar filtros
          </Button>
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {visibleItems.map((deal) => {
              const qtyInList = itemsInBasket[deal.trade_item_id]?.qty ?? 0;
              const isNewLow = deal.deal_tier === "new_low" || Boolean(deal.is_new_30d_low);
              return (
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
                        <Badge className="price-pen border border-[#A7F3D0] bg-[#ECFDF5] text-[#047857]">
                          {formatDropPct(deal.drop_vs_median_pct)}
                        </Badge>
                      </div>
                      <Link
                        to="/producto/$tradeItemId"
                        params={{ tradeItemId: deal.trade_item_id }}
                        className="line-clamp-2 text-sm font-semibold text-[#0F172A] hover:text-[#0F766E]"
                      >
                        {deal.canonical_name}
                      </Link>
                      {deal.savings_vs_median_cents > 0 ? (
                        <p className="price-pen mt-1 text-xs font-semibold text-[#047857]">
                          Ahorras {formatPEN(deal.savings_vs_median_cents)}
                        </p>
                      ) : null}
                    </div>
                  </div>

                  <div className="mt-3 flex items-end justify-between border-t border-slate-100 pt-2.5">
                    <div>
                      <span className="text-xs text-[#475569]">
                        Mediana 30d:{" "}
                        <span className="price-pen line-through">
                          {formatPEN(deal.ref_price_cents ?? deal.median_30d_cents)}
                        </span>{" "}
                        ({deal.n_obs_30d}d)
                      </span>
                      <p className="price-pen text-base font-bold text-[#0F172A]">
                        {formatPEN(deal.selling_price_cents)}
                      </p>
                    </div>

                    {qtyInList > 0 ? (
                      <div className="flex items-center gap-1">
                        <Button
                          size="sm"
                          variant="secondary"
                          className="min-h-9 min-w-9 px-0"
                          aria-label={`Disminuir cantidad de ${deal.canonical_name}`}
                          onClick={() => setQty(deal.trade_item_id, qtyInList - 1)}
                        >
                          <Minus className="h-3.5 w-3.5" aria-hidden="true" />
                        </Button>
                        <span className="min-w-6 text-center text-xs font-bold tabular-nums sm:text-sm">
                          {qtyInList}
                        </span>
                        <Button
                          size="sm"
                          variant="secondary"
                          className="min-h-9 min-w-9 px-0"
                          aria-label={`Aumentar cantidad de ${deal.canonical_name}`}
                          onClick={() => setQty(deal.trade_item_id, qtyInList + 1)}
                        >
                          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                        </Button>
                      </div>
                    ) : (
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => addItem(deal.trade_item_id, 1, deal.canonical_name)}
                      >
                        + Lista
                      </Button>
                    )}
                  </div>
                </article>
              );
            })}
          </div>

          {dealsQuery.data && dealsQuery.data.total > pageSize ? (
            <div className="flex items-center justify-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={currentPage <= 1}
                onClick={() => updateSearch({ page: currentPage - 1 })}
              >
                Anterior
              </Button>
              <span className="text-sm text-[#475569] tabular-nums">
                Página {currentPage}
              </span>
              <Button
                variant="secondary"
                size="sm"
                disabled={currentPage * pageSize >= dealsQuery.data.total}
                onClick={() => updateSearch({ page: currentPage + 1 })}
              >
                Siguiente
              </Button>
            </div>
          ) : null}

          <AdSlot slotId="deals-post-list" variant="post-list" />
        </>
      )}
    </div>
  );
}
