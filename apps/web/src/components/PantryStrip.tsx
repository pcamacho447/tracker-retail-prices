import { useQueries } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { fetchProductDetail, type ProductDetailResponse, type Retailer, type TradeItemSummary } from "@/api/client";
import { Button } from "@/components/ui/button";
import { usePantryStore } from "@/store/pantryStore";

type PantryFilters = {
  q?: string;
  department?: string;
  retailer?: Retailer;
  has_card?: boolean;
  has_promo?: boolean;
  only_comparable?: boolean;
  has_real_drop?: boolean;
  sort?: "relevance" | "price_asc" | "spread_desc" | "drop_desc";
};

function normalizeSearch(value: string) {
  return value.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();
}

function summarizeProduct(product: ProductDetailResponse, filters: PantryFilters): TradeItemSummary | null {
  if (filters.department && filters.department !== product.department_slug) return null;
  if (filters.q) {
    const searchable = normalizeSearch(`${product.canonical_name} ${product.brand ?? ""} ${product.primary_gtin ?? ""}`);
    if (!normalizeSearch(filters.q).split(/\s+/).every((part) => searchable.includes(part))) return null;
  }

  const offers = product.offers.filter((offer) => offer.selling_price_cents > 0);
  const matching = filters.retailer ? offers.filter((offer) => offer.retailer === filters.retailer) : offers;
  if (matching.length === 0 || (filters.only_comparable && offers.length < 2)) return null;

  const hasCard = matching.some((offer) => offer.card_price_cents != null);
  const hasPromo = matching.some((offer) => offer.promo_type != null);
  if ((filters.has_card && !hasCard) || (filters.has_promo && !hasPromo)) return null;

  // The exporter audits against the lower of the store and market medians.
  const auditedOffers = offers.filter((offer) => (offer.n_obs_30d ?? 0) >= 7 && (offer.median_30d_cents ?? 0) > 0);
  const marketMedian = Math.min(...auditedOffers.map((offer) => offer.median_30d_cents ?? Infinity));
  const drops = matching.flatMap((offer) => {
    if (offer.is_fake_discount || offer.availability_status === "out_of_stock" || !auditedOffers.includes(offer)) return [];
    const reference = Math.min(offer.median_30d_cents ?? Infinity, marketMedian);
    const drop = Number((((offer.selling_price_cents - reference) / reference) * 100).toFixed(2));
    return drop <= -5 ? [drop] : [];
  });
  if (filters.has_real_drop && drops.length === 0) return null;

  const minSelling = Math.min(...matching.map((offer) => offer.selling_price_cents));
  const maxSelling = Math.max(...matching.map((offer) => offer.selling_price_cents));
  return {
    trade_item_id: product.trade_item_id,
    slug: product.slug,
    canonical_name: product.canonical_name,
    brand: product.brand,
    department_slug: product.department_slug,
    department_label: product.department_label,
    image_thumb_url: product.image_thumb_url ?? product.image_url,
    fallback_image_urls: product.fallback_image_urls,
    n_retailers: offers.length,
    min_selling_cents: minSelling,
    max_selling_cents: maxSelling,
    min_effective_cents: Math.min(...matching.map((offer) => Math.min(
      offer.selling_price_cents,
      offer.card_price_cents ?? Infinity,
      offer.promo_effective_unit_cents ?? Infinity,
    ))),
    spread_pct: ((maxSelling - minSelling) / minSelling) * 100,
    has_card_offer: hasCard,
    has_promo_offer: hasPromo,
    has_real_drop: drops.length > 0,
    best_drop_pct: drops.length ? Math.min(...drops) : null,
  };
}

export function usePantryCatalog(active: boolean, filters: PantryFilters) {
  const pantry = usePantryStore((state) => state.items);
  const pantryIds = Object.keys(pantry);
  const detailQueries = useQueries({
    queries: active ? pantryIds.map((id) => ({
      queryKey: ["product-detail", id],
      queryFn: () => fetchProductDetail(id),
      staleTime: 60_000,
    })) : [],
  });
  const seenIds = new Set<string>();
  const matches = detailQueries.flatMap(({ data }, index) => {
    if (!data || seenIds.has(data.trade_item_id)) return [];
    const summary = summarizeProduct(data, filters);
    if (!summary) return [];
    seenIds.add(data.trade_item_id);
    return [{ summary, pantryId: pantryIds[index] }];
  });
  const items = matches.map(({ summary }) => summary).sort((a, b) => {
    switch (filters.sort) {
      case "price_asc": return a.min_effective_cents - b.min_effective_cents;
      case "spread_desc": return b.spread_pct - a.spread_pct;
      case "drop_desc": return (a.best_drop_pct ?? 0) - (b.best_drop_pct ?? 0);
      default: return b.n_retailers - a.n_retailers || b.spread_pct - a.spread_pct;
    }
  });
  return {
    items,
    count: pantryIds.length,
    droppingIds: matches.filter(({ summary }) => summary.has_real_drop).map(({ pantryId }) => pantryId),
    loading: detailQueries.some((query) => query.isPending),
    failed: detailQueries.filter((query) => query.isError).length,
  };
}

export function CatalogFilterButton({
  pressed,
  onClick,
  children,
}: {
  pressed: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      onClick={onClick}
      className="inline-flex min-h-9 shrink-0 cursor-pointer items-center gap-1.5 rounded-sm border border-[var(--hairline-strong)] px-2.5 text-xs font-medium text-[var(--ink)] hover:border-[var(--ink)] aria-pressed:border-[var(--ink)] aria-pressed:bg-[var(--ink)] aria-pressed:text-[var(--canvas)]"
    >
      {children}
    </button>
  );
}

export function PantryStrip({ count, droppingIds, loading, failed }: Omit<ReturnType<typeof usePantryCatalog>, "items">) {
  const restock = usePantryStore((state) => state.restock);
  const [restocked, setRestocked] = useState(0);

  return (
    <section aria-label="Reposición de Mi Despensa" className="flex flex-wrap items-center justify-between gap-3 border-y border-[var(--hairline-strong)] bg-[var(--accent-surface)] px-3 py-3 sm:px-4">
      <div className="space-y-1 text-sm text-[var(--ink)]">
        <h2 className="font-bold">Mi Despensa</h2>
        {count === 0 ? (
          <p>Guarda tus básicos desde la ficha de producto o tus favoritos.</p>
        ) : (
          <p>
            {count} {count === 1 ? "producto guardado" : "productos guardados"}.
            {loading ? " Consultando bajadas de precio…" : ` ${droppingIds.length} con bajada real entre los resultados.`}
          </p>
        )}
        {failed > 0 ? <p className="text-xs">No pudimos consultar {failed} {failed === 1 ? "producto" : "productos"}.</p> : null}
        <p role="status" className="text-xs font-semibold">
          {restocked > 0 ? `${restocked} ${restocked === 1 ? "producto agregado" : "productos agregados"} a Mi Lista.` : ""}
        </p>
      </div>
      {droppingIds.length > 0 ? (
        <Button
          size="sm"
          disabled={loading}
          onClick={() => {
            droppingIds.forEach(restock);
            setRestocked(droppingIds.length);
          }}
        >
          Reponer {droppingIds.length} en bajada
        </Button>
      ) : null}
    </section>
  );
}
