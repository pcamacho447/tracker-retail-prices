import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { ArrowLeft, ExternalLink, Minus, Plus } from "lucide-react";
import { lazy, Suspense } from "react";

import {
  fetchProductDetail,
  fetchProductEquivalents,
  type OfferDetail,
} from "@/api/client";
import { ProductImage } from "@/components/ProductImage";
import { RetailerBadge } from "@/components/RetailerBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { InfoPopover } from "@/components/ui/info-popover";
import { formatPEN, formatUnitPrice } from "@/lib/format";
import { DEFAULT_HOME_SEARCH } from "@/router";
import { useBasketStore } from "@/store/basketStore";

const PriceHistoryChart = lazy(() => import("@/components/PriceHistoryChart"));

function AvailabilityCell({ status }: { status: OfferDetail["availability_status"] }) {
  if (status === "in_stock") {
    return <Badge className="bg-[#DCFCE7] text-[#15803D]">En stock</Badge>;
  }
  if (status === "out_of_stock") {
    return <Badge className="bg-slate-200 text-[#475569]">Sin stock</Badge>;
  }
  return (
    <div className="inline-flex items-center gap-1">
      <Badge className="bg-amber-100 text-[#B45309]">Stock sin confirmar</Badge>
      <InfoPopover label="Información sobre stock online sin confirmar">
        Tottus no reporta disponibilidad exacta en línea en este catálogo. El precio es válido, pero verifica stock antes de comprar.
      </InfoPopover>
    </div>
  );
}

