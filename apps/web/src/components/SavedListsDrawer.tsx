import { Dialog } from "@base-ui/react/dialog";
import { X } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";

import {
  createSavedList,
  deleteSavedList,
  exportSavedList,
  listSavedLists,
  updateSavedList,
  type ListCreate,
  type ListExportFormat,
  type ListPatch,
  type SavedList,
} from "@/api/account";
import { ApiError } from "@/api/client";
import { Button } from "@/components/ui/button";
import { useAuthStore } from "@/store/authStore";
import { migrateBasketState, useBasketStore } from "@/store/basketStore";

type SavedListsDrawerProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
};

const LOCAL_LISTS_KEY = "canastape-saved-lists";
const inputClass = "min-h-11 w-full min-w-0 rounded-sm border border-[var(--hairline-strong)] bg-[var(--canvas)] px-3";

function guestLists(): SavedList[] {
  try {
    const lists: unknown = JSON.parse(localStorage.getItem(LOCAL_LISTS_KEY) ?? "[]");
    return Array.isArray(lists) ? lists.filter((list: SavedList) =>
      typeof list?.list_id === "string" && typeof list.name === "string" && Array.isArray(list.items),
    ) : [];
  } catch {
    return [];
  }
}

function basketContents() {
  const basket = useBasketStore.getState();
  return {
    items: Object.entries(basket.items).map(([trade_item_id, item]) => ({
      trade_item_id,
      qty: item.qty,
      ...(item.name ? { cached_name: item.name } : {}),
    })),
    include_listed_unknown: basket.includeListedUnknown,
    max_stores: basket.maxStores,
  };
}

function guestListPatch(patch: ListPatch) {
  const now = new Date().toISOString();
  const { items, ...changes } = patch;
  return { ...changes, ...(items ? { items: items.map((item) => ({ ...item, added_at: now })) } : {}), updated_at: now };
}

function guestExport(list: SavedList, format: ListExportFormat): Blob {
  if (format === "json") return new Blob([JSON.stringify(list, null, 2)], { type: "application/json" });
  const field = (value: string | null | undefined) => {
    const text = value ?? "";
    const safe = /^[\s\uFEFF]*[=+\-@]|^[\t\r\n]/.test(text) ? `'${text}` : text;
    return `"${safe.replaceAll('"', '""')}"`;
  };
  const rows = (list.items ?? []).map((item) => [field(item.trade_item_id), item.qty, field(item.cached_name)].join(","));
  return new Blob([["trade_item_id,qty,cached_name", ...rows].join("\r\n")], { type: "text/csv;charset=utf-8" });
}

