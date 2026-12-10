import { Link } from "@tanstack/react-router";
import { Heart, Minus, Plus } from "lucide-react";

import type { TradeItemSummary } from "@/api/client";
import { ProductImage } from "@/components/ProductImage";
import { Button } from "@/components/ui/button";
import { formatDropPct, formatPEN } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useFavoritesStore } from "@/store/favoritesStore";

export type ProductCardProps = {
  item: TradeItemSummary;
  qtyInList: number;
  onAdd: (tradeItemId: string, qty?: number, name?: string) => void;
  onSetQty: (tradeItemId: string, qty: number) => void;
};

export function ProductCard({ item, qtyInList, onAdd, onSetQty }: ProductCardProps) {
  const isFav = useFavoritesStore((s) => Boolean(s.items[item.trade_item_id]));
  const toggleFavorite = useFavoritesStore((s) => s.toggleFavorite);
  const showSpreadSavings =
    item.n_retailers >= 2 &&
    item.max_selling_cents > item.min_selling_cents &&
    item.spread_pct >= 8;
  const spreadSavingsCents = item.max_selling_cents - item.min_selling_cents;

  return (
    <article className="group/card relative flex min-w-0 flex-col justify-between">
      <div className="relative mb-3 min-w-0">
        <button
          type="button"
          aria-pressed={isFav}
          aria-label={isFav ? "Quitar de favoritos" : "Guardar en favoritos"}
          onClick={() =>
            toggleFavorite({
              tradeItemId: item.trade_item_id,
              name: item.canonical_name,
              imageThumbUrl: item.image_thumb_url,
              departmentSlug: item.department_slug,
            })
          }
          className="absolute right-2 top-2 z-10 inline-flex h-8 w-8 items-center justify-center rounded-md text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)] cursor-pointer"
        >
          <Heart
            className={cn(
              "h-4 w-4 transition-colors",
              isFav ? "fill-current text-[var(--bad)]" : "text-[var(--ink-muted)]",
            )}
            aria-hidden="true"
          />
        </button>
        <Link
          to="/producto/$tradeItemId"
          params={{ tradeItemId: item.trade_item_id }}
          className="group block min-w-0"
        >
          <ProductImage
            src={item.image_thumb_url}
            fallbackUrls={item.fallback_image_urls}
            departmentSlug={item.department_slug}
            alt={item.canonical_name}
            className="aspect-square w-full"
          />

          {item.brand ? (
            <p className="mt-2.5 truncate text-[11px] font-medium uppercase tracking-wider text-[var(--ink-muted)]">
              {item.brand}
            </p>
          ) : (
            <p className="mt-2.5 h-4" aria-hidden="true" />
          )}

          <h2 className="mt-0.5 line-clamp-2 min-h-[2.5rem] text-sm font-medium leading-5 text-[var(--ink)] decoration-[var(--ink-muted)] underline-offset-2 group-hover:underline">
            {item.canonical_name}
          </h2>
        </Link>
      </div>

      <div className="min-w-0">
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
          <span className="price-num text-[18px] font-semibold leading-tight text-[var(--ink)] tabular-nums">
            {formatPEN(item.min_selling_cents)}
          </span>
          {item.has_real_drop && item.best_drop_pct != null ? (
            <span className="price-num text-xs font-semibold text-[var(--good)] tabular-nums">
              {formatDropPct(item.best_drop_pct)}
            </span>
          ) : null}
          {item.max_selling_cents > item.min_selling_cents ? (
            <span className="price-num text-xs text-[var(--ink-muted)] tabular-nums">
              hasta {formatPEN(item.max_selling_cents)}
            </span>
          ) : null}
        </div>

        {item.min_effective_cents < item.min_selling_cents ? (
          <p className="price-num mt-0.5 text-xs text-[var(--ink-muted)] tabular-nums">
            Tarjeta/promo: {formatPEN(item.min_effective_cents)}
          </p>
        ) : null}

        <div className="mt-2.5 flex items-center justify-between gap-2">
          <div className="flex min-w-0 flex-col">
            <span className="price-num text-xs text-[var(--ink-muted)] tabular-nums">
              {item.n_retailers} {item.n_retailers === 1 ? "tienda" : "tiendas"}
            </span>
            {showSpreadSavings ? (
              <span className="price-num text-xs font-medium text-[var(--good)] tabular-nums">
                Ahorra hasta {formatPEN(spreadSavingsCents)}
              </span>
            ) : null}
          </div>

          {qtyInList > 0 ? (
            <div className="flex shrink-0 items-center gap-1">
              <Button
                size="sm"
                variant="secondary"
                className="h-8 w-8 px-0"
                aria-label={`Disminuir cantidad de ${item.canonical_name}`}
                onClick={() => onSetQty(item.trade_item_id, qtyInList - 1)}
              >
                <Minus className="h-3.5 w-3.5" aria-hidden="true" />
              </Button>
              <span className="price-num min-w-6 text-center text-xs font-semibold text-[var(--ink)] tabular-nums">
                {qtyInList}
              </span>
              <Button
                size="sm"
                variant="secondary"
                className="h-8 w-8 px-0"
                aria-label={`Aumentar cantidad de ${item.canonical_name}`}
                onClick={() => onSetQty(item.trade_item_id, qtyInList + 1)}
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              </Button>
            </div>
          ) : (
            <Button
              size="sm"
              variant="secondary"
              className="min-h-8 shrink-0 px-2.5 text-xs group-hover/card:border-[var(--ink)]"
              onClick={() => onAdd(item.trade_item_id, 1, item.canonical_name)}
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Lista</span>
            </Button>
          )}
        </div>
      </div>
    </article>
  );
}
