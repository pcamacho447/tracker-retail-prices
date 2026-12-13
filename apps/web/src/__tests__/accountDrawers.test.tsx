import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";

import { AccountModal } from "@/components/AccountModal";
import { SavedListsDrawer } from "@/components/SavedListsDrawer";
import { useBasketStore } from "@/store/basketStore";

beforeEach(() => {
  localStorage.clear();
  useBasketStore.getState().clearBasket();
});

it("offers saved lists without requiring a guest to sign in", async () => {
  const user = userEvent.setup();
  const openLists = vi.fn();
  render(<AccountModal open onOpenChange={vi.fn()} onOpenLists={openLists} />);

  await user.click(screen.getByRole("button", { name: "Listas guardadas" }));
  expect(openLists).toHaveBeenCalledOnce();
  expect(screen.getByLabelText("Correo electrónico")).toHaveValue("");
});

it("saves, renames, loads and deletes a guest list across drawer mounts", async () => {
  const user = userEvent.setup();
  const changeOpen = vi.fn();
  useBasketStore.getState().addItem("rice", 2, "Arroz");
  const first = render(<SavedListsDrawer open onOpenChange={changeOpen} />);

  await user.type(screen.getByRole("textbox", { name: "Nombre de la lista" }), "Mercado");
  await user.click(screen.getByRole("button", { name: "Guardar Mi lista" }));
  expect(screen.getByText("Mercado")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Editar Mercado" }));
  const name = screen.getByRole("textbox", { name: "Editar nombre" });
  await user.clear(name);
  await user.type(name, "Sábado");
  await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
  first.unmount();

  useBasketStore.getState().clearBasket();
  render(<SavedListsDrawer open onOpenChange={changeOpen} />);
  await user.click(screen.getByRole("button", { name: "Cargar Sábado" }));
  expect(useBasketStore.getState().items.rice.qty).toBe(2);
  expect(changeOpen).toHaveBeenCalledWith(false);
  await user.click(screen.getByRole("button", { name: "Eliminar Sábado" }));
  expect(screen.getByText("Aún no tienes listas guardadas.")).toBeInTheDocument();
});
