import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";

import { expect, openComparableProductFromCatalog, test } from "./fixtures";

const accents = ["pop", "coral"] as const;
type Accent = (typeof accents)[number];

async function selectAccent(page: Page, accent: Accent) {
  const root = page.locator("html");
  await expect(root).toHaveAttribute("data-accent", "pop");
  if (accent === "coral") {
    await expect(page.getByRole("navigation", { name: "Navegación principal" })).toBeVisible();
    const themeGroup = page.getByRole("group", { name: "Modo de acento visual" });
    if (await themeGroup.isVisible()) {
      const coral = themeGroup.getByRole("button", { name: "Coral", exact: true });
      await coral.click();
      await expect(coral).toHaveAttribute("aria-pressed", "true");
    } else {
      await page.getByRole("button", { name: /cambiar a Coral/i }).click();
      await expect(page.getByRole("button", { name: /cambiar a Pop/i })).toBeVisible();
    }
  }
  await expect(root).toHaveAttribute("data-accent", accent);
}

async function audit(page: Page, accent: Accent, state: string) {
  await test.step(`Audit ${state}`, async () => {
    await expect(page.locator("html")).toHaveAttribute("data-accent", accent);
    await page.evaluate(() => document.fonts.ready);
    const { violations } = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();

    expect.soft(
      violations.flatMap(({ id, nodes }) =>
        nodes.map(({ target, failureSummary }) => ({ id, target, failureSummary })),
      ),
      `${state} should have no WCAG 2.1 A/AA violations with ${accent}`,
    ).toEqual([]);
  });
}

