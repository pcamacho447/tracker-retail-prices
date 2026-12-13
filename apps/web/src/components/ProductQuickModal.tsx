import { Dialog } from "@base-ui/react/dialog";
import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { ArrowUpRight, X } from "lucide-react";

import { fetchProductDetail, type TradeItemSummary } from "@/api/client";
import { Button } from "@/components/ui/button";
import { ALL_RETAILERS, formatPEN, RETAILER_META } from "@/lib/format";
import { cn } from "@/lib/utils";
import { cardsToApiList, useBasketStore } from "@/store/basketStore";

type QuickOffersProps = { tradeItemId: string; compact?: boolean };

export function QuickOffers({ tradeItemId, compact = false }: QuickOffersProps) {
  const cards = useBasketStore((state) => state.cards);
  const detail = useQuery({
    queryKey: ["product-detail", tradeItemId],
    queryFn: () => fetchProductDetail(tradeItemId),
    staleTime: 60_000,
  });

  if (detail.isPending) {
    return <p role="status" className="px-2 py-2 text-xs">Consultando precios…</p>;
  }
  if (detail.isError) {
    return (
      <div className="flex flex-wrap items-center gap-2 px-2 py-2 text-xs">
        <p>No pudimos consultar los precios.</p>
        {!compact ? <Button size="sm" variant="secondary" onClick={() => void detail.refetch()}>Reintentar</Button> : null}
      </div>
    );
  }

  const offers = new Map(detail.data.offers.map((offer) => [offer.retailer, offer]));
  const cardsHeld = cardsToApiList(cards);
  const comparisons = ALL_RETAILERS.map((retailer) => {
    const offer = offers.get(retailer);
    if (!offer || offer.availability_status === "out_of_stock") {
      return { retailer, offer, effectivePrice: null, appliedCard: null };
    }
    const useCard = cardsHeld.some((card) => card === offer.card_program) &&
      offer.card_price_cents != null && offer.card_price_cents > 0 && offer.card_price_cents < offer.selling_price_cents;
    return {
      retailer,
      offer,
      effectivePrice: useCard ? offer.card_price_cents : offer.selling_price_cents,
      appliedCard: useCard ? offer.card_program : null,
    };
  });
  const cheapestPrice = Math.min(...comparisons.map(({ effectivePrice }) => effectivePrice ?? Infinity));

  return (
    <dl className={cn(
      "divide-[var(--hairline)]",
      compact ? "grid grid-cols-4 gap-1 p-1.5 text-[10px]" : "divide-y border-y border-[var(--hairline)]",
    )}>
      {comparisons.map(({ retailer, offer, effectivePrice, appliedCard }) => {
        const meta = RETAILER_META[retailer];
        const price = effectivePrice != null ? formatPEN(effectivePrice) : offer ? "Sin stock" : "Sin oferta";
        const cheapest = effectivePrice === cheapestPrice;
        return (
          <div key={retailer} className={cn(
            "min-w-0",
            compact ? "text-center" : "flex flex-wrap items-baseline justify-between gap-2 py-3 text-sm",
          )}>
            <dt className="inline-flex max-w-full items-center gap-1.5 font-medium">
              <span className={cn("size-1.5 shrink-0 rounded-full", meta.dotClass)} aria-hidden="true" />
              {meta.label}
            </dt>
            <dd className={cn(
              "price-num font-semibold",
              !compact && "text-right",
              cheapest && "text-[var(--good)]",
              cheapest && compact && "rounded-sm bg-[var(--canvas)] px-0.5",
            )}>
              {price}
              {cheapest ? <span className="block">Menor precio</span> : null}
              {appliedCard ? <span className={cn("block font-normal", !compact && "text-xs")}>Con {appliedCard}</span> : null}
              {offer?.availability_status === "listed_unknown" ? (
                <span className={cn("block font-normal", !compact && "text-xs text-[var(--ink-muted)]")}>
                  {compact ? "Por confirmar" : "Stock sin confirmar"}
                </span>
              ) : null}
              {!compact && !appliedCard && effectivePrice != null && offer?.card_price_cents != null ? (
                <span className="block text-xs font-normal text-[var(--ink-muted)]">
                  {formatPEN(offer.card_price_cents)} con {offer.card_program ?? "tarjeta"}
                </span>
              ) : null}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

export function ProductQuickModal({ item }: { item: TradeItemSummary }) {
  return (
    <Dialog.Portal>
      <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/25" />
      <Dialog.Popup className="fixed left-1/2 top-1/2 z-50 max-h-[85dvh] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto border border-[var(--hairline-strong)] bg-[var(--canvas)] p-5 sm:p-7">
        <div className="mb-5 flex items-start justify-between gap-3">
          <div>
            <Dialog.Description className="text-xs font-medium uppercase tracking-wide text-[var(--ink-muted)]">Comparación por supermercado</Dialog.Description>
            <Dialog.Title className="mt-1 text-xl font-extrabold text-[var(--ink)] sm:text-2xl">{item.canonical_name}</Dialog.Title>
          </div>
          <Dialog.Close aria-label="Cerrar comparación" className="flex size-11 shrink-0 cursor-pointer items-center justify-center text-[var(--ink)] hover:bg-[var(--surface-subtle)]">
            <X className="size-4" aria-hidden="true" />
          </Dialog.Close>
        </div>
        <QuickOffers tradeItemId={item.trade_item_id} />
        <Dialog.Close
          render={<Link to="/producto/$tradeItemId" params={{ tradeItemId: item.trade_item_id }} />}
          nativeButton={false}
          className="mt-4 inline-flex min-h-11 items-center gap-1.5 text-sm font-semibold text-[var(--ink)] underline underline-offset-4"
        >
          Ver ficha e historial <ArrowUpRight className="size-4" aria-hidden="true" />
        </Dialog.Close>
      </Dialog.Popup>
    </Dialog.Portal>
  );
}
