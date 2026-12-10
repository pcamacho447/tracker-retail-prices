import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import {
  AlertTriangle,
  ArrowLeft,
  Bell,
  ExternalLink,
  Heart,
  Minus,
  Plus,
  Share2,
} from "lucide-react";
import { lazy, Suspense, useMemo, useState } from "react";

import {
  fetchProductDetail,
  fetchProductEquivalents,
  type OfferDetail,
} from "@/api/client";
import { AdSlot } from "@/components/AdSlot";
import { PriceAlertModal } from "@/components/PriceAlertModal";
import { ProductImage } from "@/components/ProductImage";
import { RetailerBadge } from "@/components/RetailerBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { InfoPopover } from "@/components/ui/info-popover";
import { formatDateShort, formatPEN, formatUnitPrice, RETAILER_META } from "@/lib/format";
import { buildProductJsonLd, getSiteOrigin, useDocumentMeta } from "@/lib/seo";
import { DEFAULT_HOME_SEARCH } from "@/router";
import { useAlertsStore } from "@/store/alertsStore";
import { useBasketStore } from "@/store/basketStore";
import { useFavoritesStore } from "@/store/favoritesStore";

const PriceHistoryChart = lazy(() => import("@/components/PriceHistoryChart"));

function getOfferEffectiveCents(offer: OfferDetail): number {
  return Math.min(
    offer.selling_price_cents,
    offer.card_price_cents ?? Infinity,
    offer.promo_effective_unit_cents ?? Infinity,
  );
}

