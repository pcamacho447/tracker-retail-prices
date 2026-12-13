import { Link } from "@tanstack/react-router";
import { Plus } from "lucide-react";

import type { ProductEquivalentsResponse } from "@/api/client";
import { Button } from "@/components/ui/button";
import { formatPEN, formatUnitPrice, RETAILER_META } from "@/lib/format";
import { useBasketStore } from "@/store/basketStore";

export function EquivalentsSection({
  comparisonGroupId,
  equivalents,
}: {
  comparisonGroupId?: string | null;
  equivalents?: ProductEquivalentsResponse;
}) {
  const addItem = useBasketStore((state) => state.addItem);
  if (!comparisonGroupId || !equivalents?.items.length) return null;
  const items = equivalents.items.filter((item) =>
    item.trade_item_id !== equivalents.trade_item_id && item.availability_status !== "out_of_stock",
  );
  if (items.length === 0) return null;

  return (
    <section aria-label="Alternativas del mismo grupo" className="space-y-4 border-t border-[var(--hairline)] pt-6">
      <div>
        <h2 className="text-xl font-extrabold text-[var(--ink)]">Alternativas del mismo grupo</h2>
        {equivalents.group_description ? (
          <p className="mt-1 text-sm text-[var(--ink-muted)]">{equivalents.group_description}</p>
        ) : null}
      </div>
      <ul className="divide-y divide-[var(--hairline)] border-y border-[var(--hairline)]">
        {items.slice(0, 6).map((item) => {
          const retailer = RETAILER_META[item.retailer];
          const id = item.trade_item_id || item.slug;
          const gap = item.gap_vs_cheapest_pct;
          const isCheapest = gap === 0;
          const effectivePrice = item.effective_price_cents ?? item.selling_price_cents;
          const appliedCard = effectivePrice < item.selling_price_cents ? item.card_program : null;
          const effectiveUnitPrice = appliedCard && item.selling_price_cents > 0
            ? item.unit_price_pen * (effectivePrice / item.selling_price_cents)
            : item.unit_price_pen;
          const unitPrice = formatUnitPrice(effectiveUnitPrice, equivalents.comparison_unit);
          return (
            <li key={`${id ?? item.canonical_name}-${item.retailer}`} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 py-3">
              <div className="min-w-0">
                {id ? (
                  <Link to="/producto/$tradeItemId" params={{ tradeItemId: id }} className="text-sm font-semibold text-[var(--ink)] underline-offset-4 hover:underline">
                    {item.canonical_name}
                  </Link>
                ) : <span className="text-sm font-semibold text-[var(--ink)]">{item.canonical_name}</span>}
                {item.brand ? <span className="ml-2 text-xs text-[var(--ink-muted)]">{item.brand}</span> : null}
                <p className="mt-1 flex items-center gap-1.5 text-xs text-[var(--ink-muted)]">
                  <span className={`size-1.5 rounded-full ${retailer.dotClass}`} aria-hidden="true" />
                  {retailer.label}
                  {item.availability_status === "listed_unknown" ? " · Stock sin confirmar" : ""}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <span className={`price-pen text-sm font-semibold ${isCheapest ? "text-[var(--good)]" : "text-[var(--ink)]"}`}>
                  {formatPEN(effectivePrice)}
                </span>
                {appliedCard ? <span className="text-xs text-[var(--ink-muted)]">Con tarjeta {appliedCard}</span> : null}
                {unitPrice ? <span className="price-num text-xs text-[var(--ink-muted)]">{unitPrice}</span> : null}
                {isCheapest ? (
                  <span className="text-xs font-semibold text-[var(--good)]">Menor precio unitario</span>
                ) : Number.isFinite(gap) ? (
                  <span className="price-num text-xs text-[var(--ink-muted)]" title="Frente al menor precio unitario del grupo">
                    {gap > 0 ? "+" : ""}{Math.abs(gap) >= 1 ? Math.round(gap) : Number(gap.toFixed(1))}%
                  </span>
                ) : null}
                {item.trade_item_id ? (
                  <Button size="sm" variant="secondary" aria-label={`+ Lista: ${item.canonical_name}`} onClick={() => addItem(item.trade_item_id, 1, item.canonical_name)}>
                    <Plus className="size-3.5" aria-hidden="true" /> Lista
                  </Button>
                ) : null}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
