import { useEffect } from "react";

import type { ProductDetailResponse } from "@/api/client";

export type DocumentMetaInput = {
  title: string;
  description: string;
  canonicalPath?: string;
  ogImage?: string | null;
  jsonLd?: Record<string, unknown> | Array<Record<string, unknown>> | null;
};

export type BreadcrumbItem = {
  name: string;
  path: string;
};

export function getSiteOrigin(): string {
  if (typeof window !== "undefined" && window.location.origin.startsWith("http")) {
    return window.location.origin.replace(/\/+$/, "");
  }
  return "https://canastape.pe";
}

function normalizePath(path: string): string {
  return path.startsWith("/") ? path : `/${path}`;
}

function upsertMeta(
  attrName: "name" | "property",
  attrValue: string,
  content: string,
  managed = false,
): void {
  let el = document.head.querySelector<HTMLMetaElement>(
    `meta[${attrName}="${attrValue}"]`,
  );
  if (!el) {
    el = document.createElement("meta");
    el.setAttribute(attrName, attrValue);
    document.head.appendChild(el);
  }
  el.setAttribute("content", content);
  if (managed) {
    el.setAttribute("data-canastape-managed", "true");
  }
}

function upsertCanonicalLink(href: string): void {
  let link = document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]');
  if (!link) {
    link = document.createElement("link");
    link.setAttribute("rel", "canonical");
    document.head.appendChild(link);
  }
  link.setAttribute("href", href);
}

export function useDocumentMeta({
  title,
  description,
  canonicalPath,
  ogImage,
  jsonLd,
}: DocumentMetaInput): void {
  const jsonLdString = jsonLd ? JSON.stringify(jsonLd) : "";

  useEffect(() => {
    const fullTitle = title.endsWith("| CanastaPE") ? title : `${title} | CanastaPE`;
    document.title = fullTitle;

    const origin = getSiteOrigin();
    const resolvedPath = canonicalPath
      ? normalizePath(canonicalPath)
      : typeof window !== "undefined"
        ? window.location.pathname
        : "/";
    const canonicalUrl = `${origin}${resolvedPath}`;

    upsertMeta("name", "description", description);
    upsertMeta("property", "og:title", fullTitle);
    upsertMeta("property", "og:description", description);
    upsertMeta("property", "og:url", canonicalUrl);

    if (typeof ogImage === "string" && ogImage.trim().length > 0) {
      const trimmed = ogImage.trim();
      const resolvedOgImage = trimmed.startsWith("/") ? `${origin}${trimmed}` : trimmed;
      upsertMeta("property", "og:image", resolvedOgImage, true);
    } else {
      const existingOgImage = document.head.querySelector(
        'meta[property="og:image"][data-canastape-managed="true"]',
      );
      existingOgImage?.remove();
    }

    upsertCanonicalLink(canonicalUrl);

    const staleScripts = document.head.querySelectorAll(
      'script[data-canastape-jsonld="true"]',
    );
    staleScripts.forEach((node) => node.remove());

    let injectedScript: HTMLScriptElement | null = null;
    if (jsonLdString) {
      injectedScript = document.createElement("script");
      injectedScript.type = "application/ld+json";
      injectedScript.setAttribute("data-canastape-jsonld", "true");
      injectedScript.textContent = jsonLdString;
      document.head.appendChild(injectedScript);
    }

    return () => {
      injectedScript?.remove();
    };
  }, [title, description, canonicalPath, ogImage, jsonLdString]);
}

export function buildBreadcrumbJsonLd(
  items: BreadcrumbItem[],
  origin: string,
): {
  "@context": "https://schema.org";
  "@type": "BreadcrumbList";
  itemListElement: Array<{
    "@type": "ListItem";
    position: number;
    name: string;
    item: string;
  }>;
} {
  const baseOrigin = origin.replace(/\/+$/, "");
  return {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: items.map((entry, idx) => ({
      "@type": "ListItem",
      position: idx + 1,
      name: entry.name,
      item: `${baseOrigin}${normalizePath(entry.path)}`,
    })),
  };
}

export function buildProductJsonLd(
  product: ProductDetailResponse,
  origin: string,
): Record<string, unknown> {
  const baseOrigin = origin.replace(/\/+$/, "");
  const prices = product.offers.map((offer) => offer.selling_price_cents);
  const lowPrice = prices.length > 0 ? (Math.min(...prices) / 100).toFixed(2) : "0.00";
  const highPrice = prices.length > 0 ? (Math.max(...prices) / 100).toFixed(2) : "0.00";
  const offerCount = product.offers.length;

  const hasInStock = product.offers.some((o) => o.availability_status === "in_stock");
  const hasUnknown = product.offers.some((o) => o.availability_status === "listed_unknown");
  const availability = hasInStock
    ? "https://schema.org/InStock"
    : hasUnknown
      ? "https://schema.org/LimitedAvailability"
      : "https://schema.org/OutOfStock";

  const images = Array.from(
    new Set(
      [product.image_url, product.image_thumb_url, ...product.fallback_image_urls].filter(
        (u): u is string => typeof u === "string" && u.trim().length > 0,
      ),
    ),
  );

  const productUrl = `${baseOrigin}/producto/${encodeURIComponent(product.trade_item_id)}`;
  const breadcrumb = buildBreadcrumbJsonLd(
    [
      { name: "Inicio", path: "/" },
      {
        name: product.department_label,
        path: `/categoria/${encodeURIComponent(product.department_slug)}`,
      },
      {
        name: product.canonical_name,
        path: `/producto/${encodeURIComponent(product.trade_item_id)}`,
      },
    ],
    baseOrigin,
  );

  const { "@context": _ctx, ...breadcrumbNode } = breadcrumb;

  const productNode: Record<string, unknown> = {
    "@type": "Product",
    name: product.canonical_name,
    sku: product.trade_item_id,
    category: product.department_label,
    url: productUrl,
    offers: {
      "@type": "AggregateOffer",
      priceCurrency: "PEN",
      lowPrice,
      highPrice,
      offerCount,
      availability,
    },
  };

  if (product.primary_gtin) {
    productNode.gtin = product.primary_gtin;
  }
  if (product.brand) {
    productNode.brand = {
      "@type": "Brand",
      name: product.brand,
    };
  }
  if (images.length > 0) {
    productNode.image = images;
  }

  return {
    "@context": "https://schema.org",
    "@graph": [productNode, breadcrumbNode],
  };
}
