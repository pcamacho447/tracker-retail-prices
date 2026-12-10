import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { ArrowRight, Scale } from "lucide-react";

import { fetchSearch, postOptimizeBasket, type Retailer } from "@/api/client";
import { AdSlot } from "@/components/AdSlot";
import { ProductCard } from "@/components/ProductCard";
import { RetailerBadge } from "@/components/RetailerBadge";
import { formatDateShort, formatPEN, RETAILER_META } from "@/lib/format";
import { resolvePresetBasket } from "@/lib/presetBaskets";
import { buildBreadcrumbJsonLd, getSiteOrigin, useDocumentMeta } from "@/lib/seo";
import { useBasketStore } from "@/store/basketStore";

export type ComparePairDef = {
  slug: string;
  left: Retailer;
  right: Retailer;
  label: string;
};

export const COMPARE_PAIRS: ComparePairDef[] = [
  {
    slug: "plaza-vea-vs-tottus",
    left: "plazavea",
    right: "tottus",
    label: "PlazaVea vs Tottus",
  },
  {
    slug: "plaza-vea-vs-metro",
    left: "plazavea",
    right: "metro",
    label: "PlazaVea vs Metro",
  },
  {
    slug: "metro-vs-tottus",
    left: "metro",
    right: "tottus",
    label: "Metro vs Tottus",
  },
  {
    slug: "wong-vs-tottus",
    left: "wong",
    right: "tottus",
    label: "Wong vs Tottus",
  },
  {
    slug: "wong-vs-plaza-vea",
    left: "wong",
    right: "plazavea",
    label: "Wong vs PlazaVea",
  },
  {
    slug: "wong-vs-metro",
    left: "wong",
    right: "metro",
    label: "Wong vs Metro",
  },
];

const SLUG_TO_RETAILER: Record<string, Retailer> = {
  "plaza-vea": "plazavea",
  plazavea: "plazavea",
  metro: "metro",
  wong: "wong",
  tottus: "tottus",
};

function retailerToSlug(retailer: Retailer): string {
  return retailer === "plazavea" ? "plaza-vea" : retailer;
}

export function parseComparePair(rawPair: string): ComparePairDef | null {
  const normalized = rawPair.trim().toLowerCase();
  const parts = normalized.split("-vs-");
  if (parts.length !== 2) return null;
  const left = SLUG_TO_RETAILER[parts[0]];
  const right = SLUG_TO_RETAILER[parts[1]];
  if (!left || !right || left === right) return null;

  const canonicalSlug = `${retailerToSlug(left)}-vs-${retailerToSlug(right)}`;
  const matched = COMPARE_PAIRS.find((p) => p.slug === canonicalSlug);
  if (matched) return matched;

  return {
    slug: canonicalSlug,
    left,
    right,
    label: `${RETAILER_META[left].label} vs ${RETAILER_META[right].label}`,
  };
}

