import {
  expect,
  openComparableProductFromCatalog,
  test,
} from "./fixtures";

test.describe("Basket, favorites & price alerts persistence", () => {
  test("Basket flow: add from ProductDetail, persist across reload, update qty/cards & optimize totals", async ({
    page,
  }) => {
    const { productName } = await openComparableProductFromCatalog(page, {
      query: "arroz",
    });

    await page.getByRole("button", { name: /Añadir a Mi Lista/i }).click();
    await expect(page.getByTestId("nav-basket-count")).toHaveText("1");

    const mainNav = page.getByRole("navigation", {
      name: "Navegación principal",
    });
    await mainNav.getByRole("link", { name: /Mi Lista/i }).click();

    await expect(page).toHaveURL(/\/lista/);
    await expect(
      page.getByRole("heading", { level: 1, name: "Mi Lista Inteligente" }),
    ).toBeVisible();
    await expect(page.getByText(productName)).toBeVisible();
    await expect(page.getByText(/Mejor tienda única/i)).toBeVisible();
    await expect(page.getByText(/Split óptimo/i)).toBeVisible();
    await expect(
      page.locator("main .price-pen").first(),
    ).toHaveText(/S\/\s*\d+\.\d{2}/);

    await page.reload();
    await expect(page.getByTestId("nav-basket-count")).toHaveText("1");
    await expect(page.getByText(productName)).toBeVisible();
    await expect(page.getByText(/Mejor tienda única/i)).toBeVisible();

    const qtyOptimizePromise = page.waitForResponse(
      (res) =>
        res.url().includes("/api/v1/basket/optimize") &&
        res.request().method() === "POST" &&
        res.status() === 200,
    );
    await page
      .locator("main")
      .getByRole("button", { name: /^Aumentar /i })
      .first()
      .click();
    await qtyOptimizePromise;
    await expect(page.getByTestId("nav-basket-count")).toHaveText("2");

    const cardBtn = page.getByRole("button", {
      name: "Cencosud",
      exact: true,
    });
    const cardOptimizePromise = page.waitForResponse(
      (res) =>
        res.url().includes("/api/v1/basket/optimize") &&
        res.request().method() === "POST" &&
        res.status() === 200,
    );
    await cardBtn.click();
    await cardOptimizePromise;
    await expect(cardBtn).toHaveAttribute("aria-pressed", "true");

    await page.reload();
    await expect(page.getByTestId("nav-basket-count")).toHaveText("2");
    await expect(
      page.getByRole("button", { name: "Cencosud", exact: true }),
    ).toHaveAttribute("aria-pressed", "true");

    const stored = await page.evaluate(() =>
      localStorage.getItem("canastape-basket"),
    );
    expect(stored).not.toBeNull();
    expect(stored).not.toContain("selling_price_cents");
    expect(stored).not.toContain("line_total_cents");
  });

  test("Favorites flow: toggle favorite, inspect FavoritesDrawer & persist across reload", async ({
    page,
  }) => {
    const { productName } = await openComparableProductFromCatalog(page, {
      query: "leche",
    });

    await page
      .getByRole("button", { name: "Guardar en favoritos" })
      .click();
    await expect(page.getByTestId("nav-favorites-count")).toHaveText("1");
    await expect(
      page.getByRole("button", { name: "Quitar de favoritos" }),
    ).toHaveAttribute("aria-pressed", "true");

    const mainNav = page.getByRole("navigation", {
      name: "Navegación principal",
    });
    await mainNav.getByRole("button", { name: /^Favoritos/i }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    await expect(
      dialog.getByRole("heading", { name: "Mis Favoritos" }),
    ).toBeVisible();
    await expect(dialog.getByText(productName)).toBeVisible();

    await page.reload();
    await expect(page.getByTestId("nav-favorites-count")).toHaveText("1");

    await mainNav.getByRole("button", { name: /^Favoritos/i }).click();
    await expect(dialog).toBeVisible();
    await expect(dialog.getByText(productName)).toBeVisible();

    await dialog.getByRole("button", { name: "Quitar" }).click();
    await expect(
      dialog.getByText("Aún no tienes favoritos"),
    ).toBeVisible();
    await dialog.getByRole("button", { name: "Cerrar favoritos" }).click();
    await expect(dialog).toBeHidden();
  });

  test("PriceAlertModal flow: create valid alert, confirm UI feedback & verify persistence", async ({
    page,
  }) => {
    await openComparableProductFromCatalog(page, { query: "aceite" });

    await page.getByRole("button", { name: "Crear alerta" }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    await expect(
      dialog.getByRole("heading", { name: "Alerta de bajada de precio" }),
    ).toBeVisible();

    const priceInput = dialog.getByLabel("Avísame cuando baje de (S/)");
    await expect(priceInput).toBeVisible();
    const currentPriceValue = Number(await priceInput.inputValue());
    if (!Number.isFinite(currentPriceValue) || currentPriceValue <= 0) {
      await dialog.getByRole("button", { name: /^-10%/ }).click();
    }

    await dialog
      .getByLabel("Correo electrónico")
      .fill("qa.e2e@canastape.test");
    await dialog.getByRole("button", { name: "Guardar alerta" }).click();

    await expect(dialog.getByText("Alerta guardada")).toBeVisible();
    await expect(
      dialog.getByText("qa.e2e@canastape.test"),
    ).toBeVisible();
    await dialog.getByRole("button", { name: "Listo" }).click();
    await expect(dialog).toBeHidden();

    const activeAlertBtn = page.getByRole("button", {
      name: /Alerta:\s*S\/\s*\d+\.\d{2}/i,
    });
    await expect(activeAlertBtn).toBeVisible();

    await page.reload();
    await expect(activeAlertBtn).toBeVisible();
    await activeAlertBtn.click();

    await expect(dialog).toBeVisible();
    await expect(
      dialog.getByText("Alertas guardadas para este producto"),
    ).toBeVisible();
    await expect(
      dialog.getByText("qa.e2e@canastape.test"),
    ).toBeVisible();
  });
});
