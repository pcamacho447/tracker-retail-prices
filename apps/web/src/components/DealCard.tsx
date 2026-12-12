import { Link } from "@tanstack/react-router";
import { Minus, Plus } from "lucide-react";

import type { AuditedDealItem, FakeDiscountHighlight } from "@/api/client";
import { ProductImage } from "@/components/ProductImage";
import { RetailerBadge } from "@/components/RetailerBadge";
import { Button } from "@/components/ui/button";
import { formatDropPct, formatPEN } from "@/lib/format";
import { useBasketStore } from "@/store/basketStore";

export function DealCard({ deal }: { deal: AuditedDealItem }) {
  const quantity = useBasketStore((state) => state.items[deal.trade_item_id]?.qty ?? 0);
  const addItem = useBasketStore((state) => state.addItem);
  const setQty = useBasketStore((state) => state.setQty);

  return (
    <article className="flex min-w-0 flex-col gap-3">
      <Link
        to="/producto/$tradeItemId"
        params={{ tradeItemId: deal.trade_item_id }}
        className="group flex flex-1 flex-col gap-2"
      >
        <ProductImage
          src={deal.image_thumb_url}
          alt=""
          className="aspect-square w-full rounded-sm"
        />
        <span className="text-sm leading-snug font-semibold text-ink group-hover:underline group-hover:underline-offset-4">
          {deal.canonical_name}
        </span>
      </Link>
      <RetailerBadge retailer={deal.retailer} />
      <div className="space-y-1">
        <div className="flex flex-wrap items-baseline gap-x-2">
          <p className="price-pen text-lg font-semibold text-ink">{formatPEN(deal.selling_price_cents)}</p>
          <span className="price-num text-xs font-semibold text-good">{formatDropPct(deal.drop_vs_median_pct)}</span>
        </div>
        <p className="price-num text-xs text-muted">
          Referencia 30d · {formatPEN(deal.ref_price_cents ?? deal.median_30d_cents)}
        </p>
        {deal.savings_vs_median_cents > 0 && (
          <p className="price-num text-xs font-medium text-good">Ahorras {formatPEN(deal.savings_vs_median_cents)}</p>
        )}
        {deal.availability_status === "out_of_stock" && (
          <p className="text-xs font-medium text-muted">Sin stock en esta cadena</p>
        )}
      </div>
      {quantity > 0 ? (
        <div className="flex items-center justify-between gap-1">
          <Button
            size="sm"
            variant="secondary"
            className="min-w-9 px-0"
            aria-label={`Disminuir cantidad de ${deal.canonical_name}`}
            onClick={() => setQty(deal.trade_item_id, quantity - 1)}
          >
            <Minus className="size-3.5" aria-hidden="true" />
          </Button>
          <span className="price-num min-w-6 text-center text-sm font-semibold">{quantity}</span>
          <Button
            size="sm"
            variant="secondary"
            className="min-w-9 px-0"
            aria-label={`Aumentar cantidad de ${deal.canonical_name}`}
            onClick={() => setQty(deal.trade_item_id, quantity + 1)}
          >
            <Plus className="size-3.5" aria-hidden="true" />
          </Button>
        </div>
      ) : (
        <Button
          size="sm"
          variant="secondary"
          className="w-full"
          onClick={() => addItem(deal.trade_item_id, 1, deal.canonical_name)}
        >
          + Lista
        </Button>
      )}
    </article>
  );
}

export function TrapRow({ trap }: { trap: FakeDiscountHighlight }) {
  const productParams = { tradeItemId: trap.trade_item_id };

  return (
    <article className="grid items-center gap-3 py-4 sm:gap-4 md:grid-cols-[4fr_3fr_2fr_auto]">
      <Link to="/producto/$tradeItemId" params={productParams} className="group flex min-w-0 items-center gap-3">
        <ProductImage src={trap.image_thumb_url} alt="" className="size-14 shrink-0 rounded-sm p-2" />
        <span className="flex min-w-0 flex-col gap-1">
          <RetailerBadge retailer={trap.retailer} />
          <span className="text-sm leading-snug font-semibold group-hover:underline group-hover:underline-offset-4">
            {trap.canonical_name}
          </span>
        </span>
      </Link>
      <div className="space-y-1 text-xs text-muted">
        <p className="font-mono-num font-bold text-bad">{Math.round(trap.advertised_discount_pct)}% anunciado</p>
        <p>Precio de lista {formatPEN(trap.list_price_cents)}</p>
      </div>
      <div className="space-y-1 md:text-right">
        <p className="price-pen text-base font-bold">{formatPEN(trap.selling_price_cents)}</p>
        <p className="price-num text-xs text-muted">
          {trap.median_30d_cents == null
            ? "Mediana 30d no disponible"
            : `Mediana 30d · ${formatPEN(trap.median_30d_cents)}`}
        </p>
      </div>
      <Link
        to="/producto/$tradeItemId"
        params={productParams}
        aria-label={`Comparar precios de ${trap.canonical_name}`}
        className="inline-flex min-h-9 w-fit items-center rounded-sm border border-border px-3 text-xs font-semibold hover:bg-ink hover:text-canvas md:justify-self-end"
      >
        Comparar precios
      </Link>
    </article>
  );
}
