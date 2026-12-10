import { Link } from "@tanstack/react-router";
import { Heart, Minus, Plus } from "lucide-react";

import type { TradeItemSummary } from "@/api/client";
import { ProductImage } from "@/components/ProductImage";
import { Badge } from "@/components/ui/badge";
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
    <article className="flex min-w-0 flex-col justify-between rounded-xl border border-slate-200 bg-white p-2.5 sm:p-3.5">
      <div className="relative min-w-0">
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
          className="absolute right-1.5 top-1.5 z-10 inline-flex min-h-9 min-w-9 items-center justify-center rounded-full border border-slate-200/80 bg-white/90 text-[#475569] shadow-xs transition-colors hover:bg-white hover:text-[#0F172A] cursor-pointer"
        >
          <Heart
            className={cn(
              "h-4 w-4 transition-colors",
              isFav ? "fill-current text-[#DC2626]" : "text-[#475569]",
            )}
            aria-hidden="true"
          />
        </button>
        <Link
          to="/producto/$tradeItemId"
          params={{ tradeItemId: item.trade_item_id }}
          className="group block min-w-0"
        >
          <div className="relative mb-2.5 overflow-hidden rounded-lg border border-slate-100 bg-white">
            <ProductImage
              src={item.image_thumb_url}
              fallbackUrls={item.fallback_image_urls}
              departmentSlug={item.department_slug}
              alt={item.canonical_name}
              className="aspect-auto h-32 w-full sm:h-40"
            />
            {item.has_real_drop && item.best_drop_pct != null ? (
              <Badge className="price-pen absolute left-1.5 top-1.5 border border-[#A7F3D0] bg-[#ECFDF5] text-[#047857]">
                {formatDropPct(item.best_drop_pct)}
              </Badge>
            ) : null}
          </div>

          <div className="mb-1 flex flex-wrap items-center gap-x-2 gap-y-0.5">
            <span className="text-[11px] font-medium text-[#475569] tabular-nums">
              {item.n_retailers} {item.n_retailers === 1 ? "tienda" : "tiendas"}
            </span>
            {showSpreadSavings ? (
              <span className="price-pen text-[11px] font-semibold text-[#047857]">
                Ahorra hasta {formatPEN(spreadSavingsCents)}
              </span>
            ) : null}
          </div>

          <h2 className="line-clamp-2 text-xs font-semibold leading-snug text-[#0F172A] group-hover:text-[#0F766E] sm:text-sm">
            {item.canonical_name}
          </h2>
        </Link>
        {item.brand ? (
          <p className="mt-0.5 truncate text-[11px] text-[#475569]">{item.brand}</p>
        ) : null}
      </div>

      <div className="mt-2.5 flex flex-col gap-2 border-t border-slate-100 pt-2.5 sm:mt-3 sm:flex-row sm:items-end sm:justify-between sm:pt-3">
        <div className="min-w-0">
          <p className="text-[11px] text-[#475569]">Desde</p>
          <p className="price-pen text-lg font-bold leading-tight text-[#0F172A]">
            {formatPEN(item.min_selling_cents)}
          </p>
          {item.max_selling_cents > item.min_selling_cents ? (
            <p className="price-pen text-[11px] text-[#64748B]">
              hasta {formatPEN(item.max_selling_cents)}
            </p>
          ) : null}
          {item.min_effective_cents < item.min_selling_cents ? (
            <p className="price-pen text-[11px] font-semibold text-[#4338CA]">
              Tarjeta/promo: {formatPEN(item.min_effective_cents)}
            </p>
          ) : null}
        </div>

        {qtyInList > 0 ? (
          <div className="flex items-center justify-between gap-1 sm:justify-end">
            <Button
              size="sm"
              variant="secondary"
              className="min-h-9 min-w-9 px-0"
              aria-label={`Disminuir cantidad de ${item.canonical_name}`}
              onClick={() => onSetQty(item.trade_item_id, qtyInList - 1)}
            >
              <Minus className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
            <span className="min-w-6 text-center text-xs font-bold tabular-nums sm:text-sm">
              {qtyInList}
            </span>
            <Button
              size="sm"
              variant="secondary"
              className="min-h-9 min-w-9 px-0"
              aria-label={`Aumentar cantidad de ${item.canonical_name}`}
              onClick={() => onSetQty(item.trade_item_id, qtyInList + 1)}
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          </div>
        ) : (
          <Button
            size="sm"
            variant="primary"
            className="w-full px-2.5 text-xs sm:w-auto sm:text-sm"
            onClick={() => onAdd(item.trade_item_id, 1, item.canonical_name)}
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Lista</span>
          </Button>
        )}
      </div>
    </article>
  );
}