for (const accent of accents) {
  test.describe(`V2 WCAG 2.1 A/AA · ${accent}`, () => {
    test("shell and catalog home", async ({ page }) => {
      await page.goto("/");
      const skip = page.getByRole("link", { name: "Ir al contenido" });
      await expect(skip).toBeAttached();
      await page.keyboard.press("Tab");
      await expect(skip).toBeFocused();
      await expect(skip).toBeInViewport();
      await skip.press("Enter");
      const main = page.getByRole("main");
      await expect(main).toBeFocused();

      await selectAccent(page, accent);
      await expect(main.getByRole("heading", { level: 1, name: /Compara precios reales/ })).toBeVisible();
      await expect(main.getByRole("article").first()).toBeVisible();
      await audit(page, accent, "catalog home");

      await page.reload();
      await expect(page.locator("html")).toHaveAttribute("data-accent", accent);
    });

    test("category and product comparison", async ({ page }) => {
      await openComparableProductFromCatalog(page, { query: "arroz", retailer: "metro" });
      await selectAccent(page, accent);
      await expect(page.getByRole("region", { name: "Comparativa por supermercado" })).toBeVisible();
      const history = page.getByRole("region", { name: "Evolución de precios por supermercado" });
      const plot = history.getByRole("application");
      await expect(plot).toBeVisible();
      await audit(page, accent, "product comparison and price history");

      await history.getByRole("button", { name: "Barras", exact: true }).click();
      const legend = history.locator(".recharts-legend-wrapper").getByText("Precio hoy", { exact: true });
      await expect(legend).toBeVisible();
      const retailers = history.getByRole("rowheader");
      await expect(retailers.filter({ hasText: /^Metro$/ })).toBeAttached();
      const metroIndex = (await retailers.allTextContents()).indexOf("Metro");
      await plot.scrollIntoViewIfNeeded();
      await plot.focus();
      for (let index = 0; index < metroIndex; index++) {
        await plot.press("ArrowRight");
      }
      const tooltip = history.locator(".recharts-tooltip-wrapper");
      const metroLabel = tooltip.getByText("Metro", { exact: true });
      await expect(metroLabel).toBeVisible();
      await expect(tooltip.getByText(/Precio hoy:\s*S\/\s*\d/)).toBeVisible();
      const ink = await page.locator("body").evaluate((body) => getComputedStyle(body).color);
      await expect(legend).toHaveCSS("color", ink);
      await expect(metroLabel).toHaveCSS("color", ink);
      await expect(metroLabel.locator('span[aria-hidden="true"]')).toHaveCSS("background-color", "rgb(217, 119, 6)");
      await audit(page, accent, "price history legend and Metro tooltip");

      const alertTrigger = page.getByRole("main").getByRole("button", { name: "Crear alerta", exact: true });
      await alertTrigger.click();
      const alert = page.getByRole("dialog", { name: "Alerta de bajada de precio" });
      await expect(alert).toBeVisible();
      await audit(page, accent, "price-alert form");
      await page.keyboard.press("Escape");
      await expect(alert).toBeHidden();

      const meta = await page.request.get("/api/v1/meta");
      expect(meta.ok()).toBeTruthy();
      const { departments } = (await meta.json()) as { departments: Array<{ slug: string }> };
      expect(departments.length).toBeGreaterThan(0);
      await page.goto(`/categoria/${encodeURIComponent(departments[0].slug)}`);
      await expect(page.getByRole("heading", { level: 1, name: /^Precios de / })).toBeVisible();
      await expect(page.getByRole("main").getByRole("article").first()).toBeVisible();
      await audit(page, accent, "category catalog");
    });

    test("offers and ranking workspace", async ({ page }) => {
      await page.goto("/ofertas");
      await selectAccent(page, accent);
      const main = page.getByRole("main");
      const index = main.getByRole("region", { name: "Índice Base 100 de supermercados" });
      const leader = index.getByText("Más barato", { exact: true }).first();
      await expect(leader).toBeVisible();
      await expect(main.getByRole("tabpanel").getByRole("article").first()).toBeVisible();
      await expect(main.getByRole("region", { name: "Hallazgo y trampa de la semana" })).toBeVisible();
      await audit(page, accent, "live offers and index");

      const filter = index.getByRole("button", { name: /^Filtrar ofertas de / }).first();
      await filter.click();
      await expect(filter).toHaveAttribute("aria-pressed", "true");
      await expect(main.getByText("Cargando ofertas…", { exact: true })).toBeHidden();
      await audit(page, accent, "retailer selected in offers");

      await filter.click();
      await expect(filter).toHaveAttribute("aria-pressed", "false");
      const tabs = main.getByRole("tablist", { name: "Tipo de oferta" });
      const traps = tabs.getByRole("tab", { name: "Ofertas infladas (Trampas)" });
      await tabs.getByRole("tab", { selected: true }).press("ArrowLeft");
      await expect(traps).toBeFocused();
      await traps.press("Enter");
      await expect(traps).toHaveAttribute("aria-selected", "true");
      const trapPanel = main.getByRole("tabpanel", { name: "Ofertas infladas (Trampas)" });
      await expect(trapPanel.getByRole("article").first().or(
        trapPanel.getByText("Sin ofertas infladas detectadas en este filtro.", { exact: true }),
      )).toBeVisible();
      await audit(page, accent, "audited inflated offers");

      await page.goto("/ranking");
      await expect(main.getByRole("heading", { level: 1, name: /Qué supermercado/ })).toBeVisible();
      await expect(leader).toBeVisible();
      await expect(main.getByRole("tabpanel").getByRole("article").first()).toBeVisible();
      await audit(page, accent, "ranking with live prices");
    });

    test("optimizer and duel workspace", async ({ page, isMobile }) => {
      await page.goto("/?only_comparable=true");
      await selectAccent(page, accent);
      const main = page.getByRole("main");
      await main.getByRole("article").first().getByRole("button", { name: "Lista", exact: true }).click();

      const nav = page.getByRole("navigation", {
        name: isMobile ? "Navegación móvil inferior" : "Navegación principal",
      });
      await nav.getByRole("link", { name: /Optimizador/ }).click();
      await expect(main.getByRole("heading", { level: 1, name: "Mi Lista Inteligente" })).toBeVisible();
      await expect(main.getByRole("region", { name: "Resultado de la optimización" })).toBeVisible();
      await audit(page, accent, "optimizer with a calculated basket");

      await page.goto("/comparar/plaza-vea-vs-tottus?scope=catalog");
      await expect(main.getByRole("region", { name: "Resultado cara a cara" })).toBeVisible();
      await audit(page, accent, "catalog duel with live prices");
    });

    test("basket, favorites, alerts and account drawers", async ({ page }) => {
      await page.goto("/?only_comparable=true");
      await selectAccent(page, accent);
      const firstProduct = page.getByRole("main").getByRole("article").first();
      await firstProduct.getByRole("button", { name: "Lista", exact: true }).click();
      await firstProduct.getByRole("button", { name: "Guardar en favoritos" }).click();

      const nav = page.getByRole("navigation", { name: "Navegación principal" });
      const drawers = [
        { trigger: /^Mi Lista 1/, title: "Mi Lista", ready: "Total por supermercado" },
        { trigger: "Favoritos (1)", title: "Mis Favoritos" },
        { trigger: "Alertas de precio", title: "Alertas de precio" },
        { trigger: "Ingresar a Cuenta", title: "Mi cuenta" },
      ];

      for (const { trigger, title, ready } of drawers) {
        const opener = nav.getByRole("button", { name: trigger, exact: true });
        await opener.press("Enter");
        const drawer = page.getByRole("dialog", { name: title, exact: true });
        await expect(drawer).toBeVisible();
        if (ready) await expect(drawer.getByRole("heading", { name: ready })).toBeVisible();
        await audit(page, accent, title);
        await page.keyboard.press("Escape");
        await expect(drawer).toBeHidden();
        await expect(opener).toBeFocused();
      }
    });

    test("command palette focus and live results", async ({ page }) => {
      await page.goto("/");
      await selectAccent(page, accent);
      const trigger = page.getByRole("button", { name: "Abrir búsqueda rápida" });
      await trigger.focus();
      await page.keyboard.press("Control+k");

      const palette = page.getByRole("dialog", { name: "Paleta de comandos rápida" });
      const search = palette.getByRole("searchbox", { name: "Buscar productos o acciones" });
      await expect(search).toBeFocused();
      await audit(page, accent, "command palette actions");

      await search.fill("arroz");
      await expect(palette.getByRole("button", { name: /^Añadir .* a Mi Lista$/ }).first()).toBeVisible();
      await search.press("ArrowDown");
      await expect(palette.getByRole("link").first()).toBeFocused();
      await audit(page, accent, "command palette search results");

      await page.keyboard.press("Escape");
      await expect(palette).toBeHidden();
      await expect(trigger).toBeFocused();
    });
  });
}
