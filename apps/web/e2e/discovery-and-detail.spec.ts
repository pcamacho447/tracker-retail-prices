import {
  assertNoCriticalAxeViolations,
  assertSafeExternalLinks,
  assertVisibleImagesLoaded,
  expect,
  openComparableProductFromCatalog,
  test,
} from "./fixtures";

test.describe("Catalog discovery & product detail", () => {
  test("HomePage: live catalog, dynamic category navigation, and search with synonyms", async ({
    page,
  }) => {
    await page.goto("/");

    await expect(
      page.getByRole("heading", { level: 1, name: /Compara precios reales/i }),
    ).toBeVisible();
    await expect(
      page.getByRole("heading", { level: 2, name: "Bajadas reales de hoy" }),
    ).toBeVisible();

    const firstCard = page.locator("main article").first();
    await expect(firstCard).toBeVisible();
    await assertVisibleImagesLoaded(page);

    const categoryNav = page.getByRole("navigation", {
      name: "Categorías del catálogo",
    });
    const firstCategoryBtn = categoryNav.getByRole("button").first();
    await expect(firstCategoryBtn).toBeVisible();
    await firstCategoryBtn.click();

    await expect(page).toHaveURL(/department=/);
    const categoryPageLink = page.getByRole("link", {
      name: /Ver página de .+ →/i,
    });
    await expect(categoryPageLink).toBeVisible();
    await categoryPageLink.click();

    await expect(page).toHaveURL(/\/categoria\/[^/?#]+/);
    await expect(
      page.getByRole("heading", {
        level: 1,
        name: /Precios de .+ en supermercados del Perú/i,
      }),
    ).toBeVisible();
    await expect(page.locator("main article").first()).toBeVisible();

    await page
      .getByRole("link", { name: "CanastaPE" })
      .first()
      .click();
    await expect(page).toHaveURL(/\/(\?.*)?$/);

    const searchInput = page.getByRole("searchbox", {
      name: "Buscar productos",
    });
    await expect(searchInput).toBeVisible();

    const paltaResponsePromise = page.waitForResponse(
      (res) =>
        res.url().includes("/api/v1/search") &&
        res.url().includes("palta") &&
        res.status() === 200,
    );
    await searchInput.fill("palta");
    await searchInput.press("Enter");
    await paltaResponsePromise;
    await expect(page).toHaveURL(/q=palta/);
    await expect(page.locator("main article").first()).toBeVisible();

    const aguacateResponsePromise = page.waitForResponse(
      (res) =>
        res.url().includes("/api/v1/search") &&
        res.url().includes("aguacate") &&
        res.status() === 200,
    );
    await searchInput.fill("aguacate");
    await searchInput.press("Enter");
    await aguacateResponsePromise;
    await expect(page).toHaveURL(/q=aguacate/);
    await expect(page.locator("main article").first()).toBeVisible();

    await assertNoCriticalAxeViolations(page);
  });

  test("ProductDetailPage: title, PEN prices, comparison rows, PriceHistoryChart, InfoPopover, images & external links", async ({
    page,
  }) => {
    const viewport = page.viewportSize() ?? { width: 1280, height: 800 };
    await openComparableProductFromCatalog(page, { retailer: "tottus" });

    const heroSection = page.locator("main section").first();
    await expect(heroSection.getByText("Mejor precio normal")).toBeVisible();
    await expect(
      heroSection.locator(".price-pen").first(),
    ).toHaveText(/S\/\s*\d+\.\d{2}/);

    const comparisonSection = page.locator(
      'section[aria-label="Comparativa por supermercado"]',
    );
    await expect(
      comparisonSection.getByRole("heading", {
        name: "Comparativa por supermercado",
      }),
    ).toBeVisible();

    const rows =
      viewport.width >= 640
        ? comparisonSection.locator("tbody tr")
        : comparisonSection.locator("article");
    const rowCount = await rows.count();
    expect(rowCount).toBeGreaterThanOrEqual(2);
    await expect(rows.first()).toBeVisible();
    await expect(rows.last()).toBeVisible();

    for (let i = 0; i < rowCount; i++) {
      await expect(rows.nth(i)).toContainText(/S\/\s*\d+\.\d{2}/);
    }

    const infoBtn = page
      .getByRole("button", {
        name: /Información sobre stock online sin confirmar|Detalle de oferta inflada/i,
      })
      .first();
    if ((await infoBtn.count()) > 0) {
      await infoBtn.click();
      const popoverContent = page.getByText(
        /verifica stock antes de comprar|mediana de los últimos 30 días/i,
      );
      await expect(popoverContent).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(popoverContent).toBeHidden();
    } else {
      await expect(
        page.getByRole("button", { name: /Añadir a Mi Lista/i }),
      ).toBeEnabled();
      await expect(
        page.getByRole("button", { name: /Crear alerta/i }),
      ).toBeEnabled();
    }

    const chartHeading = page.getByRole("heading", {
      name: "Evolución de precios por supermercado",
    });
    await chartHeading.scrollIntoViewIfNeeded();
    await expect(chartHeading).toBeVisible();
    await expect(page.locator(".recharts-surface").first()).toBeVisible();

    await page.getByRole("button", { name: "7d" }).click();
    await expect(page.locator(".recharts-surface").first()).toBeVisible();

    await page.getByRole("button", { name: "Barras" }).click();
    await expect(page.locator(".recharts-surface").first()).toBeVisible();

    await page.evaluate(() => window.scrollTo(0, 0));
    await assertVisibleImagesLoaded(page);
    await assertSafeExternalLinks(page);
    await assertNoCriticalAxeViolations(page);
  });
});
