import { renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import type { ProductDetailResponse } from "@/api/client";
import { buildBreadcrumbJsonLd, buildProductJsonLd, useDocumentMeta } from "@/lib/seo";

const SAMPLE_PRODUCT: ProductDetailResponse = {
  snapshot_id: "snap-1",
  data_dt: "2026-12-08",
  trade_item_id: "ti_arroz_1",
  slug: "arroz-extra-5kg",
  canonical_name: "Arroz Extra Costeño 5kg",
  brand: "Costeño",
  department_slug: "abarrotes",
  department_label: "Abarrotes",
  primary_gtin: "7750000000012",
  image_url: "https://cdn.example.com/arroz.jpg",
  image_thumb_url: "https://cdn.example.com/arroz-thumb.jpg",
  fallback_image_urls: [],
  comparison_group_id: "grp-1",
  offers: [
    {
      retailer: "plazavea",
      sku_id: "pv-1",
      raw_name: "Arroz Extra Costeño 5kg",
      product_url: "https://plazavea.example/arroz",
      availability_status: "in_stock",
      selling_price_cents: 1990,
      list_price_cents: 2290,
      card_price_cents: null,
      card_program: null,
      promo_type: null,
      promo_min_qty: null,
      promo_combo_total_cents: null,
      promo_effective_unit_cents: null,
      promo_raw_labels: [],
      unit_price_pen: 3.98,
      unit_measure: "kg",
      median_30d_cents: 2150,
      prev_min_30d_cents: 1990,
      n_obs_30d: 20,
      delta_vs_median_30d_pct: -7.4,
      is_fake_discount: false,
    },
    {
      retailer: "tottus",
      sku_id: "t-1",
      raw_name: "Arroz Extra Costeño 5kg",
      product_url: "https://tottus.example/arroz",
      availability_status: "listed_unknown",
      selling_price_cents: 2250,
      list_price_cents: null,
      card_price_cents: null,
      card_program: null,
      promo_type: null,
      promo_min_qty: null,
      promo_combo_total_cents: null,
      promo_effective_unit_cents: null,
      promo_raw_labels: [],
      unit_price_pen: 4.5,
      unit_measure: "kg",
      median_30d_cents: 2250,
      prev_min_30d_cents: 2150,
      n_obs_30d: 18,
      delta_vs_median_30d_pct: 0,
      is_fake_discount: false,
    },
  ],
};

afterEach(() => {
  document.head
    .querySelectorAll(
      'script[data-canastape-jsonld="true"], meta[data-canastape-managed="true"], link[rel="canonical"]',
    )
    .forEach((n) => n.remove());
});

describe("seo helpers & useDocumentMeta", () => {
  it("builds BreadcrumbList JSON-LD with normalized paths", () => {
    const jsonLd = buildBreadcrumbJsonLd(
      [
        { name: "Inicio", path: "/" },
        { name: "Abarrotes", path: "categoria/abarrotes" },
      ],
      "https://canastape.pe/",
    );

    expect(jsonLd["@context"]).toBe("https://schema.org");
    expect(jsonLd["@type"]).toBe("BreadcrumbList");
    expect(jsonLd.itemListElement).toEqual([
      {
        "@type": "ListItem",
        position: 1,
        name: "Inicio",
        item: "https://canastape.pe/",
      },
      {
        "@type": "ListItem",
        position: 2,
        name: "Abarrotes",
        item: "https://canastape.pe/categoria/abarrotes",
      },
    ]);
  });

  it("builds Product + AggregateOffer + BreadcrumbList JSON-LD", () => {
    const graphDoc = buildProductJsonLd(SAMPLE_PRODUCT, "https://canastape.pe") as {
      "@context": string;
      "@graph": Array<Record<string, unknown>>;
    };

    expect(graphDoc["@context"]).toBe("https://schema.org");
    expect(graphDoc["@graph"]).toHaveLength(2);

    const productNode = graphDoc["@graph"][0];
    expect(productNode["@type"]).toBe("Product");
    expect(productNode.name).toBe("Arroz Extra Costeño 5kg");
    expect(productNode.gtin).toBe("7750000000012");
    expect(productNode.offers).toEqual({
      "@type": "AggregateOffer",
      priceCurrency: "PEN",
      lowPrice: "19.90",
      highPrice: "22.50",
      offerCount: 2,
      availability: "https://schema.org/InStock",
    });

    const breadcrumbNode = graphDoc["@graph"][1];
    expect(breadcrumbNode["@type"]).toBe("BreadcrumbList");
  });

  it("updates document.title, meta tags, canonical link, and cleans up JSON-LD on unmount", () => {
    const jsonLd = buildBreadcrumbJsonLd(
      [{ name: "Inicio", path: "/" }],
      "https://canastape.pe",
    );

    const { unmount } = renderHook(() =>
      useDocumentMeta({
        title: "Ofertas de Hoy",
        description: "Descuentos reales en supermercados del Perú",
        canonicalPath: "/ofertas",
        ogImage: "https://cdn.example.com/og.png",
        jsonLd,
      }),
    );

    expect(document.title).toBe("Ofertas de Hoy | CanastaPE");
    expect(
      document.head.querySelector('meta[name="description"]')?.getAttribute("content"),
    ).toBe("Descuentos reales en supermercados del Perú");
    expect(
      document.head.querySelector('meta[property="og:title"]')?.getAttribute("content"),
    ).toBe("Ofertas de Hoy | CanastaPE");
    expect(
      document.head.querySelector('meta[property="og:image"]')?.getAttribute("content"),
    ).toBe("https://cdn.example.com/og.png");
    expect(
      document.head.querySelector('link[rel="canonical"]')?.getAttribute("href"),
    ).toContain("/ofertas");

    const script = document.head.querySelector('script[data-canastape-jsonld="true"]');
    expect(script).not.toBeNull();
    expect(script?.textContent).toContain("BreadcrumbList");

    unmount();
    expect(
      document.head.querySelector('script[data-canastape-jsonld="true"]'),
    ).toBeNull();
  });
});
