import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";

async function assertSeoAndRenderedMain(page: Page, expectedTitlePart: RegExp) {
  await expect(page).toHaveTitle(expectedTitlePart);
  const title = await page.title();
  expect(title.trim().length).toBeGreaterThan(0);

  const description = await page
    .locator('meta[name="description"]')
    .getAttribute("content");
  expect(description?.trim().length ?? 0).toBeGreaterThan(10);

  const canonical = await page
    .locator('link[rel="canonical"]')
    .getAttribute("href");
  const canonicalUrl = new URL(canonical ?? "");
  expect(canonicalUrl.protocol).toMatch(/^https?:$/);
  expect(canonicalUrl.pathname).toBe(new URL(page.url()).pathname);

  const mainText = ((await page.locator("main").textContent()) ?? "").trim();
  expect(mainText.length).toBeGreaterThan(20);
}

test.describe("Secondary routes & SEO basics", () => {
  test("/ofertas renders audited deals and switches tabs cleanly", async ({
    page,
  }) => {
    await page.goto("/ofertas");

    await expect(
      page.getByRole("heading", {
        level: 1,
        name: "Ofertas y bajadas reales verificadas",
      }),
    ).toBeVisible();
    const offers = page.getByRole("region", {
      name: "Ofertas verificadas y trampas",
    });
    await expect(
      offers.getByRole("tabpanel").getByRole("article").first(),
    ).toBeVisible();
    await assertSeoAndRenderedMain(page, /Ofertas.*CanastaPE$/);

    const min30Tab = page.getByRole("tab", { name: "Mínimo 30 días" });
    await min30Tab.click();
    await expect(min30Tab).toHaveAttribute("aria-selected", "true");
    await expect(page).toHaveURL(/tab=new_low/);

    const savingsTab = page.getByRole("tab", { name: "Mayor ahorro en S/" });
    await savingsTab.click();
    await expect(savingsTab).toHaveAttribute("aria-selected", "true");
    await expect(page).toHaveURL(/tab=savings/);
  });

  test("/ranking and /comparar/$pair render live basket index and head-to-head comparison", async ({
    page,
  }) => {
    await page.goto("/ofertas");
    const offersRankingNav = page.getByRole("navigation", {
      name: "Ofertas y ranking",
      exact: true,
    });
    const rankingLink = offersRankingNav.getByRole("link", {
      name: "Ranking",
      exact: true,
    });
    await rankingLink.click();
    await expect(page).toHaveURL(/\/ranking$/);
    await expect(rankingLink).toHaveAttribute("aria-current", "page");

    await expect(
      page.getByRole("heading", {
        level: 1,
        name: "¿Qué supermercado está más barato hoy en Perú?",
      }),
    ).toBeVisible();
    const index = page.getByRole("region", {
      name: "Índice Base 100 de supermercados",
    });
    await expect(
      index.getByRole("heading", { name: "Índice Base 100", exact: true }),
    ).toBeVisible();
    const chainFilters = index.getByRole("button", { name: /^Filtrar ofertas de / });
    await expect(chainFilters).toHaveCount(4);
    const leader = chainFilters.filter({ hasText: "Más barato" }).first();
    await expect(leader.getByText(/^S\/ [\d,]+\.\d{2}$/)).toBeVisible();
    await assertSeoAndRenderedMain(page, /Ranking diario \| CanastaPE$/);

    const compareLink = page
      .getByRole("region", { name: "Comparativas cara a cara" })
      .getByRole("link", { name: "PlazaVea vs Tottus", exact: true });
    await expect(compareLink).toBeVisible();
    await compareLink.click();

    await expect(page).toHaveURL(/\/comparar\/plaza-vea-vs-tottus$/);
    await expect(
      page.getByRole("heading", {
        level: 1,
        name: /comparativa de precios hoy/i,
      }),
    ).toBeVisible();
    const duelResult = page.getByRole("region", { name: "Resultado cara a cara" });
    await expect(duelResult.getByText(/^S\/ [\d,]+\.\d{2}$/)).toHaveCount(2);
    await assertSeoAndRenderedMain(page, /CanastaPE$/);
  });

  test("/categoria/$slug renders live department catalog and FAQ", async ({
    page,
  }) => {
    const metaResp = await page.request.get("/api/v1/meta");
    expect(metaResp.status()).toBe(200);
    const meta = (await metaResp.json()) as {
      departments: Array<{ slug: string; label: string }>;
    };
    expect(meta.departments.length).toBeGreaterThan(0);
    const dept = meta.departments[0];

    await page.goto(`/categoria/${encodeURIComponent(dept.slug)}`);

    await expect(
      page.getByRole("heading", {
        level: 1,
        name: `Precios de ${dept.label} en supermercados del Perú`,
        exact: true,
      }),
    ).toBeVisible();
    await expect(page.locator("main article").first()).toBeVisible();
    await expect(
      page.getByRole("heading", {
        level: 2,
        name: `Preguntas frecuentes sobre ${dept.label}`,
        exact: true,
      }),
    ).toBeVisible();
    await assertSeoAndRenderedMain(page, /CanastaPE$/);
  });

  test("Informational routes (/metodologia, /privacidad, /terminos, /contacto) render with valid SEO", async ({
    page,
  }) => {
    const routes: Array<{ path: string; heading: string; titleRe: RegExp }> = [
      {
        path: "/metodologia",
        heading: "Metodología de comparación y auditoría",
        titleRe: /Metodología.*CanastaPE$/,
      },
      {
        path: "/privacidad",
        heading: "Política de Privacidad",
        titleRe: /Política de Privacidad \| CanastaPE$/,
      },
      {
        path: "/terminos",
        heading: "Términos de Uso",
        titleRe: /Términos de Uso \| CanastaPE$/,
      },
      {
        path: "/contacto",
        heading: "Contacto",
        titleRe: /Contacto \| CanastaPE$/,
      },
    ];

    for (const route of routes) {
      await page.goto(route.path);
      await expect(
        page.getByRole("heading", { level: 1, name: route.heading }),
      ).toBeVisible();
      await expect(
        page
          .getByRole("navigation", { name: "Secciones informativas" })
          .locator('a[aria-current="page"]'),
      ).toHaveAttribute("href", route.path);
      await assertSeoAndRenderedMain(page, route.titleRe);
    }
  });
});
