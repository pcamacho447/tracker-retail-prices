import createClient from "openapi-fetch";

import { ApiError } from "./client";
import type { components, paths } from "./generated/account";

type Schema = components["schemas"];

export type AccountUser = Schema["User"];
export type LoginInput = Schema["LoginInput"];
export type RegisterInput = Schema["RegisterInput"];
export type AccountState = Schema["AccountState"];
export type GuestMerge = Schema["GuestMerge"];
export type SavedList = Schema["SavedList"];
export type ListCreate = Schema["ListCreate"];
export type ListPatch = Schema["ListPatch"];
export type ListExportFormat = "json" | "csv";
export type AccountPantryItem = Schema["PantryItem"];
export type PantryCreate = Schema["PantryCreate"];
export type PantryPatch = Schema["PantryPatch"];
export type AccountPriceAlert = Schema["PriceAlert"];
export type AlertCreate = Schema["AlertCreate"];
export type AlertPatch = Schema["AlertPatch"];
export type CardProgram = Schema["CardProgram"];

const client = createClient<paths>({
  baseUrl: typeof window !== "undefined" && window.location.origin.startsWith("http")
    ? window.location.origin
    : "http://localhost",
  credentials: "same-origin",
  headers: { "X-Requested-With": "fetch" },
  fetch: (request: Request) => globalThis.fetch(request),
});

function checkResponse(response: Response, message: string) {
  if (!response.ok) throw new ApiError(message, response.status);
}

function readData<T>(result: { data?: T; response: Response }, message: string): T {
  checkResponse(result.response, message);
  if (result.data === undefined) throw new ApiError(message, result.response.status);
  return result.data;
}

export async function loginAccount(body: LoginInput): Promise<AccountUser> {
  const result = await client.POST("/api/v1/auth/login", { body });
  const message = result.response.status === 401
    ? "El correo o la contraseña son incorrectos."
    : "No se pudo iniciar sesión.";
  return readData(result, message).user;
}

export async function registerAccount(body: RegisterInput): Promise<AccountUser> {
  const result = await client.POST("/api/v1/auth/register", { body });
  const message = result.response.status === 409
    ? "Ya existe una cuenta con ese correo."
    : "No se pudo crear la cuenta.";
  return readData(result, message).user;
}

export async function getAccountUser(): Promise<AccountUser> {
  return readData(await client.GET("/api/v1/auth/me"), "No se pudo verificar la sesión.");
}

export async function logoutAccount(): Promise<void> {
  const { response } = await client.POST("/api/v1/auth/logout");
  checkResponse(response, "No se pudo cerrar la sesión.");
}

export async function mergeGuestAccount(body: GuestMerge): Promise<AccountState> {
  return readData(await client.POST("/api/v1/account/merge", { body }), "No se pudo sincronizar la cuenta.");
}

export async function replaceCardWallet(cards_held: CardProgram[]): Promise<Schema["CardWallet"]> {
  return readData(await client.PUT("/api/v1/account/cards", { body: { cards_held } }), "No se pudieron guardar las tarjetas.");
}

export async function listSavedLists(signal?: AbortSignal): Promise<SavedList[]> {
  return readData(await client.GET("/api/v1/account/lists", { signal }), "No se pudieron cargar las listas.");
}

export async function createSavedList(body: ListCreate): Promise<SavedList> {
  return readData(await client.POST("/api/v1/account/lists", { body }), "No se pudo guardar la lista.");
}

export async function updateSavedList(list_id: string, body: ListPatch): Promise<SavedList> {
  return readData(await client.PATCH("/api/v1/account/lists/{list_id}", {
    params: { path: { list_id } }, body,
  }), "No se pudo actualizar la lista.");
}

export async function deleteSavedList(list_id: string): Promise<void> {
  const { response } = await client.DELETE("/api/v1/account/lists/{list_id}", {
    params: { path: { list_id } },
  });
  checkResponse(response, "No se pudo eliminar la lista.");
}

export async function exportSavedList(list_id: string, format: ListExportFormat): Promise<Blob> {
  return readData(await client.GET("/api/v1/account/lists/{list_id}/export", {
    params: { path: { list_id }, query: { format } },
    parseAs: "blob",
  }), "No se pudo exportar la lista.");
}

export async function listPantryItems(): Promise<AccountPantryItem[]> {
  return readData(await client.GET("/api/v1/account/pantry"), "No se pudo cargar la despensa.");
}

export async function createPantryItem(body: PantryCreate): Promise<AccountPantryItem> {
  return readData(await client.POST("/api/v1/account/pantry", { body }), "No se pudo guardar el producto en la despensa.");
}

export async function updatePantryItem(pantry_item_id: string, body: PantryPatch): Promise<AccountPantryItem> {
  return readData(await client.PATCH("/api/v1/account/pantry/{pantry_item_id}", {
    params: { path: { pantry_item_id } }, body,
  }), "No se pudo actualizar el producto de la despensa.");
}

export async function createPriceAlert(body: AlertCreate): Promise<AccountPriceAlert> {
  return readData(await client.POST("/api/v1/account/alerts", { body }), "No se pudo crear la alerta.");
}

export async function updatePriceAlert(alert_id: string, body: AlertPatch): Promise<AccountPriceAlert> {
  return readData(await client.PATCH("/api/v1/account/alerts/{alert_id}", {
    params: { path: { alert_id } }, body,
  }), "No se pudo actualizar la alerta.");
}

export async function deletePriceAlert(alert_id: string): Promise<void> {
  const { response } = await client.DELETE("/api/v1/account/alerts/{alert_id}", {
    params: { path: { alert_id } },
  });
  checkResponse(response, "No se pudo eliminar la alerta.");
}
