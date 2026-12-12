import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { ArrowLeft, Bell, ExternalLink, Heart, Minus, Plus, Share2 } from "lucide-react";
import { lazy, Suspense, useMemo, useState } from "react";

import {
  fetchProductDetail,
  fetchProductEquivalents,
  type OfferDetail,
} from "@/api/client";
import { AdSlot } from "@/components/AdSlot";
import { EquivalentsSection } from "@/components/EquivalentsSection";
import { PriceAlertModal } from "@/components/PriceAlertModal";
import { ProductImage } from "@/components/ProductImage";
import { RetailerBadge } from "@/components/RetailerBadge";
import { Button } from "@/components/ui/button";
import { InfoPopover } from "@/components/ui/info-popover";
import { formatDateShort, formatPEN, formatUnitPrice, RETAILER_META } from "@/lib/format";
import { buildProductJsonLd, getSiteOrigin, useDocumentMeta } from "@/lib/seo";
import { DEFAULT_HOME_SEARCH } from "@/router";
import { useAlertsStore } from "@/store/alertsStore";
import { cardsToApiList, useBasketStore } from "@/store/basketStore";
import { useFavoritesStore } from "@/store/favoritesStore";
import { usePantryStore } from "@/store/pantryStore";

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
    return <span className="text-xs font-medium text-[var(--good)]">En stock</span>;
  }
  if (status === "out_of_stock") {
    return <span className="text-xs text-[var(--ink-muted)]">Sin stock</span>;
  }
  return (
    <div className="inline-flex items-center gap-1">
      <span className="text-xs font-medium text-[#92400E]">
        Stock sin confirmar
      </span>
      <InfoPopover label="Información sobre stock online sin confirmar">
        Tottus no reporta disponibilidad exacta en línea en este catálogo. El precio es válido, pero verifica stock antes de comprar.
      </InfoPopover>
    </div>
  );
}

