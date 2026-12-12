import { randomUUID } from "node:crypto";

import { expect, openComparableProductFromCatalog, test } from "./fixtures";

test("Una cuenta recupera su lista sincronizada después de cerrar sesión", async ({ page }) => {
  const email = `e2e-${randomUUID()}@example.com`;
  const password = randomUUID();
  const listName = "Compra semanal de prueba";
  await openComparableProductFromCatalog(page, { query: "arroz" });
  await page.getByRole("button", { name: /Añadir a Mi Lista/i }).click();
  const basketCount = page.getByTestId("nav-basket-count");
  await expect(basketCount).toHaveText("1");

  const account = page.getByRole("dialog", { name: "Mi cuenta" });
  const signIn = page.getByRole("button", { name: "Ingresar a Cuenta", exact: true });
  await signIn.click();
  await account.getByRole("button", { name: "Crear cuenta", exact: true }).click();
  await account.getByLabel("Correo electrónico").fill(email);
  await account.getByLabel("Contraseña").fill(password);
  const mergeResponse = page.waitForResponse((response) =>
    new URL(response.url()).pathname === "/api/v1/account/merge" && response.ok(),
  );
  await account.getByRole("button", { name: "Crear cuenta y sincronizar" }).click();
  expect((await mergeResponse).headers()["cache-control"]).toBe("no-store, private");
  await expect(account.getByText("Cuenta sincronizada")).toBeVisible();

  await account.getByRole("button", { name: "Listas guardadas" }).click();
  const lists = page.getByRole("dialog", { name: "Listas guardadas" });
  await lists.getByRole("textbox", { name: "Nombre de la lista" }).fill(listName);
  await lists.getByRole("button", { name: "Guardar Mi lista" }).click();
  const savedList = lists.getByRole("listitem").filter({ hasText: listName });
  await expect(savedList.getByText(/^1 producto/)).toBeVisible();

  await lists.getByRole("button", { name: "Cerrar listas guardadas" }).click();
  await page.getByRole("button", { name: "Cuenta", exact: true }).click();
  await account.getByRole("button", { name: "Cerrar sesión" }).click();
  await expect(account.getByRole("button", { name: "Ingresar y sincronizar" })).toBeVisible();
  await page.reload();
  await signIn.click();
  await account.getByLabel("Correo electrónico").fill(email);
  await account.getByLabel("Contraseña").fill(password);
  await account.getByRole("button", { name: "Ingresar y sincronizar" }).click();
  await expect(account.getByText("Cuenta sincronizada")).toBeVisible();
  await account.getByRole("button", { name: "Listas guardadas" }).click();
  await expect(savedList.getByRole("heading", { name: listName })).toBeVisible();
  await expect(savedList.getByText(/^1 producto/)).toBeVisible();
});
