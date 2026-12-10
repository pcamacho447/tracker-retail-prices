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
    <div className="space-y-10">
      <header className="border-b border-neutral-200/70 pb-8">
        <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wider text-[#065F46]">
          <Trophy className="h-4 w-4" aria-hidden="true" />
          <span>Índice diario Canasta Básica</span>
        </div>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight text-[#111827] sm:text-3xl">
          ¿Qué supermercado está más barato hoy en Perú?
        </h1>
        <p className="mt-2 text-sm text-[#6B7280]">
          Calculado en vivo con productos esenciales del catálogo comparando PlazaVea, Metro, Wong y
          Tottus sin tarjetas ni promociones acumuladas.
          {optimization?.data_dt ? ` Datos al ${formatDateShort(optimization.data_dt)}.` : ""}
        </p>
      </header>

      {rankingQuery.isLoading ? (
        <div className="py-12 text-center text-sm text-[#6B7280]">
          Calculando ranking diario con la canasta básica...
        </div>
      ) : rankingQuery.isError ? (
        <div className="rounded-xl bg-rose-50/80 p-6 text-center text-sm text-rose-700">
          No pudimos calcular el ranking en este momento. Intenta nuevamente.
        </div>
      ) : !optimization || ranking.length === 0 || !winner ? (
        <div className="py-12 text-center text-sm text-[#6B7280]">
          No hay suficientes productos disponibles para calcular el ranking hoy.
        </div>
      ) : (
        <>
          <section
            aria-label="Supermercado más barato hoy"
            className="rounded-2xl bg-emerald-50/45 p-6 ring-1 ring-emerald-900/10"
          >
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="space-y-2">
                <div className="flex flex-wrap items-center gap-2.5">
                  <Badge variant="positive">
                    #1 Más barato hoy
                  </Badge>
                  <RetailerBadge retailer={winner.retailer} />
                </div>
                <p className="text-sm text-[#6B7280] tabular-nums">
                  Cobertura: {winner.covered_items}/
                  {winner.covered_items + winner.missing_items_count} productos de la canasta
                </p>
              </div>

              <div className="text-left sm:text-right">
                <p className="text-xs font-medium uppercase tracking-wider text-[#6B7280]">
                  Total canasta básica
                </p>
                <p className="price-pen text-3xl font-semibold tracking-tight text-[#111827]">
                  {formatPEN(winner.total_cents)}
                </p>
              </div>
            </div>

            <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-emerald-900/10 pt-4">
              <Link
                to="/lista"
                search={{ preset: "canasta-basica" }}
                className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-[#111111] px-4 text-sm font-medium text-white transition-colors hover:bg-[#262626]"
              >
                <ShoppingBasket className="h-4 w-4" aria-hidden="true" />
                <span>Cargar esta canasta en Mi Lista</span>
              </Link>
            </div>
          </section>

          <section
            aria-label="Tabla comparativa de cadenas"
            className="space-y-4"
          >
            <h2 className="text-lg font-semibold tracking-tight text-[#111827]">
              Comparativa de las 4 cadenas hoy
            </h2>

            <div className="divide-y divide-neutral-100 border-y border-neutral-200/70">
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
                    className="py-4 space-y-2.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2.5">
                        <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-[#F6F6F4] text-xs font-semibold text-[#111827] tabular-nums">
                          #{idx + 1}
                        </span>
                        <RetailerBadge retailer={store.retailer} />
                        <span className="text-xs text-[#6B7280] tabular-nums">
                          {store.covered_items}/{totalItems} productos
                        </span>
                      </div>

                      <div className="flex items-baseline gap-2.5">
                        <span className="price-pen text-lg font-semibold text-[#111827]">
                          {formatPEN(store.total_cents)}
                        </span>
                        {idx === 0 ? (
                          <span className="text-xs font-medium text-[#065F46]">
                            Más barato
                          </span>
                        ) : diffCents > 0 ? (
                          <span className="price-pen text-xs font-medium text-[#6B7280]">
                            +{formatPEN(diffCents)} (+{diffPct.toFixed(1)}%)
                          </span>
                        ) : !store.complete ? (
                          <span className="text-xs font-medium text-[#92400E]">
                            Incompleta
                          </span>
                        ) : null}
                      </div>
                    </div>

                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#F6F6F4]">
                      <div
                        className={`h-full rounded-full ${
                          idx === 0 ? "bg-[#0F3D36]" : "bg-neutral-300"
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
            className="border-t border-neutral-200/70 pt-10 space-y-4"
          >
            <h2 className="text-base font-semibold text-[#111827]">
              Comparativas directas 1 vs 1
            </h2>
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
              {COMPARE_PAIRS.map((pair) => (
                <Link
                  key={pair.slug}
                  to="/comparar/$pair"
                  params={{ pair: pair.slug }}
                  className="flex items-center justify-between rounded-xl bg-[#F6F6F4] px-4 py-3 text-sm font-medium text-[#111827] transition-colors hover:bg-neutral-200/70"
                >
                  <span>{pair.label}</span>
                  <ArrowRight className="h-4 w-4 text-[#6B7280]" aria-hidden="true" />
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
