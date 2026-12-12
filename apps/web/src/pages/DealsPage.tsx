import { Tabs } from "@base-ui/react/tabs";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { CreditCard, X } from "lucide-react";
import type { ReactNode } from "react";

import {
  fetchChainRanking,
  fetchDealHighlights,
  fetchDealTraps,
  fetchDeals,
  fetchMeta,
} from "@/api/client";
import { AdSlot } from "@/components/AdSlot";
import { ChainIndexTable } from "@/components/ChainIndexTable";
import { DealCard, TrapRow } from "@/components/DealCard";
import { HighlightsStrip } from "@/components/HighlightsStrip";
import { OffersRankingNav } from "@/components/OffersRankingNav";
import { Button } from "@/components/ui/button";
import { formatDateShort, RETAILER_META } from "@/lib/format";
import { buildBreadcrumbJsonLd, getSiteOrigin, useDocumentMeta } from "@/lib/seo";
import { cn } from "@/lib/utils";
import type { DealsSearchParams } from "@/router";
import { cardsToApiList, useBasketStore } from "@/store/basketStore";

const PAGE_SIZE = 24;
const TABS = [
  { id: "all", label: "Bajadas reales de hoy" },
  { id: "new_low", label: "Mínimo 30 días" },
  { id: "savings", label: "Mayor ahorro en S/" },
  { id: "traps", label: "Ofertas infladas (Trampas)" },
] as const;

export function DealsPage() {
  const search = useSearch({ from: "/ofertas" });
  const navigate = useNavigate({ from: "/ofertas" });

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

  function updateSearch(patch: Partial<DealsSearchParams>) {
    void navigate({
      search: (previous) => ({ ...previous, ...patch, page: patch.page ?? 1 }),
      resetScroll: false,
    });
  }

  return (
    <OffersRankingWorkspace
      heading="Ofertas y bajadas reales verificadas"
      description="Comparamos el precio de hoy con la referencia de los últimos 30 días para detectar bajadas reales y ofertas infladas."
      search={search}
      onDealsChange={updateSearch}
      onDepartmentChange={(department) => updateSearch({ department })}
      onRegularChange={(regular) => updateSearch({ regular })}
      adSlotId="deals-post-list"
    />
  );
}

type WorkspaceProps = {
  heading: string;
  description: string;
  search: DealsSearchParams;
  onDealsChange: (patch: Partial<DealsSearchParams>) => void;
  onDepartmentChange: (department: string | undefined) => void;
  onRegularChange: (regular: true | undefined) => void;
  adSlotId: string;
  children?: ReactNode;
};

