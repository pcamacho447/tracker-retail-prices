import { Link } from "@tanstack/react-router";
import { useId } from "react";

import type { ChainRankingResponse, Retailer } from "@/api/client";
import { RetailerBadge } from "@/components/RetailerBadge";
import { formatPEN, RETAILER_META } from "@/lib/format";
import { cn } from "@/lib/utils";
import { COMPARE_PAIRS } from "@/pages/CompareChainsPage";

const indexFormat = new Intl.NumberFormat("es-PE", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
  useGrouping: false,
});
const formatIndex = (value: number) => indexFormat.format(value).replace(".", ",");

export function ChainIndexTable({
  data,
  department,
  departmentLabel,
  withCards,
  retailer,
  onSelectRetailer,
  isLoading,
  isError,
}: {
  data?: ChainRankingResponse;
  department?: string;
  departmentLabel: string;
  withCards: boolean;
  retailer?: Retailer;
  onSelectRetailer: (retailer: Retailer | undefined) => void;
  isLoading: boolean;
  isError: boolean;
}) {
  const headingId = useId();
  const items = data?.items ?? [];
  const indexMax = Math.max(100, ...items.map((item) => item.index_base_100 ?? 0));
  const leader = items.find((item) => item.index_base_100 != null);

  return (
    <section aria-label="Índice Base 100 de supermercados" className="space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 className="text-lg font-extrabold text-ink">Índice Base 100</h2>
        {data && (
          <p className="font-mono-num flex flex-wrap gap-x-3 text-xs text-muted">
            <span>{departmentLabel}</span>
            <span>{data.shared_items} productos en común</span>
            <span>{withCards ? "Con mis tarjetas" : "Precio regular"}</span>
          </p>
        )}
      </div>
      <p className="text-sm text-muted">
        La canasta común más barata marca 100. Selecciona una cadena para filtrar sus ofertas.
      </p>
      {isLoading && <p role="status" className="border-y border-hairline py-6 text-sm text-muted">Cargando índice de cadenas…</p>}
      {isError && <p role="alert" className="border-y border-hairline py-6 text-sm text-bad">No pudimos cargar el índice de cadenas.</p>}
      {data?.shared_items === 0 && (
        <p className="border-t border-hairline pt-3 text-sm text-muted">No hay una canasta común para calcular el índice en este filtro.</p>
      )}
      {items.length > 0 && (
        <ul className="grid gap-px border-y border-border bg-hairline sm:grid-cols-2 lg:grid-cols-4">
          {items.map((item) => {
            const { total_cents: total, index_base_100: index } = item;
            const selected = item.retailer === retailer;
            const cheapest = leader != null && total === leader.total_cents;
            const itemId = `${headingId}-${item.retailer}`;
            const opponent = item.retailer === leader?.retailer
              ? items.find((other) => other.retailer !== item.retailer)?.retailer
              : leader?.retailer;
            const pair = opponent == null ? undefined : COMPARE_PAIRS.find((entry) => (
              (entry.left === item.retailer && entry.right === opponent)
              || (entry.right === item.retailer && entry.left === opponent)
            ));

            return (
              <li key={item.retailer} className={cn("flex min-w-0 flex-col", selected ? "bg-ink text-canvas" : "bg-surface text-ink")}>
                <button
                  type="button"
                  aria-label={`Filtrar ofertas de ${RETAILER_META[item.retailer].label}`}
                  aria-pressed={selected}
                  aria-describedby={`${itemId}-price ${itemId}-coverage`}
                  onClick={() => onSelectRetailer(selected ? undefined : item.retailer)}
                  className={cn(
                    "flex flex-1 cursor-pointer flex-col gap-2.5 p-4 text-left focus-visible:outline-offset-[-3px]",
                    selected ? "focus-visible:outline-canvas" : "hover:bg-surface-subtle",
                  )}
                >
                  <span className="flex flex-wrap items-center justify-between gap-2">
                    <RetailerBadge retailer={item.retailer} className="font-display text-base font-bold text-inherit" />
                    {cheapest && <span className="font-mono-num bg-accent px-1.5 py-0.5 text-xs font-bold text-accent-ink">Más barato</span>}
                  </span>
                  <span id={`${itemId}-price`} className="flex flex-wrap items-baseline justify-between gap-x-2">
                    <span className="price-num text-2xl leading-tight font-bold">
                      <span className="sr-only">Índice </span>
                      {index == null ? "—" : formatIndex(index)}
                    </span>
                    {total != null && <span className="price-pen text-xs">{formatPEN(total)}</span>}
                  </span>
                  {index != null && (
                    <span aria-hidden="true" className={cn("h-1.5 w-full", selected ? "bg-canvas/20" : "bg-surface-subtle")}>
                      <span
                        className={cn("block h-full", selected ? "bg-accent" : "bg-ink")}
                        style={{ width: `${100 * index / indexMax}%` }}
                      />
                    </span>
                  )}
                  <span id={`${itemId}-coverage`} className={cn("font-mono-num text-xs", selected ? "text-canvas/85" : "text-muted")}>
                    {item.covered_items}/{data?.comparable_items} productos cubiertos
                  </span>
                </button>
                {pair && opponent && (
                  <div className={cn("mx-4 flex justify-end border-t", selected ? "border-canvas/25" : "border-hairline")}>
                    <Link
                      to="/comparar/$pair"
                      params={{ pair: pair.slug }}
                      search={{ scope: "catalog", department }}
                      className={cn(
                        "font-mono-num flex min-h-9 items-center text-xs font-semibold underline underline-offset-4",
                        selected && "text-accent focus-visible:outline-canvas",
                      )}
                    >
                      Duelo vs {RETAILER_META[opponent].label}
                    </Link>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
