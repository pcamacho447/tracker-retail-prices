import {
  createRootRoute,
  createRoute,
  createRouter,
  Outlet,
} from "@tanstack/react-router";
import { z } from "zod";

import { Layout } from "@/components/Layout";
import { BasketPage } from "@/pages/BasketPage";
import { HomePage } from "@/pages/HomePage";
import { ProductDetailPage } from "@/pages/ProductDetailPage";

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

const basketRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/lista",
  component: BasketPage,
});

const routeTree = rootRoute.addChildren([indexRoute, productRoute, basketRoute]);

export const router = createRouter({ routeTree });

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
