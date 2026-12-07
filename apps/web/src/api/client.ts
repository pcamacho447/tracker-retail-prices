import createClient from "openapi-fetch";

import type {
  components as BasketComponents,
  paths as BasketPaths,
} from "./generated/basket";
import type {
  components as CatalogComponents,
  paths as CatalogPaths,
} from "./generated/catalog";

export type Retailer = CatalogComponents["schemas"]["Retailer"];
export type AvailabilityStatus = CatalogComponents["schemas"]["AvailabilityStatus"];
export type MetaResponse = CatalogComponents["schemas"]["MetaResponse"];
export type DepartmentFacet = CatalogComponents["schemas"]["DepartmentFacet"];
export type TradeItemSummary = CatalogComponents["schemas"]["TradeItemSummary"];
export type SearchResponse = CatalogComponents["schemas"]["SearchResponse"];
export type OfferDetail = CatalogComponents["schemas"]["OfferDetail"];
export type ProductDetailResponse = CatalogComponents["schemas"]["ProductDetailResponse"];
export type PriceChangeEvent = CatalogComponents["schemas"]["PriceChangeEvent"];
export type ProductHistoryResponse = CatalogComponents["schemas"]["ProductHistoryResponse"];
export type EquivalentItem = CatalogComponents["schemas"]["EquivalentItem"];
export type ProductEquivalentsResponse = CatalogComponents["schemas"]["ProductEquivalentsResponse"];
export type AuditedDealItem = CatalogComponents["schemas"]["AuditedDealItem"];
export type DealsResponse = CatalogComponents["schemas"]["DealsResponse"];

export type CardProgram = BasketComponents["schemas"]["CardProgram"];
export type BasketOptimizeRequest = BasketComponents["schemas"]["BasketOptimizeRequest"];
export type BasketOptimizeResponse = BasketComponents["schemas"]["BasketOptimizeResponse"];
export type LineBreakdown = BasketComponents["schemas"]["LineBreakdown"];
export type SingleStoreSummary = BasketComponents["schemas"]["SingleStoreSummary"];
export type MissingItem = BasketComponents["schemas"]["MissingItem"];
export type NextTierHint = BasketComponents["schemas"]["NextTierHint"];

const API_BASE_URL =
  typeof window !== "undefined" && window.location.origin.startsWith("http")
    ? window.location.origin
    : "http://localhost";
export const catalogClient = createClient<CatalogPaths>({
  baseUrl: API_BASE_URL,
  fetch: (input: Request) => globalThis.fetch(input),
});
export const basketClient = createClient<BasketPaths>({
  baseUrl: API_BASE_URL,
  fetch: (input: Request) => globalThis.fetch(input),
});

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export async function fetchMeta(): Promise<MetaResponse> {
  const { data, error, response } = await catalogClient.GET("/api/v1/meta");
  if (error || !data) {
    throw new ApiError("No se pudo cargar la metadata del catálogo", response.status);
  }
  return data;
}

export type SearchQueryParams = {
  q?: string;
  department?: string;
  retailer?: Retailer;
  brand?: string;
  only_comparable?: boolean;
  has_card?: boolean;
  has_promo?: boolean;
  has_real_drop?: boolean;
  sort?: "relevance" | "price_asc" | "spread_desc" | "drop_desc";
  page?: number;
  page_size?: number;
};

export async function fetchSearch(params: SearchQueryParams): Promise<SearchResponse> {
  const { data, error, response } = await catalogClient.GET("/api/v1/search", {
    params: { query: params },
  });
  if (error || !data) {
    throw new ApiError("Error al buscar productos", response.status);
  }
  return data;
}

export async function fetchDeals(params: {
  department?: string;
  retailer?: Retailer;
  min_drop_pct?: number;
  only_fmcg?: boolean;
  only_best_retailer?: boolean;
  sort?: "drop_desc" | "savings_desc";
  page?: number;
  page_size?: number;
}): Promise<DealsResponse> {
  const { data, error, response } = await catalogClient.GET("/api/v1/deals", {
    params: { query: params },
  });
  if (error || !data) {
    throw new ApiError("No se pudieron cargar las bajadas reales", response.status);
  }
  return data;
}

export async function fetchProductDetail(tradeItemId: string): Promise<ProductDetailResponse> {
  const { data, error, response } = await catalogClient.GET("/api/v1/products/{trade_item_id}", {
    params: { path: { trade_item_id: tradeItemId } },
  });
  if (error || !data) {
    throw new ApiError("Producto no encontrado", response.status);
  }
  return data;
}

export async function fetchProductHistory(
  tradeItemId: string,
  days: "30" | "90" | "all" = "90",
): Promise<ProductHistoryResponse> {
  const { data, error, response } = await catalogClient.GET(
    "/api/v1/products/{trade_item_id}/history",
    {
      params: { path: { trade_item_id: tradeItemId }, query: { days } },
    },
  );
  if (error || !data) {
    throw new ApiError("No se pudo cargar el historial de precios", response.status);
  }
  return data;
}

export async function fetchProductEquivalents(
  tradeItemId: string,
): Promise<ProductEquivalentsResponse> {
  const { data, error, response } = await catalogClient.GET(
    "/api/v1/products/{trade_item_id}/equivalents",
    {
      params: { path: { trade_item_id: tradeItemId } },
    },
  );
  if (error || !data) {
    throw new ApiError("No se pudieron cargar los equivalentes", response.status);
  }
  return data;
}

export async function postOptimizeBasket(
  body: BasketOptimizeRequest,
): Promise<BasketOptimizeResponse> {
  const { data, error, response } = await basketClient.POST("/api/v1/basket/optimize", {
    body,
  });
  if (error || !data) {
    throw new ApiError("No se pudo optimizar tu lista", response.status);
  }
  return data;
}