export function CompareChainsPage() {
  const { pair } = useParams({ from: "/comparar/$pair" });
  const pairConfig = parseComparePair(pair);

  const itemsInBasket = useBasketStore((s) => s.items);
  const addItem = useBasketStore((s) => s.addItem);
  const setQty = useBasketStore((s) => s.setQty);

  useDocumentMeta({
    title: pairConfig
      ? `${pairConfig.label}: ¿Cuál es más barato hoy en Perú?`
      : "Comparativa no encontrada",
    description: pairConfig
      ? `Comparativa cara a cara entre ${RETAILER_META[pairConfig.left].label} y ${RETAILER_META[pairConfig.right].label} sobre la canasta básica real en Perú.`
      : "Comparativa de supermercados no disponible.",
    canonicalPath: `/comparar/${encodeURIComponent(pairConfig?.slug ?? pair)}`,
    jsonLd: pairConfig
      ? buildBreadcrumbJsonLd(
          [
            { name: "Inicio", path: "/" },
            { name: "Ranking", path: "/ranking" },
            { name: pairConfig.label, path: `/comparar/${pairConfig.slug}` },
          ],
          getSiteOrigin(),
        )
      : null,
  });

  const basketQuery = useQuery({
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
    enabled: Boolean(pairConfig),
  });

  const spreadQuery = useQuery({
    queryKey: ["compare-spread-top8"],
    queryFn: () =>
      fetchSearch({
        only_comparable: true,
        sort: "spread_desc",
        page_size: 8,
      }),
    enabled: Boolean(pairConfig),
  });

  if (!pairConfig) {
    return (
      <div className="space-y-6 py-12 text-center">
        <div className="space-y-2">
          <h1 className="text-xl font-semibold text-[var(--ink)]">Comparativa no encontrada</h1>
          <p className="text-sm text-[var(--ink-muted)]">
            El par de supermercados solicitado no es válido. Elige una de nuestras comparativas:
          </p>
        </div>
        <div className="flex flex-wrap justify-center gap-2">
          {COMPARE_PAIRS.map((p) => (
            <Link
              key={p.slug}
              to="/comparar/$pair"
              params={{ pair: p.slug }}
              className="inline-flex min-h-10 items-center rounded-md border border-[var(--hairline-strong)] px-3 text-sm font-medium text-[var(--ink)] transition-colors hover:bg-[var(--surface-subtle)]"
            >
              {p.label}
            </Link>
          ))}
        </div>
        <div>
          <Link
            to="/ranking"
            className="inline-flex min-h-11 items-center rounded-md bg-[var(--ink)] px-4 text-sm font-semibold text-[var(--canvas)] transition-opacity hover:opacity-90"
          >
            Ver ranking diario
          </Link>
        </div>
      </div>
    );
  }

  const optimization = basketQuery.data?.optimization ?? null;
  const ranking = optimization?.single_store_ranking ?? [];
  const leftSummary = ranking.find((s) => s.retailer === pairConfig.left);
  const rightSummary = ranking.find((s) => s.retailer === pairConfig.right);

  let winner: Retailer | null = null;
  let savingsCents = 0;
  if (leftSummary && rightSummary) {
    if (leftSummary.total_cents < rightSummary.total_cents) {
      winner = leftSummary.retailer;
      savingsCents = rightSummary.total_cents - leftSummary.total_cents;
    } else if (rightSummary.total_cents < leftSummary.total_cents) {
      winner = rightSummary.retailer;
      savingsCents = leftSummary.total_cents - rightSummary.total_cents;
    }
  }

  const pairStores = leftSummary && rightSummary ? [leftSummary, rightSummary] : [];
  const maxPairTotalCents =
    pairStores.length > 0 ? Math.max(...pairStores.map((s) => s.total_cents), 1) : 1;

  const otherPairs = COMPARE_PAIRS.filter((p) => p.slug !== pairConfig.slug);

  return (
    <div className="space-y-8">
      <header className="space-y-2">
        <div className="flex items-center gap-2 text-[11px] font-medium uppercase tracking-wider text-[var(--ink-muted)]">
          <Scale className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Comparativa cara a cara</span>
        </div>
        <h1 className="text-2xl font-semibold tracking-tight text-[var(--ink)] sm:text-3xl">
          {pairConfig.label}: comparativa de precios hoy
        </h1>
        <p className="max-w-2xl text-sm text-[var(--ink-muted)]">
          Evaluación en vivo sobre la canasta básica peruana y productos con mayor diferencia de
          precio.
          {optimization?.data_dt ? ` Datos al ${formatDateShort(optimization.data_dt)}.` : ""}
        </p>
      </header>

      {basketQuery.isLoading ? (
        <div className="border-t border-[var(--hairline)] py-10 text-center text-sm text-[var(--ink-muted)]">
          Calculando comparativa cara a cara...
        </div>
      ) : basketQuery.isError ? (
        <div className="border-t border-[var(--hairline)] py-10 text-center text-sm text-[var(--bad)]">
          No pudimos calcular la comparativa en este momento.
        </div>
      ) : leftSummary && rightSummary ? (
        <section aria-label="Resultado cara a cara" className="space-y-4 border-t border-[var(--hairline)] pt-6">
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <thead className="border-b border-[var(--hairline-strong)] text-[11px] font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                <tr>
                  <th scope="col" className="py-3 pl-0 pr-3 font-medium">
                    Supermercado
                  </th>
                  <th scope="col" className="px-3 py-3 font-medium">
                    Cobertura
                  </th>
                  <th scope="col" className="px-3 py-3 font-medium">
                    Índice
                  </th>
                  <th scope="col" className="py-3 pl-3 pr-0 text-right font-medium">
                    Total
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--hairline)] border-b border-[var(--hairline)]">
                {pairStores.map((store) => {
                  const isWinner = winner === store.retailer;
                  const totalItems = store.covered_items + store.missing_items_count;
                  const widthPct = Math.max(
                    12,
                    Math.round((store.total_cents / maxPairTotalCents) * 100),
                  );
                  return (
                    <tr
                      key={store.retailer}
                      className={
                        isWinner
                          ? "bg-[#15803D]/[0.05]"
                          : "transition-colors hover:bg-[var(--surface-subtle)]"
                      }
                    >
                      <td className="py-3.5 pl-0 pr-3">
                        <div className="flex flex-wrap items-center gap-2.5">
                          <RetailerBadge retailer={store.retailer} />
                          {isWinner ? (
                            <span className="text-xs font-semibold text-[var(--good)]">
                              Ganador hoy
                            </span>
                          ) : null}
                        </div>
                      </td>
                      <td className="px-3 py-3.5 text-xs text-[var(--ink-muted)] tabular-nums">
                        {store.covered_items}/{totalItems} productos
                      </td>
                      <td className="px-3 py-3.5">
                        <div className="h-1 w-24 overflow-hidden bg-[var(--ink)]/10">
                          <div
                            className={
                              isWinner
                                ? "h-full bg-[var(--ink)]"
                                : "h-full bg-[var(--ink)]/35"
                            }
                            style={{ width: `${widthPct}%` }}
                          />
                        </div>
                      </td>
                      <td className="py-3.5 pl-3 pr-0 text-right price-num font-semibold tabular-nums text-[var(--ink)]">
                        {formatPEN(store.total_cents)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {winner && savingsCents > 0 ? (
            <p className="text-sm font-medium text-[var(--good)]">
              Hoy {RETAILER_META[winner].label} es{" "}
              <span className="price-num tabular-nums">{formatPEN(savingsCents)}</span> más barato
              en esta canasta básica.
            </p>
          ) : null}
        </section>
      ) : null}

      <section
        aria-label="Productos con mayor diferencia de precio hoy"
        className="space-y-4 border-t border-[var(--hairline)] pt-10"
      >
        <h2 className="text-lg font-semibold text-[var(--ink)]">
          Productos con mayor diferencia de precio hoy
        </h2>
        {spreadQuery.isLoading ? (
          <p className="text-sm text-[var(--ink-muted)]">Cargando productos comparables...</p>
        ) : (
          <div className="grid grid-cols-2 gap-x-5 gap-y-10 md:grid-cols-3 lg:grid-cols-4">
            {(spreadQuery.data?.items ?? []).map((item) => (
              <ProductCard
                key={item.trade_item_id}
                item={item}
                qtyInList={itemsInBasket[item.trade_item_id]?.qty ?? 0}
                onAdd={addItem}
                onSetQty={setQty}
              />
            ))}
          </div>
        )}
      </section>

      <section
        aria-label="Otras comparativas"
        className="border-t border-[var(--hairline)] pt-10"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-[var(--ink)]">Otras comparativas 1 vs 1</h2>
          <Link
            to="/ranking"
            className="inline-flex items-center gap-1 text-xs font-medium text-[var(--ink)] underline-offset-4 hover:underline"
          >
            <span>Ver ranking completo</span>
            <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Link>
        </div>
        <div className="mt-4 divide-y divide-[var(--hairline)] border-y border-[var(--hairline)]">
          {otherPairs.map((p) => (
            <Link
              key={p.slug}
              to="/comparar/$pair"
              params={{ pair: p.slug }}
              className="flex items-center justify-between py-3.5 text-sm font-medium text-[var(--ink)] transition-colors hover:bg-[var(--surface-subtle)]"
            >
              <span>{p.label}</span>
              <ArrowRight className="h-4 w-4 text-[var(--ink-faint)]" aria-hidden="true" />
            </Link>
          ))}
        </div>
      </section>

      {leftSummary && rightSummary ? (
        <AdSlot slotId="compare-post-list" variant="post-list" />
      ) : null}
    </div>
  );
}
