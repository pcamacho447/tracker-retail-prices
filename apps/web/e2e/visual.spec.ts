import {
  assertVisibleImagesLoaded,
  expect,
  openComparableProductFromCatalog,
  test,
} from "./fixtures";

function dynamicMasks(page: import("@playwright/test").Page) {
  return [
    page.getByText(/^Auditoría diaria · Corte /i),
    page.getByText(/Actualizado\s+\d/i),
    page.getByText(/Última actualización de datos/i),
    page.getByText(/Corte del\s+\d/i),
    page.getByText(/Datos al\s+\d/i),
    page.locator("aside[data-ad-slot-variant]"),
  ];
}

test.describe("Visual regression @visual", { tag: "@visual" }, () => {
  test("Home visual snapshot @visual", async ({ page }) => {
    await page.goto("/");
    await expect(
      page.getByRole("heading", { level: 1, name: /Compara precios reales/i }),
    ).toBeVisible();
    await expect(
      page.getByRole("region", { name: "Catálogo de productos" }).getByRole("article").first(),
    ).toBeVisible();
    await assertVisibleImagesLoaded(page);
    await page.evaluate(() => document.fonts.ready);
    await page.evaluate(() => window.scrollTo(0, 0));

    await expect(page).toHaveScreenshot("home.png", {
      maxDiffPixelRatio: 0.02,
      animations: "disabled",
      mask: dynamicMasks(page),
    });
  });

  test("ProductDetail visual snapshot @visual", async ({ page }) => {
    await openComparableProductFromCatalog(page);
    await expect(
      page.getByRole("heading", { name: "Comparativa por supermercado" }),
    ).toBeVisible();
    await expect(page.locator(".recharts-surface").first()).toBeVisible();
    await assertVisibleImagesLoaded(page);
    await page.evaluate(() => document.fonts.ready);
    await page.evaluate(() => window.scrollTo(0, 0));

    await expect(page).toHaveScreenshot("product-detail.png", {
      maxDiffPixelRatio: 0.02,
      animations: "disabled",
      mask: dynamicMasks(page),
    });
  });

  test("Basket visual snapshot @visual", async ({ page }) => {
    await page.goto("/?only_comparable=true");
    const firstCard = page
      .getByRole("region", { name: "Catálogo de productos" })
      .getByRole("article")
      .first();
    await firstCard.getByRole("button", { name: "Lista", exact: true }).click();

    await page
      .getByRole("navigation", { name: "Navegación principal" })
      .getByRole("button", { name: /^Mi Lista 1\b/ })
      .click();
    const basket = page.getByRole("dialog", { name: "Mi Lista" });
    await basket.getByRole("link", { name: "Optimizador y Duelo" }).click();
    await expect(page).toHaveURL(/\/lista/);
    await expect(basket).toBeHidden();
    await expect(
      page.getByRole("region", { name: "Comparación en una sola tienda" }),
    ).toBeVisible();
    await expect(
      page
        .getByRole("region", { name: "Resultado de la optimización" })
        .getByText("Total estimado", { exact: true }),
    ).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    await page.evaluate(() => window.scrollTo(0, 0));

    await expect(page).toHaveScreenshot("basket.png", {
      maxDiffPixelRatio: 0.02,
      animations: "disabled",
      mask: dynamicMasks(page),
    });
  });
});
