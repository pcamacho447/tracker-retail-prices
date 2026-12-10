import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { render, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";

import { router } from "@/router";

const server = setupServer(
  http.get("*/api/v1/meta", () =>
    HttpResponse.json({
      snapshot_id: "snap-1",
      data_dt: "2026-12-08",
      trade_items: 100,
      comparable_2plus: 50,
      departments: [
        { slug: "abarrotes", label: "Abarrotes y Despensa", count: 40 },
      ],
      card_programs: ["Oh!"],
    }),
  ),
  http.get("*/api/v1/search", ({ request }) => {
    const url = new URL(request.url);
    const dept = url.searchParams.get("department");
    return HttpResponse.json({
      snapshot_id: "snap-1",
      total: 1,
      page: 1,
      page_size: 24,
      items: [
        {
          trade_item_id: "ti_arroz_cat",
          slug: "arroz-costeno-5kg",
          canonical_name: `Arroz Costeño 5kg (${dept ?? "all"})`,
          brand: "Costeño",
          department_slug: "abarrotes",
          department_label: "Abarrotes y Despensa",
          image_thumb_url: null,
          fallback_image_urls: [],
          n_retailers: 3,
          min_selling_cents: 1990,
          max_selling_cents: 2290,
          min_effective_cents: 1890,
          spread_pct: 15.1,
          has_card_offer: true,
          has_promo_offer: false,
          has_real_drop: true,
          best_drop_pct: -10,
        },
      ],
    });
  }),
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

describe("CategoryPage integration (/categoria/$slug)", () => {
  it("renders valid category with breadcrumb, SEO H1, products, and 3 FAQ items", async () => {
    router.update({
      history: createMemoryHistory({ initialEntries: ["/categoria/abarrotes"] }),
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    const { container } = render(
      <QueryClientProvider client={qc}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );

    expect(
      await screen.findByRole("heading", {
        name: "Precios de Abarrotes y Despensa en supermercados del Perú",
      }),
    ).toBeInTheDocument();

    expect(screen.getByRole("navigation", { name: "Breadcrumb" })).toBeInTheDocument();
    expect(await screen.findByText("Arroz Costeño 5kg (abarrotes)")).toBeInTheDocument();
    expect(container.querySelectorAll("details")).toHaveLength(3);
  });

  it("renders clean not-found state for invalid category slug", async () => {
    router.update({
      history: createMemoryHistory({ initialEntries: ["/categoria/inexistente"] }),
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );

    expect(
      await screen.findByRole("heading", { name: "Categoría no encontrada" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Volver al inicio" })).toHaveAttribute(
      "href",
      expect.stringMatching(/^\/(\?|$)/),
    );
  });
});