export function ProductDetailPage() {
  const { tradeItemId } = useParams({ from: "/producto/$tradeItemId" });
  const qtyInBasket = useBasketStore((s) => s.items[tradeItemId]?.qty ?? 0);
  const addItem = useBasketStore((s) => s.addItem);
  const setQty = useBasketStore((s) => s.setQty);

  const detailQuery = useQuery({
    queryKey: ["product-detail", tradeItemId],
    queryFn: () => fetchProductDetail(tradeItemId),
  });

  const equivalentsQuery = useQuery({
    queryKey: ["product-equivalents", tradeItemId],
    queryFn: () => fetchProductEquivalents(tradeItemId),
    enabled: Boolean(detailQuery.data),
  });

  if (detailQuery.isLoading) {
    return <p className="py-12 text-center text-sm text-[#475569]">Cargando producto...</p>;
  }

  if (detailQuery.isError || !detailQuery.data) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-center">
        <p className="text-base font-semibold text-[#0F172A]">
          No pudimos encontrar este producto.
        </p>
        <Link to="/" search={DEFAULT_HOME_SEARCH} className="mt-4 inline-block text-sm font-medium text-[#0F766E] underline">
          Volver al buscador
        </Link>
      </div>
    );
  }

  const product = detailQuery.data;
  const resolvedId = product.trade_item_id;
  const resolvedQty = useBasketStore.getState().items[resolvedId]?.qty ?? qtyInBasket;
  const minSelling = Math.min(...product.offers.map((o) => o.selling_price_cents));

  return (
    <div className="space-y-6">
      <div>
        <Link
          to="/"
          search={DEFAULT_HOME_SEARCH}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-[#475569] hover:text-[#0F172A]"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          <span>Volver a explorar</span>
        </Link>
      </div>

      <section className="grid grid-cols-1 gap-6 rounded-2xl border border-slate-200 bg-white p-4 sm:p-6 md:grid-cols-[260px_1fr]">
        <ProductImage
          src={product.image_thumb_url ?? product.image_url}
          fallbackUrls={product.fallback_image_urls}
          departmentSlug={product.department_slug}
          alt={product.canonical_name}
          className="border border-slate-100"
        />

        <div className="flex flex-col justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Badge className="bg-slate-100 text-[#0F172A]">
                {product.department_label}
              </Badge>
              {product.primary_gtin ? (
                <span className="text-xs text-[#475569] tabular-nums">
                  EAN {product.primary_gtin}
                </span>
              ) : null}
            </div>
            <h1 className="mt-2 text-xl font-bold text-[#0F172A] sm:text-2xl">
              {product.canonical_name}
            </h1>
            {product.brand ? (
              <p className="mt-1 text-sm text-[#475569]">{product.brand}</p>
            ) : null}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-slate-100 pt-4">
            <div>
              <p className="text-xs text-[#475569]">Mejor precio normal</p>
              <p className="text-2xl font-bold text-[#0F172A] tabular-nums">
                {formatPEN(minSelling)}
              </p>
            </div>

            {resolvedQty > 0 ? (
              <div className="flex items-center gap-2">
                <Button
                  size="icon"
                  variant="secondary"
                  aria-label="Disminuir cantidad"
                  onClick={() => setQty(resolvedId, resolvedQty - 1)}
                >
                  <Minus className="h-4 w-4" aria-hidden="true" />
                </Button>
                <span className="min-w-8 text-center text-base font-bold tabular-nums">
                  {resolvedQty}
                </span>
                <Button
                  size="icon"
                  variant="secondary"
                  aria-label="Aumentar cantidad"
                  onClick={() => setQty(resolvedId, resolvedQty + 1)}
                >
                  <Plus className="h-4 w-4" aria-hidden="true" />
                </Button>
              </div>
            ) : (
              <Button onClick={() => addItem(resolvedId, 1)}>
                <Plus className="h-4 w-4" aria-hidden="true" />
                <span>Añadir a Mi Lista</span>
              </Button>
            )}
          </div>
        </div>
      </section>

      <section aria-label="Comparativa por supermercado" className="space-y-3">
        <h2 className="text-lg font-bold text-[#0F172A]">
          Comparativa por supermercado
        </h2>

        {/* Mobile stacked cards (<640px) */}
        <div className="space-y-3 sm:hidden">
          {product.offers.map((offer) => {
            const unitStr = formatUnitPrice(offer.unit_price_pen, offer.unit_measure);
            return (
              <article
                key={offer.retailer}
                className="rounded-xl border border-slate-200 bg-white p-4 space-y-2.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <RetailerBadge retailer={offer.retailer} />
                  <AvailabilityCell status={offer.availability_status} />
                </div>
                <div className="flex items-baseline justify-between tabular-nums">
                  <div>
                    <span className="text-xl font-bold text-[#0F172A]">
                      {formatPEN(offer.selling_price_cents)}
                    </span>
                    {offer.median_30d_cents != null ? (
                      <p className="text-[11px] text-[#475569]">
                        Mediana 30d: {formatPEN(offer.median_30d_cents)}
                        {offer.delta_vs_median_30d_pct != null &&
                        Math.abs(offer.delta_vs_median_30d_pct) >= 1
                          ? ` (${offer.delta_vs_median_30d_pct > 0 ? "+" : ""}${Math.round(offer.delta_vs_median_30d_pct)}%)`
                          : ""}
                      </p>
                    ) : null}
                  </div>
                  {unitStr ? (
                    <span className="text-xs text-[#475569]">{unitStr}</span>
                  ) : null}
                </div>
                {offer.card_price_cents != null ? (
                  <p className="text-xs font-medium text-[#0F766E] tabular-nums">
                    Tarjeta {offer.card_program}: {formatPEN(offer.card_price_cents)}
                  </p>
                ) : null}
                {offer.promo_effective_unit_cents != null ? (
                  <p className="text-xs font-medium text-[#15803D] tabular-nums">
                    Promo {offer.promo_type}: {formatPEN(offer.promo_effective_unit_cents)} c/u
                  </p>
                ) : null}
                {offer.product_url ? (
                  <a
                    href={offer.product_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex min-h-11 w-full items-center justify-center gap-1.5 rounded-lg border border-slate-300 text-sm font-medium text-[#0F172A] hover:bg-slate-50"
                  >
                    <span>Ir a tienda</span>
                    <ExternalLink className="h-4 w-4" aria-hidden="true" />
                  </a>
                ) : null}
              </article>
            );
          })}
        </div>

        {/* Desktop/Tablet table (>=640px) */}
        <div className="hidden overflow-x-auto rounded-xl border border-slate-200 bg-white sm:block">
          <table className="w-full border-collapse text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-xs uppercase text-[#475569]">
              <tr>
                <th scope="col" className="px-4 py-3">Supermercado</th>
                <th scope="col" className="px-4 py-3">Precio normal</th>
                <th scope="col" className="px-4 py-3">Tarjeta / Promo</th>
                <th scope="col" className="px-4 py-3">Precio unitario</th>
                <th scope="col" className="px-4 py-3">Disponibilidad</th>
                <th scope="col" className="px-4 py-3 text-right">Enlace</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {product.offers.map((offer) => {
                const unitStr = formatUnitPrice(offer.unit_price_pen, offer.unit_measure);
                return (
                  <tr key={offer.retailer}>
                    <td className="px-4 py-3">
                      <RetailerBadge retailer={offer.retailer} />
                    </td>
                    <td className="px-4 py-3 tabular-nums">
                      <div className="font-bold text-[#0F172A]">
                        {formatPEN(offer.selling_price_cents)}
                      </div>
                      {offer.median_30d_cents != null ? (
                        <div className="text-[11px] text-[#475569]">
                          Mediana 30d: {formatPEN(offer.median_30d_cents)}
                          {offer.delta_vs_median_30d_pct != null &&
                          Math.abs(offer.delta_vs_median_30d_pct) >= 1
                            ? ` (${offer.delta_vs_median_30d_pct > 0 ? "+" : ""}${Math.round(offer.delta_vs_median_30d_pct)}%)`
                            : ""}
                        </div>
                      ) : null}
                    </td>
                    <td className="px-4 py-3 tabular-nums">
                      {offer.card_price_cents != null ? (
                        <div className="text-xs font-medium text-[#0F766E]">
                          {offer.card_program}: {formatPEN(offer.card_price_cents)}
                        </div>
                      ) : null}
                      {offer.promo_effective_unit_cents != null ? (
                        <div className="text-xs font-medium text-[#15803D]">
                          {offer.promo_type}: {formatPEN(offer.promo_effective_unit_cents)} c/u
                        </div>
                      ) : null}
                      {offer.card_price_cents == null && offer.promo_effective_unit_cents == null ? (
                        <span className="text-xs text-[#475569]">—</span>
                      ) : null}
                    </td>
                    <td className="px-4 py-3 text-xs text-[#475569] tabular-nums">
                      {unitStr ?? "—"}
                    </td>
                    <td className="px-4 py-3">
                      <AvailabilityCell status={offer.availability_status} />
                    </td>
                    <td className="px-4 py-3 text-right">
                      {offer.product_url ? (
                        <a
                          href={offer.product_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 font-medium text-[#0F766E] hover:underline"
                        >
                          <span>Ir a tienda</span>
                          <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                        </a>
                      ) : (
                        <span className="text-xs text-[#475569]">—</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <Suspense
        fallback={
          <div className="rounded-xl border border-slate-200 bg-white p-6 text-center text-sm text-[#475569]">
            Cargando gráfica histórica...
          </div>
        }
      >
        <PriceHistoryChart tradeItemId={resolvedId} offers={product.offers} />
      </Suspense>

      {equivalentsQuery.data && equivalentsQuery.data.items.length > 0 ? (
        <section
          aria-label="Equivalentes por precio unitario"
          className="rounded-xl border border-slate-200 bg-white p-4 sm:p-6"
        >
          <h2 className="text-lg font-bold text-[#0F172A]">
            Equivalentes más baratos
          </h2>
          {equivalentsQuery.data.group_description ? (
            <p className="mt-0.5 text-xs text-[#475569]">
              {equivalentsQuery.data.group_description} (unidad: {equivalentsQuery.data.comparison_unit})
            </p>
          ) : null}
          <div className="mt-4 divide-y divide-slate-100">
            {equivalentsQuery.data.items.slice(0, 6).map((eq) => (
              <div
                key={`${eq.trade_item_id}-${eq.retailer}`}
                className="flex flex-wrap items-center justify-between gap-3 py-2.5"
              >
                <div className="flex min-w-0 items-center gap-3">
                  <RetailerBadge retailer={eq.retailer} />
                  <Link
                    to="/producto/$tradeItemId"
                    params={{ tradeItemId: eq.trade_item_id }}
                    className="truncate text-sm font-medium text-[#0F172A] hover:text-[#0F766E]"
                  >
                    {eq.canonical_name}
                  </Link>
                </div>
                <div className="flex items-center gap-3 tabular-nums">
                  <span className="text-sm font-bold text-[#0F172A]">
                    {formatPEN(eq.selling_price_cents)}
                  </span>
                  <span className="text-xs text-[#475569]">
                    S/ {eq.unit_price_pen.toFixed(2)}/{equivalentsQuery.data?.comparison_unit}
                  </span>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => addItem(eq.trade_item_id, 1)}
                  >
                    + Lista
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </section>
      ) : null}
    </div>
  );
}
