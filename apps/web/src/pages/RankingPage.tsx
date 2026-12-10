import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { ArrowRight, ShoppingBasket, Trophy } from "lucide-react";

import { postOptimizeBasket } from "@/api/client";
import { AdSlot } from "@/components/AdSlot";
import { RetailerBadge } from "@/components/RetailerBadge";
import { formatDateShort, formatPEN } from "@/lib/format";
import { resolvePresetBasket } from "@/lib/presetBaskets";
import { buildBreadcrumbJsonLd, getSiteOrigin, useDocumentMeta } from "@/lib/seo";
import { COMPARE_PAIRS } from "@/pages/CompareChainsPage";

export function RankingPage() {
  useDocumentMeta({
    title: "¿Qué supermercado está más barato hoy en Perú? Ranking diario",
    description:
      "Índice diario de precios entre PlazaVea, Metro, Wong y Tottus calculado con la Canasta Básica real en soles (S/).",
    canonicalPath: "/ranking",
    jsonLd: buildBreadcrumbJsonLd(
      [
        { name: "Inicio", path: "/" },
        { name: "Ranking", path: "/ranking" },
      ],
      getSiteOrigin(),
    ),
  });

  const rankingQuery = useQuery({
    queryKey: ["canasta-basica-ranking"],
    queryFn: async () => {
      const resolved = await resolvePresetBasket("canasta-basica");
      if (resolved.length === 0) {
        return { resolved: [], optimization: null };
      }
      const optimization = await postOptimizeBasket({
        items: resolved.map((entry) => ({ trade_item_id: entry.id, qty: entry.qty })),
        cards_held: [],
        include_listed_unknown: true,
        max_stores: 2,
        suggest_substitutes: false,
      });
      return { resolved, optimization };
    },
  });

  const optimization = rankingQuery.data?.optimization ?? null;
  const ranking = optimization?.single_store_ranking ?? [];
  const winner = ranking[0];
  const maxTotalCents =
    ranking.length > 0 ? Math.max(...ranking.map((s) => s.total_cents), 1) : 1;

  return (
    <div className="space-y-8">
      <header className="space-y-2">
        <div className="flex items-center gap-2 text-[11px] font-medium uppercase tracking-wider text-[var(--ink-muted)]">
          <Trophy className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Índice diario Canasta Básica</span>
        </div>
        <h1 className="text-2xl font-semibold tracking-tight text-[var(--ink)] sm:text-3xl">
          ¿Qué supermercado está más barato hoy en Perú?
        </h1>
        <p className="max-w-2xl text-sm text-[var(--ink-muted)]">
          Calculado en vivo con productos esenciales del catálogo comparando PlazaVea, Metro, Wong y
          Tottus sin tarjetas ni promociones acumuladas.
          {optimization?.data_dt ? ` Datos al ${formatDateShort(optimization.data_dt)}.` : ""}
        </p>
      </header>

      {rankingQuery.isLoading ? (
        <div className="border-t border-[var(--hairline)] py-10 text-center text-sm text-[var(--ink-muted)]">
          Calculando ranking diario con la canasta básica...
        </div>
      ) : rankingQuery.isError ? (
        <div className="border-t border-[var(--hairline)] py-10 text-center text-sm text-[var(--bad)]">
          No pudimos calcular el ranking en este momento. Intenta nuevamente.
        </div>
      ) : !optimization || ranking.length === 0 || !winner ? (
        <div className="border-t border-[var(--hairline)] py-10 text-center text-sm text-[var(--ink-muted)]">
          No hay suficientes productos disponibles para calcular el ranking hoy.
        </div>
      ) : (
        <>
          <section
            aria-label="Supermercado más barato hoy"
            className="border-y border-[var(--hairline)] py-6"
          >
            <div className="flex flex-wrap items-center justify-between gap-6">
              <div className="space-y-2">
                <div className="flex flex-wrap items-center gap-3">
                  <span className="text-xs font-semibold uppercase tracking-wider text-[var(--good)]">
                    #1 Más barato hoy
                  </span>
                  <RetailerBadge retailer={winner.retailer} />
                </div>
                <p className="text-sm text-[var(--ink-muted)] tabular-nums">
                  Cobertura: {winner.covered_items}/
                  {winner.covered_items + winner.missing_items_count} productos de la canasta
                </p>
              </div>

              <div className="text-left sm:text-right">
                <p className="text-[11px] font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                  Total canasta básica
                </p>
                <p className="price-num mt-1 text-3xl font-semibold tabular-nums text-[var(--ink)]">
                  {formatPEN(winner.total_cents)}
                </p>
              </div>
            </div>

            <div className="mt-5">
              <Link
                to="/lista"
                search={{ preset: "canasta-basica" }}
                className="inline-flex min-h-11 items-center gap-2 rounded-md bg-[var(--ink)] px-4 text-sm font-semibold text-[var(--canvas)] transition-opacity hover:opacity-90"
              >
                <ShoppingBasket className="h-4 w-4" aria-hidden="true" />
                <span>Cargar esta canasta en Mi Lista</span>
              </Link>
            </div>
          </section>

          <section
            aria-label="Tabla comparativa de cadenas"
            className="space-y-3 pt-2"
          >
            <h2 className="text-lg font-semibold text-[var(--ink)]">
              Comparativa de las 4 cadenas hoy
            </h2>

            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-sm">
                <thead className="border-b border-[var(--hairline-strong)] text-[11px] font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                  <tr>
                    <th scope="col" className="py-3 pl-0 pr-3 font-medium">
                      #
                    </th>
                    <th scope="col" className="px-3 py-3 font-medium">
                      Supermercado
                    </th>
                    <th scope="col" className="px-3 py-3 font-medium">
                      Cobertura
                    </th>
                    <th scope="col" className="px-3 py-3 font-medium">
                      Índice
                    </th>
                    <th scope="col" className="px-3 py-3 text-right font-medium">
                      Total
                    </th>
                    <th scope="col" className="py-3 pl-3 pr-0 text-right font-medium">
                      Diferencia
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--hairline)] border-b border-[var(--hairline)]">
                  {ranking.map((store, idx) => {
                    const diffCents = store.total_cents - winner.total_cents;
                    const diffPct =
                      winner.total_cents > 0 && diffCents > 0
                        ? (diffCents / winner.total_cents) * 100
                        : 0;
                    const widthPct = Math.max(
                      12,
                      Math.round((store.total_cents / maxTotalCents) * 100),
                    );
                    const totalItems = store.covered_items + store.missing_items_count;

                    return (
                      <tr
                        key={store.retailer}
                        className={
                          idx === 0
                            ? "bg-[#15803D]/[0.05]"
                            : "transition-colors hover:bg-[var(--surface-subtle)]"
                        }
                      >
                        <td className="py-3.5 pl-0 pr-3 font-medium tabular-nums text-[var(--ink-muted)]">
                          {idx + 1}
                        </td>
                        <td className="px-3 py-3.5">
                          <RetailerBadge retailer={store.retailer} />
                        </td>
                        <td className="px-3 py-3.5 text-xs text-[var(--ink-muted)] tabular-nums">
                          {store.covered_items}/{totalItems} productos
                        </td>
                        <td className="px-3 py-3.5">
                          <div className="h-1 w-24 overflow-hidden bg-[var(--ink)]/10">
                            <div
                              className={
                                idx === 0
                                  ? "h-full bg-[var(--ink)]"
                                  : "h-full bg-[var(--ink)]/35"
                              }
                              style={{ width: `${widthPct}%` }}
                            />
                          </div>
                        </td>
                        <td className="px-3 py-3.5 text-right price-num font-semibold tabular-nums text-[var(--ink)]">
                          {formatPEN(store.total_cents)}
                        </td>
                        <td className="py-3.5 pl-3 pr-0 text-right price-num tabular-nums">
                          {idx === 0 ? (
                            <span className="text-xs font-semibold text-[var(--good)]">
                              Más barato
                            </span>
                          ) : diffCents > 0 ? (
                            <span className="text-xs font-medium text-[var(--ink-muted)]">
                              +{formatPEN(diffCents)} (+{diffPct.toFixed(1)}%)
                            </span>
                          ) : !store.complete ? (
                            <span className="text-xs font-medium text-[#92400E]">
                              Incompleta
                            </span>
                          ) : (
                            <span className="text-xs text-[var(--ink-muted)]">—</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>

          <section
            aria-label="Comparativas cara a cara"
            className="border-t border-[var(--hairline)] pt-10"
          >
            <h2 className="text-base font-semibold text-[var(--ink)]">
              Comparativas directas 1 vs 1
            </h2>
            <div className="mt-4 divide-y divide-[var(--hairline)] border-y border-[var(--hairline)]">
              {COMPARE_PAIRS.map((pair) => (
                <Link
                  key={pair.slug}
                  to="/comparar/$pair"
                  params={{ pair: pair.slug }}
                  className="flex items-center justify-between py-3.5 text-sm font-medium text-[var(--ink)] transition-colors hover:bg-[var(--surface-subtle)]"
                >
                  <span>{pair.label}</span>
                  <ArrowRight className="h-4 w-4 text-[var(--ink-faint)]" aria-hidden="true" />
                </Link>
              ))}
            </div>
          </section>

          <AdSlot slotId="ranking-post-list" variant="post-list" />
        </>
      )}
    </div>
  );
}
