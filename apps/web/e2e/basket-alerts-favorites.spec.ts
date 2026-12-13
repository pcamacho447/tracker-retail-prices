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
    await mainNav.getByRole("button", { name: /^Mi Lista 1\b/ }).click();
    const basket = page.getByRole("dialog", { name: "Mi Lista" });
    await expect(
      basket.getByRole("link", { name: productName, exact: true }),
    ).toBeVisible();
    await basket.getByRole("link", { name: "Optimizador y Duelo" }).click();

    await expect(page).toHaveURL(/\/lista/);
    await expect(basket).toBeHidden();
    await expect(
      page.getByRole("heading", { level: 1, name: "Mi Lista Inteligente" }),
    ).toBeVisible();
    const main = page.getByRole("main");
    const productLink = main.getByRole("link", {
      name: productName,
      exact: true,
    });
    const result = main.getByRole("region", {
      name: "Resultado de la optimización",
    });
    const singleStoreRanking = main.getByRole("region", {
      name: "Comparación en una sola tienda",
    });
    await expect(productLink).toBeVisible();
    await expect(singleStoreRanking).toBeVisible();
    await expect(
      result.getByRole("heading", { name: "Mejor 1 sola tienda" }),
    ).toBeVisible();
    const estimatedTotal = result.getByText("Total estimado", { exact: true });
    await expect(estimatedTotal).toBeVisible();
    await expect(
      result.getByRole("paragraph").filter({ hasText: /^S\/ [\d,]+\.\d{2}$/ }),
    ).toBeVisible();

    await page.reload();
    await expect(page.getByTestId("nav-basket-count")).toHaveText("1");
    await expect(productLink).toBeVisible();
    await expect(estimatedTotal).toBeVisible();

    const qtyOptimizePromise = page.waitForResponse(
      (res) =>
        new URL(res.url()).pathname === "/api/v1/basket/optimize" &&
        res.request().method() === "POST" &&
        res.status() === 200 &&
        res.request().postDataJSON().items?.[0]?.qty === 2,
    );
    await main
      .getByRole("button", { name: `Aumentar ${productName}`, exact: true })
      .click();
    await qtyOptimizePromise;
    await expect(page.getByTestId("nav-basket-count")).toHaveText("2");

    const cardBtn = main.getByRole("button", {
      name: "Tarjeta Cencosud",
      exact: true,
    });
    await expect(cardBtn).toHaveAttribute("aria-pressed", "false");
    const cardOptimizePromise = page.waitForResponse(
      (res) =>
        new URL(res.url()).pathname === "/api/v1/basket/optimize" &&
        res.request().method() === "POST" &&
        res.status() === 200 &&
        res.request().postDataJSON().cards_held?.includes("Cencosud"),
    );
    await cardBtn.click();
    await cardOptimizePromise;
    await expect(cardBtn).toHaveAttribute("aria-pressed", "true");

    await page.reload();
    await expect(page.getByTestId("nav-basket-count")).toHaveText("2");
    await expect(cardBtn).toHaveAttribute("aria-pressed", "true");
    await expect(estimatedTotal).toBeVisible();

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
    const dialog = page.getByRole("dialog", { name: "Mis Favoritos" });
    await expect(dialog).toBeVisible();
    await expect(
      dialog.getByRole("heading", { name: "Mis Favoritos" }),
    ).toBeVisible();
    const favorite = dialog.getByRole("link", {
      name: productName,
      exact: true,
    });
    await expect(favorite).toBeVisible();

    await page.reload();
    await expect(page.getByTestId("nav-favorites-count")).toHaveText("1");

    await mainNav.getByRole("button", { name: /^Favoritos/i }).click();
    await expect(dialog).toBeVisible();
    await expect(favorite).toBeVisible();

    await dialog
      .getByRole("button", {
        name: `Quitar ${productName} de favoritos`,
        exact: true,
      })
      .click();
    await expect(
      dialog.getByText(/^Aún no tienes favoritos\./),
    ).toBeVisible();
    await dialog.getByRole("button", { name: "Cerrar favoritos" }).click();
    await expect(dialog).toBeHidden();
    await expect(page.getByTestId("nav-favorites-count")).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Guardar en favoritos" }),
    ).toHaveAttribute("aria-pressed", "false");
  });

  test("PriceAlertModal flow: create valid alert, confirm UI feedback & verify persistence", async ({
    page,
  }) => {
    await openComparableProductFromCatalog(page, { query: "aceite" });

    await page.getByRole("button", { name: "Crear alerta" }).click();
    const dialog = page.getByRole("dialog", {
      name: "Alerta de bajada de precio",
    });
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
    await expect(dialog.getByText(/Guardada en este navegador\./)).toBeVisible();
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