export function ProductDetailPage() {
  const { tradeItemId } = useParams({ from: "/producto/$tradeItemId" });
  const addItem = useBasketStore((s) => s.addItem);
  const setQty = useBasketStore((s) => s.setQty);
  const cards = useBasketStore((s) => s.cards);

  const detailQuery = useQuery({
    queryKey: ["product-detail", tradeItemId],
    queryFn: () => fetchProductDetail(tradeItemId),
  });

  const resolvedKey = detailQuery.data?.trade_item_id ?? tradeItemId;
  const resolvedQty = useBasketStore((s) => s.items[resolvedKey]?.qty ?? 0);
  const isInPantry = usePantryStore((s) => Boolean(s.items[resolvedKey]));
  const addPantryItem = usePantryStore((s) => s.addItem);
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

  const loadedProduct = detailQuery.data;
  const equivalentsParams = { exclude_self: true, cards_held: cardsToApiList(cards) };
  const equivalentsQuery = useQuery({
    queryKey: ["product-equivalents", resolvedKey, equivalentsParams],
    queryFn: () => fetchProductEquivalents(resolvedKey, equivalentsParams),
    enabled: Boolean(loadedProduct?.comparison_group_id),
  });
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
    return (
      <p className="py-12 text-center text-sm text-[var(--ink-muted)]">
        Cargando producto...
      </p>
    );
  }

  if (detailQuery.isError || !detailQuery.data) {
    return (
      <div className="py-16 text-center">
        <p className="text-base font-semibold text-[var(--ink)]">
          No pudimos encontrar este producto.
        </p>
        <Link
          to="/"
          search={DEFAULT_HOME_SEARCH}
          className="mt-4 inline-block text-sm font-medium text-[var(--ink)] underline underline-offset-4 hover:text-[var(--ink-muted)]"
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
  const cardPrograms = Array.from(new Set(sortedOffers.flatMap((offer) => offer.card_program ? [offer.card_program] : [])));
  const shareUrl =
    typeof window !== "undefined"
      ? `${window.location.origin}/producto/${encodeURIComponent(resolvedId)}`
      : `/producto/${encodeURIComponent(resolvedId)}`;
  const shareText = `Mira el precio de ${product.canonical_name}: desde ${formatPEN(minSelling)} en CanastaPE ${shareUrl}`;
  const whatsappHref = `https://wa.me/?text=${encodeURIComponent(shareText)}`;
  const stickyOffer = bestAvailableOffer ?? sortedOffers[0];

  return (
    <div className="space-y-10 pb-16 sm:pb-0">
      <div>
        <Link
          to="/"
          search={DEFAULT_HOME_SEARCH}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)]"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          <span>Volver a explorar</span>
        </Link>
      </div>

      <section className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,380px)_minmax(0,1fr)] lg:items-start">
        <div className="lg:sticky lg:top-20">
          <ProductImage
            src={product.image_thumb_url ?? product.image_url}
            fallbackUrls={product.fallback_image_urls}
            departmentSlug={product.department_slug}
            alt={product.canonical_name}
            className="aspect-square w-full p-6"
          />
        </div>

        <div className="space-y-6">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[var(--ink-muted)]">
              <span>{product.department_label}</span>
              {product.primary_gtin ? (
                <>
                  <span aria-hidden="true" className="text-[var(--ink-faint)]">
                    ·
                  </span>
                  <span className="tabular-nums">EAN {product.primary_gtin}</span>
                </>
              ) : null}
              <span aria-hidden="true" className="text-[var(--ink-faint)]">
                ·
              </span>
              <span>Actualizado {formatDateShort(product.data_dt)}</span>
            </div>

            {product.brand ? (
              <p className="text-[11px] font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                {product.brand}
              </p>
            ) : null}

            <h1 className="text-2xl font-extrabold tracking-tight text-[var(--ink)] sm:text-4xl">
              {product.canonical_name}
            </h1>
          </div>

          <div className="space-y-5 border-t border-[var(--hairline)] pt-5">
            <div>
              <p className="text-xs text-[var(--ink-muted)]">Mejor precio normal</p>
              <div className="mt-1 flex flex-wrap items-baseline gap-x-4 gap-y-1">
                <p className="price-pen text-3xl font-semibold tabular-nums text-[var(--ink)]">
                  {formatPEN(minSelling)}
                </p>
                {hasFakeDiscount ? (
                  <span className="text-sm font-medium text-[var(--bad)]">
                    Posible oferta inflada detectada
                  </span>
                ) : hasGoodDrop ? (
                  <span className="text-sm font-medium text-[var(--good)]">
                    Buen momento para comprar
                  </span>
                ) : hasMedianData ? (
                  <span className="text-sm text-[var(--ink-muted)]">
                    Precio dentro de su rango habitual
                  </span>
                ) : null}
              </div>
            </div>

            {verdictTarget && (verdictTarget.median_30d_cents != null || min30dCents != null) ? (
              <dl className="flex flex-wrap items-baseline gap-x-6 gap-y-2 text-xs text-[var(--ink-muted)]">
                {verdictTarget.median_30d_cents != null ? (
                  <div className="flex items-baseline gap-2">
                    <dt>Mediana 30d · {RETAILER_META[verdictTarget.retailer].label}</dt>
                    <dd className="price-num font-semibold text-[var(--ink)]">{formatPEN(verdictTarget.median_30d_cents)}</dd>
                  </div>
                ) : null}
                {min30dCents != null ? (
                  <div className="flex items-baseline gap-2">
                    <dt>Mínimo 30d</dt>
                    <dd className="price-num font-semibold text-[var(--ink)]">{formatPEN(min30dCents)}</dd>
                  </div>
                ) : null}
              </dl>
            ) : null}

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
                  <span className="min-w-8 text-center text-base font-semibold tabular-nums text-[var(--ink)]">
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

              <Button
                type="button"
                variant="secondary"
                className="min-h-11"
                disabled={isInPantry}
                onClick={() => addPantryItem({ tradeItemId: resolvedId, name: product.canonical_name, defaultQty: resolvedQty || 1 })}
              >
                {isInPantry ? "En Mi Despensa" : "+ Mi Despensa"}
              </Button>

              {activeAlert ? (
                <Button
                  type="button"
                  variant="secondary"
                  className="min-h-11 text-[var(--good)]"
                  onClick={() => {
                    setAlertInitialCents(undefined);
                    setAlertModalOpen(true);
                  }}
                >
                  <Bell className="h-4 w-4" aria-hidden="true" />
                  <span className="price-num tabular-nums">
                    Alerta: {formatPEN(activeAlert.targetPriceCents)}
                  </span>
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

              <Button
                type="button"
                variant="secondary"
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
                  className={isFav ? "h-4 w-4 fill-current text-[var(--bad)]" : "h-4 w-4"}
                  aria-hidden="true"
                />
              </Button>

              <a
                href={whatsappHref}
                target="_blank"
                rel="noopener noreferrer"
                aria-label="Compartir por WhatsApp"
                className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-md border border-[var(--hairline-strong)] bg-transparent p-2 text-[var(--ink)] transition-colors hover:bg-[var(--surface-subtle)]"
              >
                <Share2 className="h-4 w-4" aria-hidden="true" />
              </a>
            </div>
          </div>

          <section
            aria-label="Comparativa por supermercado"
            className="space-y-4 border-t border-[var(--hairline)] pt-6"
          >
            <h2 className="text-lg font-semibold text-[var(--ink)]">
              Comparativa por supermercado
            </h2>

            {/* Mobile receipt list (<640px) */}
            <div className="divide-y divide-[var(--hairline)] border-y border-[var(--hairline)] sm:hidden">
              {sortedOffers.map((offer) => {
                const unitStr = formatUnitPrice(offer.unit_price_pen, offer.unit_measure);
                const isBest = bestAvailableOffer?.retailer === offer.retailer;
                const diffCents = offer.selling_price_cents - minSelling;
                return (
                  <article
                    key={offer.retailer}
                    className="space-y-2.5 py-4"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <RetailerBadge retailer={offer.retailer} />
                        {isBest ? (
                          <span className="bg-[var(--accent-surface)] px-1.5 py-0.5 text-xs font-semibold text-[var(--ink)]">
                            Mejor precio
                          </span>
                        ) : null}
                      </div>
                      <AvailabilityCell status={offer.availability_status} />
                    </div>
                    <div className="flex items-baseline justify-between gap-2">
                      <div>
                        <div className="flex flex-wrap items-baseline gap-2">
                          <span className="price-num text-xl font-semibold tabular-nums text-[var(--ink)]">
                            {formatPEN(offer.selling_price_cents)}
                          </span>
                          {offer.list_price_cents != null &&
                          offer.list_price_cents > offer.selling_price_cents ? (
                            <span className="price-num text-xs text-[var(--ink-muted)] line-through tabular-nums">
                              {formatPEN(offer.list_price_cents)}
                            </span>
                          ) : null}
                          {diffCents > 0 ? (
                            <span className="price-num text-xs text-[var(--ink-muted)] tabular-nums">
                              +{formatPEN(diffCents)}
                            </span>
                          ) : null}
                        </div>
                        {offer.is_fake_discount ? (
                          <div className="mt-1 inline-flex items-center gap-1">
                            <span className="text-xs font-medium text-[var(--bad)]">
                              Oferta inflada
                            </span>
                            <InfoPopover
                              label={`Detalle de oferta inflada en ${RETAILER_META[offer.retailer].label}`}
                            >
                              El descuento anunciado sobre el precio de lista no representa una rebaja real frente a su mediana de los últimos 30 días.
                            </InfoPopover>
                          </div>
                        ) : null}
                        {offer.median_30d_cents != null ? (
                          <p className="price-num mt-0.5 text-[11px] text-[var(--ink-muted)] tabular-nums">
                            Mediana 30d: {formatPEN(offer.median_30d_cents)}
                            {offer.delta_vs_median_30d_pct != null &&
                            Math.abs(offer.delta_vs_median_30d_pct) >= 1
                              ? ` (${offer.delta_vs_median_30d_pct > 0 ? "+" : ""}${Math.round(offer.delta_vs_median_30d_pct)}%)`
                              : ""}
                          </p>
                        ) : null}
                      </div>
                      {unitStr ? (
                        <span className="text-xs text-[var(--ink-muted)] tabular-nums">{unitStr}</span>
                      ) : null}
                    </div>
                    {offer.card_price_cents != null ? (
                      <p className="price-num text-xs font-medium text-[var(--ink)] tabular-nums">
                        Tarjeta {offer.card_program}: {formatPEN(offer.card_price_cents)}
                      </p>
                    ) : null}
                    {offer.promo_effective_unit_cents != null ? (
                      <p className="price-num text-xs font-medium text-[#92400E] tabular-nums">
                        Promo {offer.promo_type}: {formatPEN(offer.promo_effective_unit_cents)} c/u
                      </p>
                    ) : null}
                    {offer.product_url ? (
                      <a
                        href={offer.product_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex min-h-10 items-center gap-1.5 text-sm font-medium text-[var(--ink)] underline underline-offset-4 hover:text-[var(--ink-muted)]"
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
                <thead className="border-b border-[var(--hairline-strong)] text-[11px] font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                  <tr>
                    <th scope="col" className="py-3 pl-0 pr-4 font-medium">
                      Supermercado
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Precio normal
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Tarjeta / Promo
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Precio unitario
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Disponibilidad
                    </th>
                    <th scope="col" className="py-3 pl-4 pr-0 text-right font-medium">
                      Enlace
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--hairline)] border-b border-[var(--hairline)]">
                  {sortedOffers.map((offer) => {
                    const unitStr = formatUnitPrice(offer.unit_price_pen, offer.unit_measure);
                    const isBest = bestAvailableOffer?.retailer === offer.retailer;
                    const diffCents = offer.selling_price_cents - minSelling;
                    return (
                      <tr
                        key={offer.retailer}
                        className="transition-colors hover:bg-[var(--surface-subtle)]"
                      >
                        <td className="py-3.5 pl-0 pr-4">
                          <div className="flex flex-wrap items-center gap-2">
                            <RetailerBadge retailer={offer.retailer} />
                            {isBest ? (
                              <span className="bg-[var(--accent-surface)] px-1.5 py-0.5 text-xs font-semibold text-[var(--ink)]">
                                Mejor precio
                              </span>
                            ) : null}
                          </div>
                        </td>
                        <td className="px-4 py-3.5">
                          <div className="flex flex-wrap items-baseline gap-2">
                            <span className="price-num font-semibold tabular-nums text-[var(--ink)]">
                              {formatPEN(offer.selling_price_cents)}
                            </span>
                            {offer.list_price_cents != null &&
                            offer.list_price_cents > offer.selling_price_cents ? (
                              <span className="price-num text-xs text-[var(--ink-muted)] line-through tabular-nums">
                                {formatPEN(offer.list_price_cents)}
                              </span>
                            ) : null}
                            {diffCents > 0 ? (
                              <span className="price-num text-xs text-[var(--ink-muted)] tabular-nums">
                                +{formatPEN(diffCents)}
                              </span>
                            ) : null}
                          </div>
                          {offer.is_fake_discount ? (
                            <div className="mt-1 inline-flex items-center gap-1">
                              <span className="text-xs font-medium text-[var(--bad)]">
                                Oferta inflada
                              </span>
                              <InfoPopover
                                label={`Detalle de oferta inflada en ${RETAILER_META[offer.retailer].label}`}
                              >
                                El descuento anunciado sobre el precio de lista no representa una rebaja real frente a su mediana de los últimos 30 días.
                              </InfoPopover>
                            </div>
                          ) : null}
                          {offer.median_30d_cents != null ? (
                            <div className="price-num text-[11px] text-[var(--ink-muted)] tabular-nums">
                              Mediana 30d: {formatPEN(offer.median_30d_cents)}
                              {offer.delta_vs_median_30d_pct != null &&
                              Math.abs(offer.delta_vs_median_30d_pct) >= 1
                                ? ` (${offer.delta_vs_median_30d_pct > 0 ? "+" : ""}${Math.round(offer.delta_vs_median_30d_pct)}%)`
                                : ""}
                            </div>
                          ) : null}
                        </td>
                        <td className="px-4 py-3.5">
                          {offer.card_price_cents != null ? (
                            <div className="price-num text-xs font-medium text-[var(--ink)] tabular-nums">
                              {offer.card_program}: {formatPEN(offer.card_price_cents)}
                            </div>
                          ) : null}
                          {offer.promo_effective_unit_cents != null ? (
                            <div className="price-num text-xs font-medium text-[#92400E] tabular-nums">
                              {offer.promo_type}: {formatPEN(offer.promo_effective_unit_cents)} c/u
                            </div>
                          ) : null}
                          {offer.card_price_cents == null && offer.promo_effective_unit_cents == null ? (
                            <span className="text-xs text-[var(--ink-muted)]">—</span>
                          ) : null}
                        </td>
                        <td className="px-4 py-3.5 text-xs text-[var(--ink-muted)] tabular-nums">
                          {unitStr ?? "—"}
                        </td>
                        <td className="px-4 py-3.5">
                          <AvailabilityCell status={offer.availability_status} />
                        </td>
                        <td className="py-3.5 pl-4 pr-0 text-right">
                          {offer.product_url ? (
                            <a
                              href={offer.product_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-1 font-medium text-[var(--ink)] underline-offset-4 hover:underline"
                            >
                              <span>Ir a tienda</span>
                              <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                            </a>
                          ) : (
                            <span className="text-xs text-[var(--ink-muted)]">—</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      </section>

      {product.offers.length > 0 ? (
        <AdSlot slotId="product-mid-detail" variant="mid-detail" />
      ) : null}

      <div className="border-t border-[var(--hairline)] pt-10">
        <Suspense
          fallback={
            <div role="status" className="relative flex h-72 items-center justify-center text-sm text-[var(--ink)]">
              <div className="absolute inset-0 motion-safe:animate-pulse bg-[var(--surface-subtle)]" aria-hidden="true" />
              <span className="relative">Cargando gráfica histórica…</span>
            </div>
          }
        >
          <PriceHistoryChart
            tradeItemId={resolvedId}
            dataDate={product.data_dt}
            offers={product.offers}
            onRequestAlert={(suggested) => {
              setAlertInitialCents(suggested);
              setAlertModalOpen(true);
            }}
          />
        </Suspense>
      </div>

      <EquivalentsSection comparisonGroupId={product.comparison_group_id} equivalents={equivalentsQuery.data} />

      <section aria-label="Ficha técnica y auditoría" className="divide-y divide-[var(--hairline)] border-y border-[var(--hairline-strong)]">
        <details className="group">
          <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 py-3 text-sm font-semibold text-[var(--ink)] [&::-webkit-details-marker]:hidden">
            Ficha técnica del producto
            <Plus className="size-4 text-[var(--ink-muted)] transition-transform group-open:rotate-45" aria-hidden="true" />
          </summary>
          <dl className="grid grid-cols-2 gap-4 pb-4 text-xs sm:grid-cols-4">
            <div>
              <dt className="text-[var(--ink-muted)]">EAN</dt>
              <dd className="price-num mt-1 font-medium">{product.primary_gtin ?? "Sin registro"}</dd>
            </div>
            <div>
              <dt className="text-[var(--ink-muted)]">Marca</dt>
              <dd className="mt-1 font-medium">{product.brand ?? "Sin registro"}</dd>
            </div>
            <div>
              <dt className="text-[var(--ink-muted)]">Programas de tarjeta</dt>
              <dd className="mt-1 font-medium">{cardPrograms.length > 0 ? cardPrograms.join(" · ") : "Precio regular"}</dd>
            </div>
            <div>
              <dt className="text-[var(--ink-muted)]">Fecha de corte</dt>
              <dd className="price-num mt-1 font-medium"><time dateTime={product.data_dt}>{formatDateShort(product.data_dt)}</time></dd>
            </div>
          </dl>
        </details>
        {sortedOffers.length > 0 ? (
          <details className="group">
            <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 py-3 text-sm font-semibold text-[var(--ink)] [&::-webkit-details-marker]:hidden">
              Disponibilidad por supermercado
              <Plus className="size-4 text-[var(--ink-muted)] transition-transform group-open:rotate-45" aria-hidden="true" />
            </summary>
            <dl className="grid grid-cols-2 gap-4 pb-4 text-xs sm:grid-cols-4">
              {sortedOffers.map((offer) => (
                <div key={offer.retailer}>
                  <dt><RetailerBadge retailer={offer.retailer} /></dt>
                  <dd className="mt-1"><AvailabilityCell status={offer.availability_status} /></dd>
                </div>
              ))}
            </dl>
          </details>
        ) : null}
      </section>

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
          className="fixed inset-x-0 bottom-14 z-20 flex items-center justify-between gap-3 border-t border-[var(--hairline)] bg-[var(--canvas)]/95 px-4 py-2.5 backdrop-blur-md sm:hidden"
        >
          <div className="min-w-0">
            <p className="price-num text-sm font-semibold leading-tight tabular-nums text-[var(--ink)]">
              Desde {formatPEN(stickyOffer.selling_price_cents)}
            </p>
            <p className="truncate text-xs text-[var(--ink-muted)]">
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
              <span className="min-w-7 text-center text-sm font-semibold tabular-nums text-[var(--ink)]">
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