function downloadList(file: Blob, listId: string, format: ListExportFormat) {
  const url = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = url;
  link.download = `canastape-${listId}.${format}`;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function SavedListsDrawer({ open, onOpenChange }: SavedListsDrawerProps) {
  const status = useAuthStore((state) => state.status);
  const userId = useAuthStore((state) => state.user?.user_id);
  const accountId = status === "authenticated" ? userId : undefined;
  const [storedLists, setStoredLists] = useState<{ accountId?: string; lists: SavedList[] }>({ lists: [] });
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [reload, setReload] = useState(0);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<SavedList | null>(null);
  const [editName, setEditName] = useState("");
  const [copyContents, setCopyContents] = useState(false);

  const lists = storedLists.accountId === accountId ? storedLists.lists : [];
  const unavailable = pending || loading || status === "syncing";

  useEffect(() => {
    if (!open) return;
    setError("");
    setLoadError("");
    setLoading(false);
    setEditing(null);
    setName("");
    if (status === "syncing") return;
    if (!accountId) {
      setStoredLists({ lists: guestLists() });
      return;
    }

    const controller = new AbortController();
    setLoading(true);
    void listSavedLists(controller.signal).then((response) => {
      if (!controller.signal.aborted) setStoredLists({ accountId, lists: response });
    }).catch(() => {
      if (!controller.signal.aborted) setLoadError("No se pudieron cargar las listas.");
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [accountId, open, reload, status]);

  function sameSession() {
    const state = useAuthStore.getState();
    return state.status === (accountId ? "authenticated" : "guest") && state.user?.user_id === accountId;
  }

  function saveLocal(lists: SavedList[]) {
    localStorage.setItem(LOCAL_LISTS_KEY, JSON.stringify(lists));
    setStoredLists({ lists });
  }

  async function perform(action: () => Promise<void>) {
    if (unavailable || !sameSession()) return;
    setPending(true);
    setError("");
    try {
      await action();
    } catch (cause) {
      if (sameSession()) setError(cause instanceof ApiError ? cause.message : "No se pudo completar la acción. Puedes reintentar.");
    } finally {
      setPending(false);
    }
  }

  function saveBasket(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!name.trim()) return;
    const newList: ListCreate = { ...basketContents(), name: name.trim() };
    void perform(async () => {
      if (accountId) {
        const saved = await createSavedList(newList);
        if (!sameSession()) return;
        setStoredLists(({ lists }) => ({ accountId, lists: [...lists, saved] }));
      } else {
        const list: SavedList = {
          ...guestListPatch(newList),
          list_id: `local-${crypto.randomUUID()}`,
          name: newList.name,
          is_active: false,
          created_at: new Date().toISOString(),
        };
        saveLocal([...guestLists(), list]);
      }
      setName("");
    });
  }

  function editList(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editing || !editName.trim()) return;
    const patch: ListPatch = { name: editName.trim(), ...(copyContents ? basketContents() : {}) };
    const id = editing.list_id;
    void perform(async () => {
      if (accountId) {
        const updated = await updateSavedList(id, patch);
        if (!sameSession()) return;
        setStoredLists(({ lists }) => ({ accountId, lists: lists.map((list) => list.list_id === id ? updated : list) }));
      } else {
        saveLocal(guestLists().map((list) => list.list_id === id ? { ...list, ...guestListPatch(patch) } : list));
      }
      setEditing(null);
    });
  }

  function loadList(list: SavedList) {
    void perform(async () => {
      const selected = accountId ? await updateSavedList(list.list_id, { is_active: true }) : list;
      if (!sameSession()) return;
      const basket = migrateBasketState({
        items: Object.fromEntries((selected.items ?? []).map((item) => [item.trade_item_id, {
          qty: item.qty, name: item.cached_name, addedAt: item.added_at,
        }])),
        cards: useBasketStore.getState().cards,
        includeListedUnknown: selected.include_listed_unknown,
        maxStores: selected.max_stores,
      }, 1);
      useBasketStore.setState(basket);
      onOpenChange(false);
    });
  }

  function removeList(list: SavedList) {
    void perform(async () => {
      const remaining = (lists: SavedList[]) => lists.filter((entry) => entry.list_id !== list.list_id);
      if (accountId) {
        await deleteSavedList(list.list_id);
        if (!sameSession()) return;
        setStoredLists(({ lists }) => ({ accountId, lists: remaining(lists) }));
      } else {
        saveLocal(remaining(guestLists()));
      }
    });
  }

  function exportList(list: SavedList, format: ListExportFormat) {
    void perform(async () => {
      const file = accountId ? await exportSavedList(list.list_id, format) : guestExport(list, format);
      if (sameSession()) downloadList(file, list.list_id, format);
    });
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/40" />
        <Dialog.Popup className="fixed inset-y-0 right-0 z-50 flex w-full max-w-md flex-col border-l border-[var(--hairline)] bg-[var(--canvas)] text-[var(--ink)]">
          <header className="flex min-h-16 items-center justify-between gap-3 border-b border-[var(--hairline)] px-5">
            <Dialog.Title className="text-xl font-bold">Listas guardadas</Dialog.Title>
            <Dialog.Close aria-label="Cerrar listas guardadas" className="inline-flex min-h-11 min-w-11 cursor-pointer items-center justify-center text-[var(--ink-muted)] hover:text-[var(--ink)]">
              <X className="h-5 w-5" aria-hidden="true" />
            </Dialog.Close>
          </header>

          <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4 text-sm">
            {status === "guest" && <Dialog.Description className="text-[var(--ink-muted)]">Tus listas de invitado se guardan en este navegador.</Dialog.Description>}
            {status === "syncing" ? <p role="status">Esperando la sincronización de la cuenta…</p> : (
              <>
                <form className="space-y-2 border-b border-[var(--hairline)] pb-4" onSubmit={saveBasket}>
                  <label htmlFor="saved-list-name" className="block font-semibold">Nombre de la lista</label>
                  <div className="flex flex-wrap items-center gap-2 sm:flex-nowrap">
                    <input id="saved-list-name" className={inputClass} value={name} onChange={(event) => setName(event.target.value)} required />
                    <Button type="submit" className="min-h-11 shrink-0" disabled={unavailable || !name.trim()}>Guardar Mi lista</Button>
                  </div>
                </form>

                {loading && <p role="status">Cargando listas…</p>}
                {loadError && <div className="space-y-2"><p role="alert">{loadError}</p><Button size="sm" variant="secondary" onClick={() => setReload((count) => count + 1)}>Reintentar</Button></div>}
                {error && <p role="alert">{error}</p>}
                {!loading && !loadError && lists.length === 0 && <p className="text-[var(--ink-muted)]">Aún no tienes listas guardadas.</p>}

                {lists.length > 0 && (
                  <ul className="divide-y divide-[var(--hairline)]">
                    {lists.map((list) => (
                      <li key={list.list_id} className="space-y-2 py-3">
                        <h3 className="break-words font-semibold">{list.name}</h3>
                        <p className="text-xs text-[var(--ink-muted)]">{list.items?.length ?? 0} productos</p>
                        {editing?.list_id === list.list_id ? (
                          <form className="space-y-2" onSubmit={editList}>
                            <label className="block space-y-1"><span>Editar nombre</span><input className={inputClass} value={editName} onChange={(event) => setEditName(event.target.value)} required /></label>
                            <label className="flex min-h-10 items-center gap-2"><input type="checkbox" checked={copyContents} onChange={(event) => setCopyContents(event.target.checked)} /> Reemplazar productos con Mi lista</label>
                            <div className="flex flex-wrap gap-2">
                              <Button type="submit" size="sm" disabled={unavailable || !editName.trim()}>Guardar cambios</Button>
                              <Button size="sm" variant="ghost" onClick={() => setEditing(null)}>Cancelar</Button>
                            </div>
                          </form>
                        ) : (
                          <div className="flex flex-wrap gap-1">
                            <Button size="sm" onClick={() => loadList(list)} disabled={unavailable} aria-label={`Cargar ${list.name}`}>Cargar</Button>
                            <Button size="sm" variant="ghost" disabled={unavailable} aria-label={`Editar ${list.name}`} onClick={() => { setEditing(list); setEditName(list.name); setCopyContents(false); }}>Editar</Button>
                            <Button size="sm" variant="ghost" aria-label={`Exportar ${list.name} como JSON`} disabled={unavailable} onClick={() => exportList(list, "json")}>JSON</Button>
                            <Button size="sm" variant="ghost" aria-label={`Exportar ${list.name} como CSV`} disabled={unavailable} onClick={() => exportList(list, "csv")}>CSV</Button>
                            <Button size="sm" variant="ghost" aria-label={`Eliminar ${list.name}`} disabled={unavailable} onClick={() => removeList(list)}>Eliminar</Button>
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </>
            )}
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
