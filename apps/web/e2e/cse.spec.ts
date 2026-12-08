import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

async function assertNoHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
  );
  expect(overflow).toBe(false);
}

async function assertNoCriticalAxeViolations(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa"])
    .analyze();
  const severe = results.violations.filter(
    (v) => v.impact === "critical" || v.impact === "serious",
  );
  expect(severe).toEqual([]);
}

test.describe("CanastaPE CSE MVP E2E", () => {
  test("Home search (palta/aguacate), deals feed, and a11y", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByText("Bajadas reales de hoy")).toBeVisible();

    const searchInput = page.getByRole("searchbox", { name: "Buscar productos" });
    await searchInput.fill("palta");
    await searchInput.press("Enter");
    await expect(page).toHaveURL(/q=palta/);
    await expect(page.locator("article").first()).toBeVisible();

    await searchInput.fill("aguacate");
    await searchInput.press("Enter");
    await expect(page).toHaveURL(/q=aguacate/);
    await expect(page.locator("article").first()).toBeVisible();

    await assertNoHorizontalOverflow(page);
    await assertNoCriticalAxeViolations(page);
  });

  test("Product detail, lazy history chart, and Mi Lista persistence", async ({ page }) => {
    await page.goto("/?only_comparable=true&q=arroz");
    const firstProductLink = page.locator("article h2").first();
    await expect(firstProductLink).toBeVisible();
    await firstProductLink.click();

    await expect(page).toHaveURL(/\/producto\//);
    await expect(
      page.getByRole("heading", { name: "Comparativa por supermercado" }),
    ).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "Evolución de precios por supermercado" }),
    ).toBeVisible();

    // External store link & lazy Recharts SVG (Tendencia stock chart + 7d + Barras)
    await expect(
      page.getByRole("link", { name: "Ir a tienda" }).first(),
    ).toBeVisible();
    await expect(page.locator(".recharts-surface").first()).toBeVisible();
    await page.getByRole("button", { name: "7d" }).click();
    await expect(page.locator(".recharts-surface").first()).toBeVisible();
    await page.getByRole("button", { name: "Barras" }).click();
    await expect(page.locator(".recharts-surface").first()).toBeVisible();

    // Add to Mi Lista
    await page.getByRole("button", { name: /Añadir a Mi Lista/i }).click();
    await expect(page.getByTestId("nav-basket-count")).toHaveText("1");

    await assertNoHorizontalOverflow(page);
    await assertNoCriticalAxeViolations(page);

    // Add a second product from Home
    await page.goto("/?only_comparable=true&q=leche");
    await page.locator("article button", { hasText: /Lista/i }).first().click();
    await expect(page.getByTestId("nav-basket-count")).toHaveText("2");

    // Navigate to Mi Lista
    await page.getByRole("link", { name: /Mi Lista/i }).click();
    await expect(page).toHaveURL(/\/lista/);
    await expect(page.getByRole("heading", { name: "Mi Lista Inteligente" })).toBeVisible();
    await expect(page.getByText(/Mejor tienda única/i)).toBeVisible();
    await expect(page.getByText(/Split óptimo/i)).toBeVisible();

    // Increase qty & toggle card -> verify persistence across reload
    await page.getByRole("button", { name: /Aumentar/i }).first().click();
    await page.getByRole("button", { name: "Cencosud" }).click();
    await page.reload();
    await expect(page.getByTestId("nav-basket-count")).toHaveText("3");

    const stored = await page.evaluate(() => localStorage.getItem("canastape-basket"));
    expect(stored).not.toBeNull();
    expect(stored).not.toContain("selling_price_cents");
    expect(stored).not.toContain("line_total_cents");

    await assertNoHorizontalOverflow(page);
    await assertNoCriticalAxeViolations(page);
  });
});
