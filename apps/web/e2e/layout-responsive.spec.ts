import type { Page } from "@playwright/test";

import {
  assertNoHorizontalOverflow,
  expect,
  openComparableProductFromCatalog,
  test,
} from "./fixtures";

async function assertAdSlotsHealthy(page: Page, viewportWidth: number) {
  const slots = page.locator("aside[data-ad-slot-variant]");
  const count = await slots.count();
  for (let i = 0; i < count; i++) {
    const slot = slots.nth(i);
    const variant = await slot.getAttribute("data-ad-slot-variant");
    if (variant === "sidebar" && viewportWidth < 1024) {
      await expect(slot).toBeHidden();
      continue;
    }
    if (await slot.isVisible()) {
      const box = await slot.boundingBox();
      expect(box).not.toBeNull();
      if (box) {
        expect(box.x).toBeGreaterThanOrEqual(-1);
        expect(box.x + box.width).toBeLessThanOrEqual(viewportWidth + 1);
        expect(box.height).toBeGreaterThanOrEqual(88);
      }
    }
  }
}

test.describe("Responsive layout & visual regression guards", () => {
  test("HomePage: zero horizontal overflow, MobileBottomNav non-occlusion & AdSlot health", async ({
    page,
  }) => {
    const viewport = page.viewportSize() ?? { width: 1280, height: 800 };
    await page.goto("/");
    await expect(page.locator("main article").first()).toBeVisible();

    await assertNoHorizontalOverflow(page);
    await assertAdSlotsHealthy(page, viewport.width);

    const bottomNav = page.getByRole("navigation", {
      name: "Navegación móvil inferior",
    });

    if (viewport.width < 768) {
      await expect(bottomNav).toBeVisible();

      const firstCardCta = page
        .locator("main article button", { hasText: /Lista/i })
        .first();
      await expect(firstCardCta).toBeVisible();
      await firstCardCta.click({ trial: true });

      await page.evaluate(() =>
        window.scrollTo(0, document.documentElement.scrollHeight),
      );
      const navBox = await bottomNav.boundingBox();
      const footerBox = await page.locator("footer").boundingBox();
      expect(navBox).not.toBeNull();
      expect(footerBox).not.toBeNull();
      if (navBox && footerBox) {
        expect(footerBox.y + footerBox.height).toBeLessThanOrEqual(
          navBox.y + 2,
        );
      }

      const footerLink = page
        .locator("footer")
        .getByRole("link", { name: "Contacto" });
      await footerLink.scrollIntoViewIfNeeded();
      await footerLink.click({ trial: true });
    } else {
      await expect(bottomNav).toBeHidden();
    }
  });

  test("ProductDetailPage: comparison row bounds, MobileBottomNav/sticky bar & AdSlot health", async ({
    page,
  }) => {
    const viewport = page.viewportSize() ?? { width: 1280, height: 800 };
    await openComparableProductFromCatalog(page, { query: "arroz" });

    const comparisonSection = page.locator(
      'section[aria-label="Comparativa por supermercado"]',
    );
    await expect(comparisonSection).toBeVisible();
    await expect(
      page.getByRole("heading", {
        name: "Evolución de precios por supermercado",
      }),
    ).toBeVisible();

    await assertNoHorizontalOverflow(page);
    await assertAdSlotsHealthy(page, viewport.width);

    if (viewport.width >= 640) {
      const table = comparisonSection.locator("table");
      const tableBox = await table.boundingBox();
      expect(tableBox).not.toBeNull();
      const rows = comparisonSection.locator("tbody tr");
      const count = await rows.count();
      expect(count).toBeGreaterThanOrEqual(2);
      for (let i = 0; i < count; i++) {
        const rowBox = await rows.nth(i).boundingBox();
        expect(rowBox).not.toBeNull();
        if (rowBox && tableBox) {
          expect(rowBox.height).toBeGreaterThanOrEqual(40);
          expect(rowBox.height).toBeLessThanOrEqual(240);
          expect(rowBox.x).toBeGreaterThanOrEqual(tableBox.x - 1);
          expect(rowBox.x + rowBox.width).toBeLessThanOrEqual(
            tableBox.x + tableBox.width + 1,
          );
        }
      }
    } else {
      const sectionBox = await comparisonSection.boundingBox();
      expect(sectionBox).not.toBeNull();
      const cards = comparisonSection.locator("article");
      const count = await cards.count();
      expect(count).toBeGreaterThanOrEqual(2);
      for (let i = 0; i < count; i++) {
        const cardBox = await cards.nth(i).boundingBox();
        expect(cardBox).not.toBeNull();
        if (cardBox && sectionBox) {
          expect(cardBox.height).toBeGreaterThanOrEqual(80);
          expect(cardBox.height).toBeLessThanOrEqual(360);
          expect(cardBox.x).toBeGreaterThanOrEqual(sectionBox.x - 1);
          expect(cardBox.x + cardBox.width).toBeLessThanOrEqual(
            sectionBox.x + sectionBox.width + 1,
          );
        }
      }
    }

    if (viewport.width < 768) {
      const bottomNav = page.getByRole("navigation", {
        name: "Navegación móvil inferior",
      });
      const stickyBar = page.getByTestId("mobile-sticky-bar");
      await expect(bottomNav).toBeVisible();
      await expect(stickyBar).toBeVisible();

      const navBox = await bottomNav.boundingBox();
      const stickyBox = await stickyBar.boundingBox();
      expect(navBox).not.toBeNull();
      expect(stickyBox).not.toBeNull();
      if (navBox && stickyBox) {
        expect(stickyBox.y + stickyBox.height).toBeLessThanOrEqual(
          navBox.y + 2,
        );
      }

      await page
        .getByRole("button", { name: /Añadir a Mi Lista/i })
        .click({ trial: true });
      await stickyBar.getByRole("button").first().click({ trial: true });

      const footerLink = page
        .locator("footer")
        .getByRole("link", { name: "Contacto" });
      await footerLink.scrollIntoViewIfNeeded();
      await footerLink.click({ trial: true });
    }
  });

  test("BasketPage: zero horizontal overflow, MobileBottomNav non-occlusion & AdSlot health", async ({
    page,
  }) => {
    const viewport = page.viewportSize() ?? { width: 1280, height: 800 };
    await page.goto("/?only_comparable=true");

    const addBtn = page
      .locator("main article button", { hasText: /Lista/i })
      .first();
    await expect(addBtn).toBeVisible();
    await addBtn.click();

    await page
      .getByRole("navigation", { name: "Navegación principal" })
      .getByRole("link", { name: /Mi Lista/i })
      .click();
    await expect(page).toHaveURL(/\/lista/);
    await expect(page.getByText(/Mejor tienda única/i)).toBeVisible();
    await expect(page.getByText(/Split óptimo/i)).toBeVisible();

    await assertNoHorizontalOverflow(page);
    await assertAdSlotsHealthy(page, viewport.width);

    if (viewport.width < 768) {
      const bottomNav = page.getByRole("navigation", {
        name: "Navegación móvil inferior",
      });
      await expect(bottomNav).toBeVisible();

      await page
        .getByRole("link", { name: /Compartir por WhatsApp/i })
        .click({ trial: true });
      await page
        .locator("main")
        .getByRole("button", { name: /^Aumentar /i })
        .first()
        .click({ trial: true });

      await page.evaluate(() =>
        window.scrollTo(0, document.documentElement.scrollHeight),
      );
      const navBox = await bottomNav.boundingBox();
      const footerBox = await page.locator("footer").boundingBox();
      expect(navBox).not.toBeNull();
      expect(footerBox).not.toBeNull();
      if (navBox && footerBox) {
        expect(footerBox.y + footerBox.height).toBeLessThanOrEqual(
          navBox.y + 2,
        );
      }

      const footerLink = page
        .locator("footer")
        .getByRole("link", { name: "Contacto" });
      await footerLink.scrollIntoViewIfNeeded();
      await footerLink.click({ trial: true });
    }
  });
});
