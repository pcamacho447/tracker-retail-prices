import {
  createRootRoute,
  createRoute,
  createRouter,
  Outlet,
} from "@tanstack/react-router";
import { z } from "zod";

import type { Retailer } from "@/api/client";
import { Layout } from "@/components/Layout";
import { BasketPage } from "@/pages/BasketPage";
import { CategoryPage } from "@/pages/CategoryPage";
import { CompareChainsPage } from "@/pages/CompareChainsPage";
import { DealsPage } from "@/pages/DealsPage";
import { HomePage } from "@/pages/HomePage";
import { InfoPage } from "@/pages/InfoPage";
import { ProductDetailPage } from "@/pages/ProductDetailPage";
import { RankingPage } from "@/pages/RankingPage";

const homeSearchSchema = z.object({
  q: z.string().optional().catch(undefined),
  department: z.string().optional().catch(undefined),
  retailer: z
    .enum(["plazavea", "metro", "wong", "tottus"])
    .optional()
    .catch(undefined),
  only_comparable: z.boolean().optional().default(false).catch(false),
  has_card: z.boolean().optional().default(false).catch(false),
  has_promo: z.boolean().optional().default(false).catch(false),
  has_real_drop: z.boolean().optional().default(false).catch(false),
  sort: z
    .enum(["relevance", "price_asc", "spread_desc", "drop_desc"])
    .optional()
    .default("relevance")
    .catch("relevance"),
  page: z.number().int().min(1).optional().default(1).catch(1),
});

export type HomeSearchParams = z.infer<typeof homeSearchSchema>;

export const DEFAULT_HOME_SEARCH: HomeSearchParams = {
  only_comparable: false,
  has_card: false,
  has_promo: false,
  has_real_drop: false,
  sort: "relevance",
  page: 1,
};

const rootRoute = createRootRoute({
  component: () => (
    <Layout>
      <Outlet />
    </Layout>
  ),
});

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  validateSearch: (search) => homeSearchSchema.parse(search),
  component: HomePage,
});

const productRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/producto/$tradeItemId",
  component: ProductDetailPage,
});

const basketSearchSchema = z.object({
  preset: z.string().optional().catch(undefined),
  items: z.string().optional().catch(undefined),
  cards: z.string().optional().catch(undefined),
});

export type BasketSearchParams = {
  preset?: string;
  items?: string;
  cards?: string;
};

const basketRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/lista",
  validateSearch: (search): BasketSearchParams => basketSearchSchema.parse(search),
  component: BasketPage,
});

const dealsSearchSchema = z.object({
  tab: z.enum(["all", "new_low", "savings", "traps"]).optional().default("all").catch("all"),
  regular: z.boolean().optional().catch(undefined),
  retailer: z
    .enum(["plazavea", "metro", "wong", "tottus"])
    .optional()
    .catch(undefined),
  department: z.string().optional().catch(undefined),
  page: z.number().int().min(1).optional().default(1).catch(1),
});

export type DealsSearchParams = {
  tab?: "all" | "new_low" | "savings" | "traps";
  regular?: boolean;
  retailer?: Retailer;
  department?: string;
  page?: number;
};

const dealsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/ofertas",
  validateSearch: (search): DealsSearchParams => dealsSearchSchema.parse(search),
  component: DealsPage,
});

const rankingRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/ranking",
  validateSearch: z.object({
    department: z.string().optional().catch(undefined),
    regular: z.boolean().optional().catch(undefined),
  }).parse,
  component: RankingPage,
});

const categorySearchSchema = z.object({
  retailer: z
    .enum(["plazavea", "metro", "wong", "tottus"])
    .optional()
    .catch(undefined),
  only_comparable: z.boolean().optional().default(false).catch(false),
  has_card: z.boolean().optional().default(false).catch(false),
  has_real_drop: z.boolean().optional().default(false).catch(false),
  sort: z
    .enum(["relevance", "price_asc", "spread_desc", "drop_desc"])
    .optional()
    .default("relevance")
    .catch("relevance"),
  page: z.number().int().min(1).optional().default(1).catch(1),
});

export type CategorySearchParams = {
  retailer?: Retailer;
  only_comparable?: boolean;
  has_card?: boolean;
  has_real_drop?: boolean;
  sort?: "relevance" | "price_asc" | "spread_desc" | "drop_desc";
  page?: number;
};

const categoryRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/categoria/$slug",
  validateSearch: (search): CategorySearchParams => categorySearchSchema.parse(search),
  component: CategoryPage,
});

const compareChainsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/comparar/$pair",
  validateSearch: z.object({
    scope: z.enum(["list", "catalog"]).optional().catch(undefined),
    department: z.string().optional().catch(undefined),
  }).parse,
  component: CompareChainsPage,
});

const metodologiaRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/metodologia",
  component: () => <InfoPage section="metodologia" />,
});

const privacidadRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/privacidad",
  component: () => <InfoPage section="privacidad" />,
});

const terminosRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/terminos",
  component: () => <InfoPage section="terminos" />,
});

const contactoRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/contacto",
  component: () => <InfoPage section="contacto" />,
});

const routeTree = rootRoute.addChildren([
  indexRoute,
  productRoute,
  basketRoute,
  dealsRoute,
  rankingRoute,
  categoryRoute,
  compareChainsRoute,
  metodologiaRoute,
  privacidadRoute,
  terminosRoute,
  contactoRoute,
]);

export const router = createRouter({ routeTree });

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
