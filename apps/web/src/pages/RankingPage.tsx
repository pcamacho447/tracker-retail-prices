import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { ArrowRight, ShoppingBasket, Trophy } from "lucide-react";

import { postOptimizeBasket } from "@/api/client";
import { AdSlot } from "@/components/AdSlot";
import { RetailerBadge } from "@/components/RetailerBadge";
import { Badge } from "@/components/ui/badge";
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
    <div className="space-y-6">
      <header className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#0F766E]">
          <Trophy className="h-4 w-4" aria-hidden="true" />
          <span>Índice diario Canasta Básica</span>
        </div>
        <h1 className="mt-2 text-2xl font-bold tracking-tight text-[#0F172A] sm:text-3xl">
          ¿Qué supermercado está más barato hoy en Perú?
        </h1>
        <p className="mt-1.5 text-sm text-[#475569]">
          Calculado en vivo con productos esenciales del catálogo comparando PlazaVea, Metro, Wong y
          Tottus sin tarjetas ni promociones acumuladas.
          {optimization?.data_dt ? ` Datos al ${formatDateShort(optimization.data_dt)}.` : ""}
        </p>
      </header>

      {rankingQuery.isLoading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-[#475569]">
          Calculando ranking diario con la canasta básica...
        </div>
      ) : rankingQuery.isError ? (
        <div className="rounded-xl border border-red-200 bg-red-50 p-6 text-center text-sm text-[#B91C1C]">
          No pudimos calcular el ranking en este momento. Intenta nuevamente.
        </div>
      ) : !optimization || ranking.length === 0 || !winner ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-[#475569]">
          No hay suficientes productos disponibles para calcular el ranking hoy.
        </div>
      ) : (
        <>
          <section
            aria-label="Supermercado más barato hoy"
            className="rounded-2xl border-2 border-[#0F766E] bg-[#F0FDFA]/70 p-5 sm:p-6"
          >
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="space-y-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge className="border border-[#5EEAD4] bg-white text-[#0F766E]">
                    #1 Más barato hoy
                  </Badge>
                  <RetailerBadge retailer={winner.retailer} />
                </div>
                <p className="text-sm text-[#475569] tabular-nums">
                  Cobertura: {winner.covered_items}/
                  {winner.covered_items + winner.missing_items_count} productos de la canasta
                </p>
              </div>

              <div className="text-left sm:text-right">
                <p className="text-xs font-semibold uppercase tracking-wider text-[#475569]">
                  Total canasta básica
                </p>
                <p className="price-pen text-3xl font-bold text-[#0F172A]">
                  {formatPEN(winner.total_cents)}
                </p>
              </div>
            </div>

            <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-[#5EEAD4]/40 pt-4">
              <Link
                to="/lista"
                search={{ preset: "canasta-basica" }}
                className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-[#0F766E] px-4 text-sm font-semibold text-white transition-colors hover:bg-[#115E59]"
              >
                <ShoppingBasket className="h-4 w-4" aria-hidden="true" />
                <span>Cargar esta canasta en Mi Lista</span>
              </Link>
            </div>
          </section>

          <section
            aria-label="Tabla comparativa de cadenas"
            className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 space-y-4"
          >
            <h2 className="text-lg font-bold text-[#0F172A]">
              Comparativa de las 4 cadenas hoy
            </h2>

            <div className="space-y-3">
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
                  <div
                    key={store.retailer}
                    className="rounded-xl border border-slate-200 bg-slate-50/50 p-3.5 space-y-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2.5">
                        <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-slate-200 text-xs font-bold text-[#0F172A] tabular-nums">
                          #{idx + 1}
                        </span>
                        <RetailerBadge retailer={store.retailer} />
                        <span className="text-xs text-[#475569] tabular-nums">
                          {store.covered_items}/{totalItems} productos
                        </span>
                      </div>

                      <div className="flex items-baseline gap-2.5">
                        <span className="price-pen text-lg font-bold text-[#0F172A]">
                          {formatPEN(store.total_cents)}
                        </span>
                        {idx === 0 ? (
                          <span className="text-xs font-semibold text-[#047857]">
                            Más barato
                          </span>
                        ) : diffCents > 0 ? (
                          <span className="price-pen text-xs font-semibold text-[#475569]">
                            +{formatPEN(diffCents)} (+{diffPct.toFixed(1)}%)
                          </span>
                        ) : !store.complete ? (
                          <span className="text-xs font-medium text-[#92400E]">
                            Incompleta
                          </span>
                        ) : null}
                      </div>
                    </div>

                    <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-200">
                      <div
                        className={`h-full rounded-full ${
                          idx === 0 ? "bg-[#0F766E]" : "bg-slate-400"
                        }`}
                        style={{ width: `${widthPct}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </section>

          <section
            aria-label="Comparativas cara a cara"
            className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 space-y-3"
          >
            <h2 className="text-base font-bold text-[#0F172A]">
              Comparativas directas 1 vs 1
            </h2>
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
              {COMPARE_PAIRS.map((pair) => (
                <Link
                  key={pair.slug}
                  to="/comparar/$pair"
                  params={{ pair: pair.slug }}
                  className="flex items-center justify-between rounded-xl border border-slate-200 bg-slate-50/70 px-4 py-3 text-sm font-semibold text-[#0F172A] transition-colors hover:border-[#0F766E] hover:bg-[#F0FDFA]"
                >
                  <span>{pair.label}</span>
                  <ArrowRight className="h-4 w-4 text-[#0F766E]" aria-hidden="true" />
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
