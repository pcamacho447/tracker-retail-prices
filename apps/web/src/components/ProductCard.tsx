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
    <article className="group relative flex min-w-0 flex-col justify-between">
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
          className="absolute right-2 top-2 z-10 inline-flex min-h-9 min-w-9 items-center justify-center rounded-full bg-white/85 text-[#4B5563] backdrop-blur-xs transition-colors hover:bg-white hover:text-[#111827] cursor-pointer"
        >
          <Heart
            className={cn(
              "h-4 w-4 transition-colors",
              isFav ? "fill-current text-rose-600" : "text-[#4B5563]",
            )}
            aria-hidden="true"
          />
        </button>
        <Link
          to="/producto/$tradeItemId"
          params={{ tradeItemId: item.trade_item_id }}
          className="block min-w-0"
        >
          <div className="relative mb-3 overflow-hidden rounded-2xl bg-[#F6F6F4] transition-colors group-hover:bg-[#EFEFEC]">
            <ProductImage
              src={item.image_thumb_url}
              fallbackUrls={item.fallback_image_urls}
              departmentSlug={item.department_slug}
              alt={item.canonical_name}
              className="aspect-square h-36 w-full bg-transparent p-4 sm:h-44 sm:p-5"
            />
            {item.has_real_drop && item.best_drop_pct != null ? (
              <span className="price-pen absolute left-2.5 top-2.5 rounded-full bg-white/90 px-2 py-0.5 text-[11px] font-semibold text-[#065F46] backdrop-blur-xs">
                {formatDropPct(item.best_drop_pct)}
              </span>
            ) : null}
          </div>

          <div className="mb-1 flex flex-wrap items-center gap-x-2 gap-y-0.5">
            <span className="text-[11px] font-medium text-[#6B7280] tabular-nums">
              {item.n_retailers} {item.n_retailers === 1 ? "tienda" : "tiendas"}
            </span>
            {showSpreadSavings ? (
              <span className="price-pen text-[11px] font-medium text-[#065F46]">
                Ahorra hasta {formatPEN(spreadSavingsCents)}
              </span>
            ) : null}
          </div>

          <h2 className="line-clamp-2 text-sm font-medium leading-snug text-[#111827] transition-colors group-hover:text-[#0F3D36]">
            {item.canonical_name}
          </h2>
        </Link>
        {item.brand ? (
          <p className="mt-0.5 truncate text-xs text-[#6B7280]">{item.brand}</p>
        ) : null}
      </div>

      <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0">
          <p className="text-[11px] text-[#6B7280]">Desde</p>
          <p className="price-pen text-lg font-semibold leading-tight text-[#111827]">
            {formatPEN(item.min_selling_cents)}
          </p>
          {item.max_selling_cents > item.min_selling_cents ? (
            <p className="price-pen text-[11px] text-[#6B7280]">
              hasta {formatPEN(item.max_selling_cents)}
            </p>
          ) : null}
          {item.min_effective_cents < item.min_selling_cents ? (
            <p className="price-pen text-[11px] font-medium text-[#0F3D36]">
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
            <span className="min-w-6 text-center text-xs font-semibold tabular-nums sm:text-sm">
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
            variant="secondary"
            className="w-full px-3 text-xs hover:bg-[#111111] hover:text-white sm:w-auto sm:text-sm"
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