export function OffersRankingWorkspace({
  heading,
  description,
  search,
  onDealsChange,
  onDepartmentChange,
  onRegularChange,
  adSlotId,
  children,
}: WorkspaceProps) {
  const activeTab = search.tab ?? "all";
  const currentPage = search.page ?? 1;
  const showTraps = activeTab === "traps";
  const newLowOnly = activeTab === "new_low";
  const scope = { department: search.department, retailer: search.retailer };
  const wallet = useBasketStore((state) => state.cards);
  const includeListedUnknown = useBasketStore((state) => state.includeListedUnknown);
  const walletCards = cardsToApiList(wallet);
  const cardsHeld = search.regular ? [] : walletCards;
  const withCards = cardsHeld.length > 0;

  const metaQuery = useQuery({
    queryKey: ["meta"],
    queryFn: fetchMeta,
    staleTime: 5 * 60_000,
  });
  const departments = metaQuery.data?.departments ?? [];
  const departmentLabel = departments.find((department) => department.slug === search.department)?.label
    ?? (search.department ? search.department.replaceAll("-", " ") : "Todos los departamentos");

  const highlightsQuery = useQuery({
    queryKey: ["deal-highlights", scope],
    queryFn: () => fetchDealHighlights(scope),
    staleTime: 60_000,
  });
  const rankingParams = {
    department: search.department,
    cards_held: withCards ? cardsHeld : undefined,
    include_listed_unknown: includeListedUnknown,
  };
  const rankingQuery = useQuery({
    queryKey: ["chain-ranking", rankingParams],
    queryFn: () => fetchChainRanking(rankingParams),
    staleTime: 60_000,
  });
  const dataDate = highlightsQuery.data?.data_dt ?? rankingQuery.data?.data_dt ?? metaQuery.data?.data_dt;

  const dealParams = {
    ...scope,
    min_drop_pct: 5,
    deal_tier: newLowOnly ? ("new_low" as const) : undefined,
    sort: activeTab === "savings" ? ("savings_desc" as const) : ("drop_desc" as const),
    page: showTraps ? 1 : currentPage,
    page_size: showTraps ? 1 : PAGE_SIZE,
  };
  const dealsQuery = useQuery({
    queryKey: ["market-deals", dealParams],
    queryFn: () => fetchDeals(dealParams),
    staleTime: 60_000,
  });
  const dealCountParams = { ...scope, min_drop_pct: 5, page_size: 1 };
  const dealCountQuery = useQuery({
    queryKey: ["market-deals-count", dealCountParams],
    queryFn: () => fetchDeals(dealCountParams),
    enabled: newLowOnly,
    staleTime: 60_000,
  });
  const trapParams = {
    ...scope,
    page: showTraps ? currentPage : 1,
    page_size: showTraps ? PAGE_SIZE : 1,
  };
  const trapsQuery = useQuery({
    queryKey: ["market-traps", trapParams],
    queryFn: () => fetchDealTraps(trapParams),
    staleTime: 60_000,
  });

  const activeQuery = showTraps ? trapsQuery : dealsQuery;
  const total = activeQuery.data?.total;
  const realTotal = (newLowOnly ? dealCountQuery : dealsQuery).data?.total;
  const trapTotal = trapsQuery.data?.total;
  const pageCount = Math.max(1, Math.ceil((total ?? 0) / (activeQuery.data?.page_size ?? PAGE_SIZE)));
  const tabDataLabel = showTraps
    ? (total === 1 ? "oferta inflada" : "ofertas infladas")
    : (total === 1 ? "bajada real" : "bajadas reales");

  return (
    <div className="space-y-8">
      <OffersRankingNav {...search} />

      <header className="grid items-end gap-4 border-b border-hairline pb-6 lg:grid-cols-[7fr_5fr]">
        <div className="space-y-2">
          <h1 className="text-3xl leading-tight font-extrabold tracking-tight text-ink sm:text-4xl">{heading}</h1>
          <p className="max-w-2xl text-sm text-muted">{description}</p>
          {dataDate && (
            <p className="font-mono-num text-xs text-muted">
              Datos al <time dateTime={dataDate}>{formatDateShort(dataDate)}</time>
            </p>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-3 lg:justify-end">
          {walletCards.length > 0 ? (
            <button
              type="button"
              aria-pressed={withCards}
              onClick={() => onRegularChange(withCards ? true : undefined)}
              className={cn(
                "font-mono-num inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-sm border border-border px-3 text-xs font-semibold",
                withCards ? "bg-ink text-canvas" : "bg-surface text-ink hover:border-ink",
              )}
            >
              <CreditCard className="size-4" aria-hidden="true" />
              Usar mis tarjetas
            </button>
          ) : (
            <Link to="/lista" className="inline-flex min-h-10 items-center gap-2 text-xs font-semibold text-ink underline underline-offset-4">
              <CreditCard className="size-4" aria-hidden="true" />
              Configurar mis tarjetas
            </Link>
          )}
          <dl className="font-mono-num flex items-center divide-x divide-hairline text-xs">
            <div className="pr-4">
              <dt className="text-muted">Bajadas reales</dt>
              <dd className="text-lg font-bold text-good">{realTotal ?? "—"}</dd>
            </div>
            <div className="pl-4">
              <dt className="text-muted">Ofertas infladas</dt>
              <dd className="text-lg font-bold text-bad">{trapTotal ?? "—"}</dd>
            </div>
          </dl>
        </div>
      </header>

      {highlightsQuery.isPending && <p role="status" className="border-y border-hairline py-4 text-sm text-muted">Cargando destacados…</p>}
      {highlightsQuery.isError && <p role="alert" className="text-sm text-bad">No pudimos cargar los destacados.</p>}
      {highlightsQuery.data && (
        <HighlightsStrip data={highlightsQuery.data} onShowTraps={() => onDealsChange({ tab: "traps" })} />
      )}

      <section aria-label="Filtrar índice y ofertas" className="flex min-w-0 flex-wrap items-center justify-between gap-3">
        <div role="group" aria-label="Departamento" className="flex min-w-0 items-center gap-2 overflow-x-auto p-1">
          {[{ slug: undefined, label: "Todos los departamentos" }, ...departments].map((department) => {
            const active = search.department === department.slug;

            return (
              <button
                key={department.slug ?? "all"}
                type="button"
                aria-pressed={active}
                onClick={() => onDepartmentChange(department.slug)}
                className={cn(
                  "min-h-9 shrink-0 cursor-pointer rounded-sm border px-3 text-xs font-medium",
                  active ? "border-ink bg-ink text-canvas" : "border-border bg-surface text-ink hover:border-ink",
                )}
              >
                {department.label}
              </button>
            );
          })}
        </div>
        {search.retailer && (
          <button
            type="button"
            aria-label={`Ofertas de ${RETAILER_META[search.retailer].label}, quitar filtro de cadena`}
            onClick={() => onDealsChange({ retailer: undefined })}
            className="font-mono-num inline-flex min-h-9 cursor-pointer items-center gap-2 rounded-sm bg-ink px-3 text-xs text-canvas"
          >
            Ofertas de {RETAILER_META[search.retailer].label}
            <X className="size-3.5 text-accent" aria-hidden="true" />
          </button>
        )}
      </section>

      <ChainIndexTable
        data={rankingQuery.data}
        department={search.department}
        departmentLabel={departmentLabel}
        withCards={withCards}
        retailer={search.retailer}
        onSelectRetailer={(retailer) => onDealsChange({ retailer })}
        isLoading={rankingQuery.isPending}
        isError={rankingQuery.isError}
      />

      <section aria-label="Ofertas verificadas y trampas">
        <Tabs.Root
          value={activeTab}
          onValueChange={(value) => {
            const chosen = TABS.find((tab) => tab.id === value);
            if (chosen) onDealsChange({ tab: chosen.id });
          }}
        >
          <div className="flex flex-wrap items-end justify-between gap-x-4 border-b border-hairline">
            <Tabs.List aria-label="Tipo de oferta" className="flex flex-wrap items-end gap-x-4 sm:gap-x-6">
              {TABS.map((tab) => (
                <Tabs.Tab
                  key={tab.id}
                  value={tab.id}
                  className={cn(
                    "-mb-px min-h-10 cursor-pointer border-b-2 border-transparent py-2 text-sm font-medium",
                    "data-active:border-current data-active:font-bold",
                    tab.id === "traps" ? "text-bad" : "text-muted data-active:text-ink hover:text-ink",
                  )}
                >
                  {tab.label}
                </Tabs.Tab>
              ))}
            </Tabs.List>
            {total != null && (
              <p className="font-mono-num py-2 text-xs text-muted">{total} {tabDataLabel}</p>
            )}
          </div>

          {TABS.map((tab) => (
            <Tabs.Panel key={tab.id} value={tab.id} className="space-y-5 pt-5">
              {activeTab === tab.id && (
                <>
                  {activeTab === "savings" && <p className="text-xs text-muted">Los mínimos de 30 días aparecen primero. Dentro de cada grupo, las ofertas se ordenan por ahorro.</p>}
                  {activeQuery.isPending ? (
                    <p role="status" className="py-8 text-center text-sm text-muted">Cargando ofertas…</p>
                  ) : activeQuery.isError ? (
                    <p role="alert" className="py-8 text-center text-sm text-bad">No pudimos cargar las ofertas en este momento.</p>
                  ) : activeQuery.data?.items.length === 0 ? (
                    <div className="space-y-3 py-8 text-center">
                      <p className="text-sm text-muted">
                        {total
                          ? "Esta página ya no tiene resultados."
                          : showTraps
                            ? "Sin ofertas infladas detectadas en este filtro."
                            : "No hay bajadas reales que coincidan con estos filtros."}
                      </p>
                      {total ? (
                        <Button variant="secondary" size="sm" onClick={() => onDealsChange({ page: 1 })}>Volver a la primera página</Button>
                      ) : (search.department || search.retailer || activeTab === "new_low") && (
                        <Button variant="secondary" size="sm" onClick={() => onDealsChange({ department: undefined, retailer: undefined, tab: showTraps ? "traps" : "all" })}>
                          Limpiar filtros
                        </Button>
                      )}
                    </div>
                  ) : showTraps ? (
                    <>
                      <p className="border-l-2 border-bad bg-bad/5 px-3 py-2 text-sm text-bad">
                        La auditoría detecta precios de lista inflados frente a la semana anterior u ofertas cuyo precio actual iguala o supera la mediana de 30 días.
                      </p>
                      <div className="divide-y divide-hairline border-y border-hairline">
                        {trapsQuery.data?.items.map((trap) => (
                          <TrapRow key={`${trap.trade_item_id}-${trap.retailer}`} trap={trap} />
                        ))}
                      </div>
                    </>
                  ) : (
                    <div className="grid grid-cols-2 gap-x-4 gap-y-8 md:grid-cols-3 lg:grid-cols-4 lg:gap-x-5">
                      {dealsQuery.data?.items.map((deal) => (
                        <DealCard key={`${deal.trade_item_id}-${deal.retailer}`} deal={deal} />
                      ))}
                    </div>
                  )}
                  {total != null && pageCount > 1 && currentPage <= pageCount && (
                    <nav aria-label="Paginación de ofertas" className="flex flex-wrap items-center justify-center gap-3 pt-2">
                      <Button variant="secondary" size="sm" disabled={currentPage <= 1} onClick={() => onDealsChange({ page: currentPage - 1 })}>
                        Anterior
                      </Button>
                      <span className="price-num text-sm text-muted">Página {currentPage} de {pageCount}</span>
                      <Button variant="secondary" size="sm" disabled={currentPage >= pageCount} onClick={() => onDealsChange({ page: currentPage + 1 })}>
                        Siguiente
                      </Button>
                    </nav>
                  )}
                </>
              )}
            </Tabs.Panel>
          ))}
        </Tabs.Root>
      </section>
      {children}
      <AdSlot key={adSlotId} slotId={adSlotId} variant="post-list" />
    </div>
  );
}
