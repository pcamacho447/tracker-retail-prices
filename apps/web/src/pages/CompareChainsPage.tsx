import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { ArrowRight, Scale } from "lucide-react";

import { fetchSearch, postOptimizeBasket, type Retailer } from "@/api/client";
import { AdSlot } from "@/components/AdSlot";
import { ProductCard } from "@/components/ProductCard";
import { RetailerBadge } from "@/components/RetailerBadge";
import { Badge } from "@/components/ui/badge";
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
      <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center space-y-4">
        <h1 className="text-xl font-bold text-[#0F172A]">Comparativa no encontrada</h1>
        <p className="text-sm text-[#475569]">
          El par de supermercados solicitado no es válido. Elige una de nuestras comparativas:
        </p>
        <div className="flex flex-wrap justify-center gap-2">
          {COMPARE_PAIRS.map((p) => (
            <Link
              key={p.slug}
              to="/comparar/$pair"
              params={{ pair: p.slug }}
              className="inline-flex min-h-10 items-center rounded-lg border border-slate-300 bg-white px-3 text-sm font-medium text-[#0F172A] hover:border-[#0F766E]"
            >
              {p.label}
            </Link>
          ))}
        </div>
        <div>
          <Link
            to="/ranking"
            className="inline-flex min-h-11 items-center rounded-lg bg-[#0F766E] px-4 text-sm font-semibold text-white hover:bg-[#115E59]"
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

  const otherPairs = COMPARE_PAIRS.filter((p) => p.slug !== pairConfig.slug);

  return (
    <div className="space-y-6">
      <header className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#0F766E]">
          <Scale className="h-4 w-4" aria-hidden="true" />
          <span>Comparativa cara a cara</span>
        </div>
        <h1 className="mt-2 text-2xl font-bold tracking-tight text-[#0F172A] sm:text-3xl">
          {pairConfig.label}: comparativa de precios hoy
        </h1>
        <p className="mt-1.5 text-sm text-[#475569]">
          Evaluación en vivo sobre la canasta básica peruana y productos con mayor diferencia de
          precio.
          {optimization?.data_dt ? ` Datos al ${formatDateShort(optimization.data_dt)}.` : ""}
        </p>
      </header>

      {basketQuery.isLoading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-[#475569]">
          Calculando comparativa cara a cara...
        </div>
      ) : basketQuery.isError ? (
        <div className="rounded-xl border border-red-200 bg-red-50 p-6 text-center text-sm text-[#B91C1C]">
          No pudimos calcular la comparativa en este momento.
        </div>
      ) : leftSummary && rightSummary ? (
        <section aria-label="Resultado cara a cara" className="space-y-4">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {[leftSummary, rightSummary].map((store) => {
              const isWinner = winner === store.retailer;
              const totalItems = store.covered_items + store.missing_items_count;
              return (
                <div
                  key={store.retailer}
                  className={
                    isWinner
                      ? "rounded-2xl border-2 border-[#0F766E] bg-[#F0FDFA]/70 p-5 space-y-2"
                      : "rounded-2xl border border-slate-200 bg-white p-5 space-y-2"
                  }
                >
                  <div className="flex items-center justify-between gap-2">
                    <RetailerBadge retailer={store.retailer} />
                    {isWinner ? (
                      <Badge className="border border-[#5EEAD4] bg-white text-[#0F766E]">
                        Ganador hoy
                      </Badge>
                    ) : null}
                  </div>
                  <p className="price-pen text-2xl font-bold text-[#0F172A]">
                    {formatPEN(store.total_cents)}
                  </p>
                  <p className="text-xs text-[#475569] tabular-nums">
                    Cobertura: {store.covered_items}/{totalItems} productos
                  </p>
                </div>
              );
            })}
          </div>

          {winner && savingsCents > 0 ? (
            <div className="rounded-xl border border-[#A7F3D0] bg-[#ECFDF5] p-4 text-sm font-semibold text-[#047857]">
              Hoy {RETAILER_META[winner].label} es{" "}
              <span className="price-pen">{formatPEN(savingsCents)}</span> más barato en esta
              canasta básica.
            </div>
          ) : null}
        </section>
      ) : null}

      <section aria-label="Productos con mayor diferencia de precio hoy" className="space-y-3">
        <h2 className="text-lg font-bold text-[#0F172A]">
          Productos con mayor diferencia de precio hoy
        </h2>
        {spreadQuery.isLoading ? (
          <p className="text-sm text-[#475569]">Cargando productos comparables...</p>
        ) : (
          <div className="grid grid-cols-2 gap-2.5 sm:gap-4 lg:grid-cols-4">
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
        className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 space-y-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-bold text-[#0F172A]">Otras comparativas 1 vs 1</h2>
          <Link
            to="/ranking"
            className="inline-flex items-center gap-1 text-xs font-semibold text-[#0F766E] hover:underline"
          >
            <span>Ver ranking completo</span>
            <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Link>
        </div>
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
          {otherPairs.map((p) => (
            <Link
              key={p.slug}
              to="/comparar/$pair"
              params={{ pair: p.slug }}
              className="flex items-center justify-between rounded-xl border border-slate-200 bg-slate-50/70 px-4 py-3 text-sm font-semibold text-[#0F172A] transition-colors hover:border-[#0F766E] hover:bg-[#F0FDFA]"
            >
              <span>{p.label}</span>
              <ArrowRight className="h-4 w-4 text-[#0F766E]" aria-hidden="true" />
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
