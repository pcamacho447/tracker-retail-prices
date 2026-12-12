import { Dialog } from "@base-ui/react/dialog";
import { X } from "lucide-react";
import { useState, type FormEvent } from "react";

import type { CardProgram } from "@/api/account";
import { ApiError } from "@/api/client";
import { Button } from "@/components/ui/button";
import { useAuthStore } from "@/store/authStore";
import { usePantryStore } from "@/store/pantryStore";

type AccountModalProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onOpenLists: () => void;
};

const cardPrograms: CardProgram[] = ["Oh!", "CMR", "Cencosud"];
const inputClass = "min-h-11 w-full rounded-sm border border-[var(--hairline-strong)] bg-[var(--canvas)] px-3";

export function AccountModal({ open, onOpenChange, onOpenLists }: AccountModalProps) {
  const { user, status, login, register, logout, syncFromServer, syncError, cardsHeld, setCardsHeld, walletError } = useAuthStore();
  const pantry = usePantryStore((state) => state.items);
  const restock = usePantryStore((state) => state.restock);
  const [mode, setMode] = useState<"login" | "register">("login");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const syncing = status === "syncing";
  const registering = mode === "register";

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const email = String(fields.get("email") ?? "").trim();
    const password = String(fields.get("password") ?? "");
    const display_name = String(fields.get("display_name") ?? "").trim();
    setError("");
    try {
      if (registering) await register({ email, password, display_name: display_name || null });
      else await login({ email, password });
      form.reset();
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "No se pudo conectar. Puedes volver a intentarlo.");
    }
  }

  function changeOpen(next: boolean) {
    if (!next) {
      setError("");
      setNotice("");
      setMode("login");
    }
    onOpenChange(next);
  }

  return (
    <Dialog.Root open={open} onOpenChange={changeOpen}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/40" />
        <Dialog.Popup className="fixed inset-y-0 right-0 z-50 flex w-full max-w-md flex-col border-l border-[var(--hairline)] bg-[var(--canvas)] text-[var(--ink)]">
          <header className="flex min-h-16 items-center justify-between gap-3 border-b border-[var(--hairline)] px-5">
            <Dialog.Title className="text-xl font-bold">Mi cuenta</Dialog.Title>
            <Dialog.Close aria-label="Cerrar cuenta" className="inline-flex min-h-11 min-w-11 cursor-pointer items-center justify-center text-[var(--ink-muted)] hover:text-[var(--ink)]">
              <X className="h-5 w-5" aria-hidden="true" />
            </Dialog.Close>
          </header>

          <div className="flex-1 space-y-5 overflow-y-auto px-5 py-4 text-sm">
            {user ? (
              <div className="space-y-1">
                {user.display_name && <p className="text-lg font-bold">{user.display_name}</p>}
                <p className="break-all text-[var(--ink-muted)]">{user.email}</p>
                {status === "authenticated" && <p>Cuenta sincronizada</p>}
              </div>
            ) : (
              <Dialog.Description className="text-[var(--ink-muted)]">
                Inicia sesión para sincronizar tu lista, favoritos, despensa, tarjetas y alertas.
              </Dialog.Description>
            )}

            {syncing && !syncError && <p role="status">Sincronizando…</p>}
            {syncError && <p role="alert">{syncError}</p>}
            {syncing && syncError && (
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => void syncFromServer()}>Reintentar sincronización</Button>
                <Button variant="secondary" onClick={() => void logout()}>Cerrar sesión</Button>
              </div>
            )}

            {!user && (!syncing || !syncError) && (
              <section className="space-y-4 border-b border-[var(--hairline)] pb-5">
                <div className="grid grid-cols-2 gap-2">
                  <Button variant={registering ? "secondary" : "primary"} aria-pressed={!registering} disabled={syncing} onClick={() => { setMode("login"); setError(""); }}>
                    Iniciar sesión
                  </Button>
                  <Button variant={registering ? "primary" : "secondary"} aria-pressed={registering} disabled={syncing} onClick={() => { setMode("register"); setError(""); }}>
                    Crear cuenta
                  </Button>
                </div>

                <form className="space-y-3" onSubmit={signIn}>
                  {registering && <label className="block space-y-1"><span>Nombre (opcional)</span><input className={inputClass} name="display_name" autoComplete="name" maxLength={120} disabled={syncing} /></label>}
                  <label className="block space-y-1"><span>Correo electrónico</span><input className={inputClass} name="email" type="email" autoComplete="email" required disabled={syncing} /></label>
                  <label className="block space-y-1">
                    <span>Contraseña</span>
                    <input className={inputClass} name="password" type="password" autoComplete={registering ? "new-password" : "current-password"} minLength={registering ? 12 : 1} maxLength={256} required disabled={syncing} aria-describedby={registering ? "account-password-help" : undefined} />
                    {registering && <span id="account-password-help" className="block text-xs text-[var(--ink-muted)]">Usa al menos 12 caracteres.</span>}
                  </label>
                  {error && <p role="alert">{error}</p>}
                  <Button type="submit" className="w-full" disabled={syncing}>{registering ? "Crear cuenta y sincronizar" : "Ingresar y sincronizar"}</Button>
                </form>
              </section>
            )}

            <Button variant="secondary" disabled={syncing} onClick={() => { changeOpen(false); onOpenLists(); }}>
              Listas guardadas
            </Button>

            <section className="space-y-3 border-t border-[var(--hairline)] pt-4" aria-label="Tarjetas para comparar precios">
              <h3 className="font-semibold">Mis tarjetas</h3>
              <div className="divide-y divide-[var(--hairline)]">
                {cardPrograms.map((program) => (
                  <label key={program} className="flex min-h-11 cursor-pointer items-center justify-between gap-3">
                    {program}
                    <input type="checkbox" checked={cardsHeld.includes(program)} disabled={syncing} onChange={(event) => {
                      const next = event.currentTarget.checked ? [...cardsHeld, program] : cardsHeld.filter((card) => card !== program);
                      void setCardsHeld(next);
                    }} />
                  </label>
                ))}
              </div>
              {walletError && <><p role="alert">{walletError}</p><Button size="sm" variant="secondary" onClick={() => void setCardsHeld(cardsHeld)}>Reintentar tarjetas</Button></>}
            </section>

            {Object.keys(pantry).length > 0 && (
              <section className="space-y-3 border-t border-[var(--hairline)] pt-4">
                <h3 className="font-semibold">Mi despensa</h3>
                <ul className="divide-y divide-[var(--hairline)]">
                  {Object.values(pantry).map((item) => (
                    <li key={item.tradeItemId} className="flex items-center justify-between gap-3 py-1">
                      <span>{item.name} <span className="text-[var(--ink-muted)]">×{item.defaultQty}</span></span>
                      <Button size="sm" variant="ghost" disabled={syncing} onClick={() => { restock(item.tradeItemId); setNotice(`${item.name} se agregó a Mi lista.`); }}>Reponer</Button>
                    </li>
                  ))}
                </ul>
                <p role="status" className="text-[var(--ink-muted)]">{notice}</p>
              </section>
            )}

            {user && !syncing && <Button variant="secondary" onClick={() => void logout()}>Cerrar sesión</Button>}
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