function AvailabilityCell({ status }: { status: OfferDetail["availability_status"] }) {
  if (status === "in_stock") {
    return (
      <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#111827]">
        <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-600" aria-hidden="true" />
        <span>En stock</span>
      </span>
    );
  }
  if (status === "out_of_stock") {
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-[#6B7280]">
        <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-neutral-300" aria-hidden="true" />
        <span>Sin stock</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 text-xs font-medium text-[#92400E]">
      <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-amber-500" aria-hidden="true" />
      <span>Sin confirmar</span>
      <InfoPopover
        label="Información sobre stock online sin confirmar"
        className="-my-3 -ml-1.5 -mr-2"
      >
        Tottus no reporta disponibilidad exacta en línea en este catálogo. El precio es válido, pero verifica stock antes de comprar.
      </InfoPopover>
    </span>
  );
}

export function ProductDetailPage() {
  const { tradeItemId } = useParams({ from: "/producto/$tradeItemId" });
  const addItem = useBasketStore((s) => s.addItem);
  const setQty = useBasketStore((s) => s.setQty);

  const detailQuery = useQuery({
    queryKey: ["product-detail", tradeItemId],
    queryFn: () => fetchProductDetail(tradeItemId),
  });

  const resolvedKey = detailQuery.data?.trade_item_id ?? tradeItemId;
  const resolvedQty = useBasketStore((s) => s.items[resolvedKey]?.qty ?? 0);
  const isFav = useFavoritesStore((s) => Boolean(s.items[resolvedKey]));
  const toggleFavorite = useFavoritesStore((s) => s.toggleFavorite);
  const allAlerts = useAlertsStore((s) => s.alerts);
  const productAlerts = useMemo(
    () => allAlerts.filter((a) => a.tradeItemId === resolvedKey),
    [allAlerts, resolvedKey],
  );
  const activeAlert = productAlerts[productAlerts.length - 1];

  const [alertModalOpen, setAlertModalOpen] = useState(false);
  const [alertInitialCents, setAlertInitialCents] = useState<number | undefined>(undefined);

  const equivalentsQuery = useQuery({
    queryKey: ["product-equivalents", tradeItemId],
    queryFn: () => fetchProductEquivalents(tradeItemId),
    enabled: Boolean(detailQuery.data),
  });

  const loadedProduct = detailQuery.data;
  const loadedMinSelling =
    loadedProduct && loadedProduct.offers.length > 0
      ? Math.min(...loadedProduct.offers.map((o) => o.selling_price_cents))
      : 0;
  const loadedRetailersCount = loadedProduct
    ? new Set(loadedProduct.offers.map((o) => o.retailer)).size
    : 0;
  const loadedOgImage =
    loadedProduct?.image_url ??
    loadedProduct?.image_thumb_url ??
    loadedProduct?.fallback_image_urls[0] ??
    null;

  useDocumentMeta({
    title: loadedProduct
      ? `${loadedProduct.canonical_name} desde ${formatPEN(loadedMinSelling)}`
      : detailQuery.isError
        ? "Producto no encontrado"
        : "Cargando producto",
    description: loadedProduct
      ? `Compara ${loadedProduct.canonical_name} en ${loadedRetailersCount} ${loadedRetailersCount === 1 ? "supermercado" : "supermercados"} del Perú desde ${formatPEN(loadedMinSelling)}. Revisa su historial de 30 días en CanastaPE.`
      : "Compara precios reales por supermercado en Perú.",
    canonicalPath: `/producto/${encodeURIComponent(loadedProduct?.trade_item_id ?? tradeItemId)}`,
    ogImage: loadedOgImage,
    jsonLd: loadedProduct ? buildProductJsonLd(loadedProduct, getSiteOrigin()) : null,
  });

  if (detailQuery.isLoading) {
    return <p className="py-16 text-center text-sm text-[#6B7280]">Cargando producto...</p>;
  }

  if (detailQuery.isError || !detailQuery.data) {
    return (
      <div className="py-16 text-center">
        <p className="text-base font-semibold text-[#111827]">
          No pudimos encontrar este producto.
        </p>
        <Link
          to="/"
          search={DEFAULT_HOME_SEARCH}
          className="mt-4 inline-block text-sm font-medium text-[#0F3D36] underline"
        >
          Volver al buscador
        </Link>
      </div>
    );
  }

  const product = detailQuery.data;
  const resolvedId = product.trade_item_id;
  const sortedOffers = [...product.offers].sort(
    (a, b) =>
      getOfferEffectiveCents(a) - getOfferEffectiveCents(b) ||
      a.selling_price_cents - b.selling_price_cents,
  );
  const bestAvailableOffer = sortedOffers.find(
    (o) => o.availability_status !== "out_of_stock",
  );
  const minSelling =
    sortedOffers.length > 0
      ? Math.min(...sortedOffers.map((o) => o.selling_price_cents))
      : 0;

  const hasFakeDiscount = sortedOffers.some((o) => o.is_fake_discount === true);
  const verdictTarget = bestAvailableOffer ?? sortedOffers[0];
  const hasGoodDrop =
    verdictTarget?.delta_vs_median_30d_pct != null &&
    verdictTarget.delta_vs_median_30d_pct <= -5;
  const hasMedianData = sortedOffers.some((o) => o.median_30d_cents != null);

  const min30dCandidates = sortedOffers
    .map((o) => o.prev_min_30d_cents)
    .filter((v): v is number => typeof v === "number" && Number.isFinite(v) && v > 0);
  const min30dCents = min30dCandidates.length > 0 ? Math.min(...min30dCandidates) : null;
  const availableRetailers = Array.from(new Set(sortedOffers.map((o) => o.retailer)));
  const shareUrl =
    typeof window !== "undefined"
      ? `${window.location.origin}/producto/${encodeURIComponent(resolvedId)}`
      : `/producto/${encodeURIComponent(resolvedId)}`;
  const shareText = `Mira el precio de ${product.canonical_name}: desde ${formatPEN(minSelling)} en CanastaPE ${shareUrl}`;
  const whatsappHref = `https://wa.me/?text=${encodeURIComponent(shareText)}`;
  const stickyOffer = bestAvailableOffer ?? sortedOffers[0];

  return (
    <div className="space-y-10 pb-20 sm:space-y-14 sm:pb-0">
      <div>
        <Link
          to="/"
          search={DEFAULT_HOME_SEARCH}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-[#6B7280] transition-colors hover:text-[#111827]"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          <span>Volver a explorar</span>
        </Link>
      </div>

      <section className="grid grid-cols-1 gap-8 border-b border-neutral-200/70 pb-10 md:grid-cols-[300px_1fr] md:gap-12 lg:grid-cols-[340px_1fr]">
        <ProductImage
          src={product.image_thumb_url ?? product.image_url}
          fallbackUrls={product.fallback_image_urls}
          departmentSlug={product.department_slug}
          alt={product.canonical_name}
          className="p-6 sm:p-8"
        />

        <div className="flex flex-col justify-between gap-6">
          <div>
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-[#6B7280]">
              <span>{product.department_label}</span>
              {product.primary_gtin ? (
                <>
                  <span aria-hidden="true">·</span>
                  <span className="tabular-nums">EAN {product.primary_gtin}</span>
                </>
              ) : null}
              <span aria-hidden="true">·</span>
              <span>Actualizado {formatDateShort(product.data_dt)}</span>
              {hasFakeDiscount ? (
                <>
                  <span aria-hidden="true">·</span>
                  <span className="inline-flex items-center gap-1 font-medium text-rose-700">
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    <span>Posible oferta inflada detectada</span>
                  </span>
                </>
              ) : hasGoodDrop ? (
                <>
                  <span aria-hidden="true">·</span>
                  <span className="inline-flex items-center gap-1.5 font-medium text-[#065F46]">
                    <span className="h-1.5 w-1.5 rounded-full bg-[#065F46]" aria-hidden="true" />
                    <span>Buen momento para comprar</span>
                  </span>
                </>
              ) : hasMedianData ? (
                <>
                  <span aria-hidden="true">·</span>
                  <span>Precio dentro de su rango habitual</span>
                </>
              ) : null}
            </div>

            <div className="mt-3 flex items-start justify-between gap-4">
              <div className="min-w-0">
                <h1 className="text-2xl font-semibold tracking-tight text-[#111827] sm:text-3xl">
                  {product.canonical_name}
                </h1>
                {product.brand ? (
                  <p className="mt-1 text-sm text-[#6B7280]">{product.brand}</p>
                ) : null}
              </div>

              <div className="flex shrink-0 items-center gap-1">
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="min-h-11 min-w-11"
                  aria-pressed={isFav}
                  aria-label={isFav ? "Quitar de favoritos" : "Guardar en favoritos"}
                  onClick={() =>
                    toggleFavorite({
                      tradeItemId: resolvedId,
                      name: product.canonical_name,
                      imageThumbUrl: product.image_thumb_url ?? product.image_url,
                      departmentSlug: product.department_slug,
                    })
                  }
                >
                  <Heart
                    className={isFav ? "h-4 w-4 fill-current text-rose-600" : "h-4 w-4"}
                    aria-hidden="true"
                  />
                </Button>

                <a
                  href={whatsappHref}
                  target="_blank"
                  rel="noopener noreferrer"
                  aria-label="Compartir por WhatsApp"
                  className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg text-[#4B5563] transition-colors hover:bg-neutral-100 hover:text-[#111827]"
                >
                  <Share2 className="h-4 w-4" aria-hidden="true" />
                </a>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-end justify-between gap-6 border-t border-neutral-100 pt-6">
            <div>
              <p className="text-xs text-[#6B7280]">Mejor precio normal</p>
              <p className="price-pen mt-1 flex items-baseline text-3xl font-semibold tracking-tight text-[#111827] sm:text-4xl">
                <span className="mr-1.5 text-lg font-normal text-[#6B7280]">S/</span>
                <span>{formatPEN(minSelling).replace(/^S\/\s*/, "")}</span>
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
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
                  <span className="min-w-8 text-center text-base font-semibold tabular-nums text-[#111827]">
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
                <Button onClick={() => addItem(resolvedId, 1, product.canonical_name)}>
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  <span>Añadir a Mi Lista</span>
                </Button>
              )}

              {activeAlert ? (
                <Button
                  type="button"
                  variant="secondary"
                  className="min-h-11 bg-emerald-50/80 text-[#065F46] hover:bg-emerald-100/70"
                  onClick={() => {
                    setAlertInitialCents(undefined);
                    setAlertModalOpen(true);
                  }}
                >
                  <Bell className="h-4 w-4" aria-hidden="true" />
                  <span className="price-pen">Alerta: {formatPEN(activeAlert.targetPriceCents)}</span>
                </Button>
              ) : (
                <Button
                  type="button"
                  variant="secondary"
                  className="min-h-11"
                  onClick={() => {
                    setAlertInitialCents(undefined);
                    setAlertModalOpen(true);
                  }}
                >
                  <Bell className="h-4 w-4" aria-hidden="true" />
                  <span>Crear alerta</span>
                </Button>
              )}
            </div>
          </div>
        </div>
      </section>

      <section aria-label="Comparativa por supermercado" className="space-y-4">
        <h2 className="text-lg font-semibold tracking-tight text-[#111827]">
          Comparativa por supermercado
        </h2>

        {/* Mobile stacked rows (<640px) */}
        <div className="divide-y divide-neutral-100 border-y border-neutral-200/70 sm:hidden">
          {sortedOffers.map((offer) => {
            const unitStr = formatUnitPrice(offer.unit_price_pen, offer.unit_measure);
            const isBest = bestAvailableOffer?.retailer === offer.retailer;
            const diffCents = offer.selling_price_cents - minSelling;
            return (
              <article
                key={offer.retailer}
                className={
                  isBest
                    ? "space-y-2.5 -mx-4 bg-emerald-50/40 px-4 py-4"
                    : "space-y-2.5 py-4"
                }
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <RetailerBadge retailer={offer.retailer} />
                    {isBest ? (
                      <span className="text-xs font-medium text-[#065F46]">
                        Mejor precio
                      </span>
                    ) : null}
                  </div>
                  <AvailabilityCell status={offer.availability_status} />
                </div>
                <div className="flex items-baseline justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-baseline gap-2">
                      <span className="price-pen text-xl font-semibold text-[#111827]">
                        <span className="mr-0.5 text-sm font-normal text-[#6B7280]">S/</span>
                        {formatPEN(offer.selling_price_cents).replace(/^S\/\s*/, "")}
                      </span>
                      {offer.list_price_cents != null &&
                      offer.list_price_cents > offer.selling_price_cents ? (
                        <span className="price-pen text-xs text-[#6B7280] line-through">
                          {formatPEN(offer.list_price_cents)}
                        </span>
                      ) : null}
                      {diffCents > 0 ? (
                        <span className="price-pen text-xs text-[#6B7280]">
                          +{formatPEN(diffCents)}
                        </span>
                      ) : null}
                      {offer.is_fake_discount ? (
                        <span className="inline-flex items-center gap-0.5 text-[11px] font-medium text-rose-700">
                          <span>Oferta inflada</span>
                          <InfoPopover
                            label={`Detalle de oferta inflada en ${RETAILER_META[offer.retailer].label}`}
                            className="-my-3 -ml-1 -mr-2 text-rose-700 hover:bg-rose-50 hover:text-rose-800"
                          >
                            El descuento anunciado sobre el precio de lista no representa una rebaja real frente a su mediana de los últimos 30 días.
                          </InfoPopover>
                        </span>
                      ) : null}
                    </div>
                    {offer.median_30d_cents != null ? (
                      <p className="price-pen mt-0.5 text-[11px] text-[#6B7280]">
                        Mediana 30d: {formatPEN(offer.median_30d_cents)}
                        {offer.delta_vs_median_30d_pct != null &&
                        Math.abs(offer.delta_vs_median_30d_pct) >= 1
                          ? ` (${offer.delta_vs_median_30d_pct > 0 ? "+" : ""}${Math.round(offer.delta_vs_median_30d_pct)}%)`
                          : ""}
                      </p>
                    ) : null}
                  </div>
                  {unitStr ? (
                    <span className="text-xs text-[#6B7280] tabular-nums">{unitStr}</span>
                  ) : null}
                </div>
                {offer.card_price_cents != null ? (
                  <p className="price-pen text-xs font-medium text-[#111827]">
                    <span className="text-[#6B7280]">Tarjeta {offer.card_program}: </span>
                    {formatPEN(offer.card_price_cents)}
                  </p>
                ) : null}
                {offer.promo_effective_unit_cents != null ? (
                  <p className="price-pen text-xs font-medium text-[#92400E]">
                    Promo {offer.promo_type}: {formatPEN(offer.promo_effective_unit_cents)} c/u
                  </p>
                ) : null}
                {offer.product_url ? (
                  <a
                    href={offer.product_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex min-h-10 items-center gap-1.5 text-xs font-medium text-[#6B7280] transition-colors hover:text-[#111827]"
                  >
                    <span>Ir a tienda</span>
                    <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                  </a>
                ) : null}
              </article>
            );
          })}
        </div>

        {/* Desktop/Tablet table (>=640px) */}
        <div className="hidden overflow-x-auto sm:block">
          <table className="w-full border-collapse text-left text-sm">
            <thead className="border-b border-neutral-200/70 text-[11px] font-medium uppercase tracking-wider text-[#6B7280]">
              <tr>
                <th scope="col" className="py-3 pr-4 text-left font-medium">Supermercado</th>
                <th scope="col" className="px-4 py-3 text-right font-medium">Precio normal</th>
                <th scope="col" className="px-4 py-3 text-left font-medium">Tarjeta / Promo</th>
                <th scope="col" className="px-4 py-3 text-right font-medium">Precio unitario</th>
                <th scope="col" className="px-4 py-3 text-left font-medium">Disponibilidad</th>
                <th scope="col" className="py-3 pl-4 text-right font-medium">Enlace</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-100">
              {sortedOffers.map((offer) => {
                const unitStr = formatUnitPrice(offer.unit_price_pen, offer.unit_measure);
                const isBest = bestAvailableOffer?.retailer === offer.retailer;
                const diffCents = offer.selling_price_cents - minSelling;
                return (
                  <tr
                    key={offer.retailer}
                    className={
                      isBest
                        ? "group h-16 bg-emerald-50/40 transition-colors hover:bg-emerald-50/60"
                        : "group h-16 transition-colors hover:bg-neutral-50/70"
                    }
                  >
                    <td className="py-2.5 pr-4 align-middle">
                      <div className="flex flex-wrap items-center gap-2">
                        <RetailerBadge retailer={offer.retailer} />
                        {isBest ? (
                          <span className="text-xs font-medium text-[#065F46]">
                            Mejor precio
                          </span>
                        ) : null}
                      </div>
                    </td>
                    <td className="px-4 py-2.5 text-right align-middle tabular-nums">
                      <div className="flex items-center justify-end gap-2 whitespace-nowrap">
                        {offer.is_fake_discount ? (
                          <span className="inline-flex items-center gap-0.5 text-[11px] font-medium text-rose-700">
                            <span>Oferta inflada</span>
                            <InfoPopover
                              label={`Detalle de oferta inflada en ${RETAILER_META[offer.retailer].label}`}
                              className="-my-3 -ml-1.5 -mr-1 text-rose-700 hover:bg-rose-50 hover:text-rose-800"
                            >
                              El descuento anunciado sobre el precio de lista no representa una rebaja real frente a su mediana de los últimos 30 días.
                            </InfoPopover>
                          </span>
                        ) : null}
                        {offer.list_price_cents != null &&
                        offer.list_price_cents > offer.selling_price_cents ? (
                          <span className="price-pen text-xs text-[#6B7280] line-through">
                            {formatPEN(offer.list_price_cents)}
                          </span>
                        ) : null}
                        <span className="price-pen text-sm font-semibold text-[#111827]">
                          <span className="mr-0.5 text-xs font-normal text-[#6B7280]">S/</span>
                          {formatPEN(offer.selling_price_cents).replace(/^S\/\s*/, "")}
                        </span>
                      </div>
                      {(diffCents > 0 || offer.median_30d_cents != null) ? (
                        <div className="mt-0.5 flex items-center justify-end gap-2 text-[11px] text-[#6B7280] whitespace-nowrap">
                          {diffCents > 0 ? (
                            <span className="price-pen">+{formatPEN(diffCents)}</span>
                          ) : null}
                          {offer.median_30d_cents != null ? (
                            <span className="price-pen">
                              Mediana 30d: {formatPEN(offer.median_30d_cents)}
                              {offer.delta_vs_median_30d_pct != null &&
                              Math.abs(offer.delta_vs_median_30d_pct) >= 1
                                ? ` (${offer.delta_vs_median_30d_pct > 0 ? "+" : ""}${Math.round(offer.delta_vs_median_30d_pct)}%)`
                                : ""}
                            </span>
                          ) : null}
                        </div>
                      ) : null}
                    </td>
                    <td className="px-4 py-2.5 align-middle">
                      {offer.card_price_cents != null ? (
                        <div className="price-pen text-xs font-medium text-[#111827]">
                          <span className="text-[#6B7280]">{offer.card_program}: </span>
                          {formatPEN(offer.card_price_cents)}
                        </div>
                      ) : null}
                      {offer.promo_effective_unit_cents != null ? (
                        <div className="price-pen text-xs font-medium text-[#92400E]">
                          {offer.promo_type}: {formatPEN(offer.promo_effective_unit_cents)} c/u
                        </div>
                      ) : null}
                      {offer.card_price_cents == null && offer.promo_effective_unit_cents == null ? (
                        <span className="text-xs text-[#6B7280]">—</span>
                      ) : null}
                    </td>
                    <td className="px-4 py-2.5 text-right align-middle text-xs text-[#6B7280] tabular-nums">
                      {unitStr ?? "—"}
                    </td>
                    <td className="px-4 py-2.5 align-middle">
                      <AvailabilityCell status={offer.availability_status} />
                    </td>
                    <td className="py-2.5 pl-4 text-right align-middle">
                      {offer.product_url ? (
                        <a
                          href={offer.product_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center justify-end gap-1 text-xs font-medium text-[#6B7280] transition-colors group-hover:text-[#111827] hover:text-[#0F3D36]"
                        >
                          <span>Ir a tienda</span>
                          <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                        </a>
                      ) : (
                        <span className="text-xs text-[#6B7280]">—</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {product.offers.length > 0 ? (
        <AdSlot slotId="product-mid-detail" variant="mid-detail" />
      ) : null}

      <Suspense
        fallback={
          <div className="border-t border-neutral-200/70 pt-10 text-center text-sm text-[#6B7280]">
            Cargando gráfica histórica...
          </div>
        }
      >
        <PriceHistoryChart
          tradeItemId={resolvedId}
          offers={product.offers}
          onRequestAlert={(suggested) => {
            setAlertInitialCents(suggested);
            setAlertModalOpen(true);
          }}
        />
      </Suspense>

      {equivalentsQuery.data && equivalentsQuery.data.items.length > 0 ? (
        <section
          aria-label="Equivalentes por precio unitario"
          className="border-t border-neutral-200/70 pt-10"
        >
          <h2 className="text-lg font-semibold tracking-tight text-[#111827]">
            Equivalentes más baratos
          </h2>
          {equivalentsQuery.data.group_description ? (
            <p className="mt-0.5 text-xs text-[#6B7280]">
              {equivalentsQuery.data.group_description} (unidad: {equivalentsQuery.data.comparison_unit})
            </p>
          ) : null}
          <div className="mt-4 divide-y divide-neutral-100">
            {equivalentsQuery.data.items.slice(0, 6).map((eq) => (
              <div
                key={`${eq.trade_item_id}-${eq.retailer}`}
                className="flex flex-wrap items-center justify-between gap-3 py-3"
              >
                <div className="flex min-w-0 items-center gap-3">
                  <RetailerBadge retailer={eq.retailer} />
                  <Link
                    to="/producto/$tradeItemId"
                    params={{ tradeItemId: eq.trade_item_id }}
                    className="truncate text-sm font-medium text-[#111827] hover:text-[#0F3D36]"
                  >
                    {eq.canonical_name}
                  </Link>
                </div>
                <div className="flex items-center gap-3">
                  <span className="price-pen text-sm font-semibold text-[#111827]">
                    {formatPEN(eq.selling_price_cents)}
                  </span>
                  <span className="price-pen text-xs text-[#6B7280]">
                    S/ {eq.unit_price_pen.toFixed(2)}/{equivalentsQuery.data?.comparison_unit}
                  </span>
                  {eq.gap_vs_cheapest_pct != null && eq.gap_vs_cheapest_pct > 0 ? (
                    <Badge variant="neutral" className="tabular-nums">
                      +
                      {eq.gap_vs_cheapest_pct >= 1
                        ? Math.round(eq.gap_vs_cheapest_pct)
                        : Number(eq.gap_vs_cheapest_pct.toFixed(1))}
                      %
                    </Badge>
                  ) : null}
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => addItem(eq.trade_item_id, 1, eq.canonical_name)}
                  >
                    + Lista
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </section>
      ) : null}

      {minSelling > 0 ? (
        <PriceAlertModal
          open={alertModalOpen}
          onOpenChange={setAlertModalOpen}
          tradeItemId={resolvedId}
          productName={product.canonical_name}
          currentMinCents={minSelling}
          min30dCents={min30dCents}
          availableRetailers={availableRetailers}
          initialTargetCents={alertInitialCents}
        />
      ) : null}

      {stickyOffer ? (
        <div
          data-testid="mobile-sticky-bar"
          className="fixed inset-x-0 bottom-14 z-20 flex items-center justify-between gap-3 border-t border-neutral-200/80 bg-white/95 px-4 py-2.5 backdrop-blur-md sm:hidden"
        >
          <div className="min-w-0">
            <p className="price-pen text-sm font-semibold leading-tight text-[#111827]">
              Desde {formatPEN(stickyOffer.selling_price_cents)}
            </p>
            <p className="truncate text-xs text-[#6B7280]">
              en {RETAILER_META[stickyOffer.retailer].label}
            </p>
          </div>
          {resolvedQty > 0 ? (
            <div className="flex items-center gap-1.5">
              <Button
                size="icon"
                variant="secondary"
                className="min-h-10 min-w-10"
                aria-label={`Disminuir cantidad de ${product.canonical_name}`}
                onClick={() => setQty(resolvedId, resolvedQty - 1)}
              >
                <Minus className="h-4 w-4" aria-hidden="true" />
              </Button>
              <span className="min-w-7 text-center text-sm font-semibold tabular-nums">
                {resolvedQty}
              </span>
              <Button
                size="icon"
                variant="secondary"
                className="min-h-10 min-w-10"
                aria-label={`Aumentar cantidad de ${product.canonical_name}`}
                onClick={() => setQty(resolvedId, resolvedQty + 1)}
              >
                <Plus className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>
          ) : (
            <Button
              size="sm"
              variant="primary"
              className="min-h-10 px-3.5"
              onClick={() => addItem(resolvedId, 1, product.canonical_name)}
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              <span>Lista</span>
            </Button>
          )}
        </div>
      ) : null}
    </div>
  );
}
