import { Dialog } from "@base-ui/react/dialog";
import { Link } from "@tanstack/react-router";
import { ChartNoAxesColumn, Heart, LayoutGrid, List, Minus, Plus } from "lucide-react";
import { useEffect, useState } from "react";

import type { TradeItemSummary } from "@/api/client";
import { ProductImage } from "@/components/ProductImage";
import { ProductQuickModal, QuickOffers } from "@/components/ProductQuickModal";
import { Button } from "@/components/ui/button";
import { formatDropPct, formatPEN } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useFavoritesStore } from "@/store/favoritesStore";

export type CatalogLayout = "grid" | "list";

export function CatalogLayoutToggle({
  layout,
  onChange,
}: {
  layout: CatalogLayout;
  onChange: (layout: CatalogLayout) => void;
}) {
  return (
    <div role="group" aria-label="Cambiar vista" className="inline-flex rounded-sm border border-[var(--hairline-strong)] p-0.5">
      {([
        { value: "grid", label: "Vista grilla", Icon: LayoutGrid },
        { value: "list", label: "Vista lista compacta", Icon: List },
      ] as const).map(({ value, label, Icon }) => (
        <button
          key={value}
          type="button"
          aria-label={label}
          aria-pressed={layout === value}
          onClick={() => onChange(value)}
          className="flex size-9 cursor-pointer items-center justify-center rounded-[2px] text-[var(--ink-muted)] hover:text-[var(--ink)] aria-pressed:bg-[var(--ink)] aria-pressed:text-[var(--canvas)]"
        >
          <Icon className="size-4" aria-hidden="true" />
        </button>
      ))}
    </div>
  );
}

export type ProductCardProps = {
  item: TradeItemSummary;
  qtyInList: number;
  onAdd: (tradeItemId: string, qty?: number, name?: string) => void;
  onSetQty: (tradeItemId: string, qty: number) => void;
  layout?: CatalogLayout;
};

export function ProductCard({ item, qtyInList, onAdd, onSetQty, layout = "grid" }: ProductCardProps) {
  const isFav = useFavoritesStore((s) => Boolean(s.items[item.trade_item_id]));
  const toggleFavorite = useFavoritesStore((s) => s.toggleFavorite);
  const [compareOpen, setCompareOpen] = useState(false);
  const [hovering, setHovering] = useState(false);
  const [showQuickOffers, setShowQuickOffers] = useState(false);
  const isList = layout === "list";
  const showSpreadSavings =
    item.n_retailers >= 2 &&
    item.max_selling_cents > item.min_selling_cents &&
    item.spread_pct >= 8;
  const spreadSavingsCents = item.max_selling_cents - item.min_selling_cents;

  useEffect(() => {
    if (!hovering || compareOpen) return;
    const timer = window.setTimeout(() => setShowQuickOffers(true), 180);
    return () => window.clearTimeout(timer);
  }, [hovering, compareOpen]);

  return (
    <article
      className={cn(
        "group/card relative min-w-0",
        isList ? "grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-2 py-3 sm:gap-x-6" : "flex flex-col justify-between",
      )}
      onPointerEnter={(event) => {
        if (event.pointerType === "mouse") setHovering(true);
      }}
      onPointerLeave={() => {
        setHovering(false);
        setShowQuickOffers(false);
      }}
    >
      <div className={cn("relative min-w-0", !isList && "mb-3")}>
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
          className={cn(
            "absolute z-10 inline-flex size-10 cursor-pointer items-center justify-center rounded-sm text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)]",
            isList ? "-left-1 -top-1 size-8" : "right-1 top-1",
          )}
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
          className={cn("group min-w-0", isList ? "flex items-center gap-3 sm:gap-4" : "block")}
        >
          <div className={cn("relative", isList && "size-14 shrink-0 sm:size-16")}>
            <ProductImage
              src={item.image_thumb_url}
              fallbackUrls={item.fallback_image_urls}
              departmentSlug={item.department_slug}
              alt={item.canonical_name}
              className="aspect-square w-full !rounded-none"
            />
          </div>
          <div className={cn("min-w-0", !isList && "mt-3")}>
            {item.brand ? (
              <p className="truncate font-mono-num text-[11px] font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                {item.brand}
              </p>
            ) : null}
            <h2 className={cn(
              "mt-0.5 line-clamp-2 text-sm font-semibold leading-5 text-[var(--ink)] decoration-[var(--ink-muted)] underline-offset-4 group-hover:underline",
              !isList && "min-h-10",
            )}>
              {item.canonical_name}
            </h2>
          </div>
        </Link>
        {showQuickOffers && !isList ? (
          <div className="pointer-events-none absolute inset-x-0 top-0 z-10 hidden aspect-square items-end sm:grid">
            <div className="bg-[var(--ink)] text-[var(--canvas)]">
              <QuickOffers tradeItemId={item.trade_item_id} compact />
            </div>
          </div>
        ) : null}
      </div>

      <div className={cn("min-w-0", isList ? "max-w-48" : "border-t border-[var(--hairline)] pt-2.5")}>
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
          <span className="price-pen text-[19px] font-semibold leading-tight text-[var(--ink)]">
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
      <div className={cn("relative", isList ? "col-span-2 flex justify-end" : "mt-1.5")}>
        <Dialog.Root open={compareOpen} onOpenChange={(open) => {
          setCompareOpen(open);
          setHovering(false);
          setShowQuickOffers(false);
        }}>
          <Dialog.Trigger
            aria-label={`Comparar precios de ${item.canonical_name}`}
            className="inline-flex min-h-9 cursor-pointer items-center gap-1.5 text-xs font-medium text-[var(--ink-muted)] underline-offset-4 hover:text-[var(--ink)] hover:underline"
          >
            <ChartNoAxesColumn className="size-3.5" aria-hidden="true" />
            Comparar precios
          </Dialog.Trigger>
          <ProductQuickModal item={item} />
        </Dialog.Root>
        {showQuickOffers && isList ? (
          <div className="pointer-events-none absolute bottom-full left-0 z-10 hidden w-72 max-w-full bg-[var(--ink)] text-[var(--canvas)] sm:block">
            <QuickOffers tradeItemId={item.trade_item_id} compact />
          </div>
        ) : null}
      </div>
    </article>
  );
}
