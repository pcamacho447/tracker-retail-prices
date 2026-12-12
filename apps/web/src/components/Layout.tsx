import { useQuery } from "@tanstack/react-query";
import { Link, useRouterState } from "@tanstack/react-router";
import { Bell, Heart, Palette, Search, ShoppingBasket, UserRound } from "lucide-react";
import { useEffect, useState } from "react";

import { fetchMeta } from "@/api/client";
import { AccountModal } from "@/components/AccountModal";
import { AlertsDrawer } from "@/components/AlertsDrawer";
import { BasketDrawer } from "@/components/BasketDrawer";
import { CommandSearchModal } from "@/components/CommandSearchModal";
import { FavoritesDrawer } from "@/components/FavoritesDrawer";
import { Footer } from "@/components/Footer";
import { getActiveHub, MobileBottomNav } from "@/components/MobileBottomNav";
import { SavedListsDrawer } from "@/components/SavedListsDrawer";
import { formatDateShort } from "@/lib/format";
import { cn } from "@/lib/utils";
import { DEFAULT_HOME_SEARCH } from "@/router";
import { useAlertsStore } from "@/store/alertsStore";
import { useAuthStore } from "@/store/authStore";
import { useBasketStore } from "@/store/basketStore";
import { useFavoritesStore } from "@/store/favoritesStore";
import { useThemeStore } from "@/store/themeStore";

type Panel = "alerts" | "basket" | "favorites" | "account" | "lists" | "command";

const TAB = "inline-flex min-h-10 items-center whitespace-nowrap border-b text-sm font-medium";
const UTILITY = "inline-flex min-h-10 min-w-8 cursor-pointer items-center justify-center gap-1.5 px-1 text-[var(--ink-muted)] hover:text-[var(--ink)] sm:min-w-9 sm:px-2";

export function Layout({ children }: { children: React.ReactNode }) {
  const [panel, setPanel] = useState<Panel | null>(null);
  const currentHub = useRouterState({ select: (s) => getActiveHub(s.location.pathname) });
  const items = useBasketStore((s) => s.items);
  const totalQty = Object.values(items).reduce((acc, item) => acc + item.qty, 0);
  const favCount = useFavoritesStore((s) => Object.keys(s.items).length);
  const alertsCount = useAlertsStore((s) => s.alerts.filter((alert) => alert.status === "triggered").length);
  const signedIn = useAuthStore((s) => s.status === "authenticated");
  const restoring = useAuthStore((s) => s.status === "syncing");
  const syncError = useAuthStore((s) => s.syncError);
  const initialize = useAuthStore((s) => s.initialize);
  const { accent, setAccent, toggleAccent } = useThemeStore();

  useEffect(() => { void initialize(); }, [initialize]);

  const metaQuery = useQuery({ queryKey: ["meta"], queryFn: fetchMeta, staleTime: 5 * 60_000 });

  function onPanelChange(target: Panel, open: boolean) {
    if (open && restoring && target !== "account") return;
    setPanel((current) => open ? target : current === target ? null : current);
  }

  function tabClass(active: boolean) {
    return cn(TAB, active
      ? "border-[var(--ink)] text-[var(--ink)]"
      : "border-transparent text-[var(--ink-muted)] hover:text-[var(--ink)]");
  }

  return (
    <div className="flex min-h-screen flex-col overflow-x-clip bg-[var(--canvas)] pb-20 text-[var(--ink)] md:pb-12">
      <a href="#contenido" className="sr-only z-[60] focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:bg-[var(--canvas)] focus:px-4 focus:py-2">
        Ir al contenido
      </a>
      <div className="bg-[var(--ink)] text-[var(--canvas)]">
        <div className="font-mono-num mx-auto flex h-9 max-w-[1240px] items-center justify-between gap-3 px-4 text-[10px] sm:px-6 sm:text-xs">
          <span className="flex min-w-0 items-center gap-2">
            <span aria-hidden="true" className="size-2 shrink-0 rounded-full bg-[var(--accent)]" />
            <span className="truncate uppercase">Auditoría diaria {metaQuery.data ? `· Corte ${formatDateShort(metaQuery.data.data_dt)}` : "de precios"}</span>
          </span>
          <span className="hidden uppercase md:inline">PlazaVea · Metro · Wong · Tottus</span>
          <button type="button" onClick={toggleAccent} className="inline-flex h-8 shrink-0 cursor-pointer items-center gap-1.5 px-1 focus-visible:outline-canvas xl:hidden"
            aria-label={accent === "pop" ? "Pop, cambiar a Coral" : "Coral, cambiar a Pop"}>
            <Palette className="size-3.5" aria-hidden="true" />
            {accent === "pop" ? "Pop" : "Coral"}
          </button>
        </div>
      </div>
      <header className="hairline-b sticky top-0 z-30 bg-[var(--canvas)]/95 backdrop-blur-md">
        <nav aria-label="Navegación principal" className="mx-auto flex h-16 w-full max-w-[1240px] items-center justify-between gap-2 px-4 sm:gap-3 sm:px-6">
          <div className="flex min-w-0 items-center gap-4 lg:gap-7">
            <Link to="/" search={DEFAULT_HOME_SEARCH} className="font-display flex shrink-0 items-center gap-1.5 text-base font-extrabold sm:gap-2 sm:text-lg">
              <span className="size-3 rounded-full bg-[var(--ink)]" aria-hidden="true" />
              CanastaPE
            </Link>
            <div className="hidden items-center gap-4 md:flex lg:gap-6">
              <Link to="/" search={DEFAULT_HOME_SEARCH} activeOptions={{ exact: true, includeSearch: false }}
                aria-current={currentHub === "explore" ? "page" : undefined} className={tabClass(currentHub === "explore")}>
                Explorar
              </Link>
              <Link to="/ofertas" activeOptions={{ exact: true, includeSearch: false }}
                aria-current={currentHub === "offers" ? "page" : undefined} className={tabClass(currentHub === "offers")}>
                Ofertas y Ranking
              </Link>
              <Link to="/lista" activeOptions={{ exact: true, includeSearch: false }}
                aria-current={currentHub === "optimizer" ? "page" : undefined} className={tabClass(currentHub === "optimizer")}>
                Optimizador y Duelo
              </Link>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-0.5 sm:gap-1.5">
            <div role="group" aria-label="Modo de acento visual" className="font-mono-num mr-1 hidden rounded-sm border border-[var(--hairline-strong)] p-0.5 text-[11px] xl:flex">
              {(["pop", "coral"] as const).map((mode) => (
                <button key={mode} type="button" aria-pressed={accent === mode} onClick={() => setAccent(mode)}
                  className={cn("min-h-7 cursor-pointer rounded-[2px] px-2", accent === mode && "bg-[var(--accent)] font-bold text-[var(--accent-ink)]")}>
                  {mode === "pop" ? "Pop" : "Coral"}
                </button>
              ))}
            </div>
            <button type="button" disabled={restoring} aria-label="Abrir búsqueda rápida" aria-keyshortcuts="Meta+K Control+K" title="Búsqueda rápida (⌘K / Ctrl+K)" className={UTILITY} onClick={() => setPanel("command")}>
              <Search className="size-4" aria-hidden="true" />
              <kbd className="font-mono-num hidden text-[11px] 2xl:inline" aria-hidden="true">⌘K</kbd>
            </button>
            <button type="button" disabled={restoring} aria-label={alertsCount ? `Alertas de precio (${alertsCount} alcanzadas)` : "Alertas de precio"} className={cn(UTILITY, "relative")} onClick={() => setPanel("alerts")}>
              <Bell className="size-4" aria-hidden="true" />
              {alertsCount > 0 && <span className="font-mono-num absolute right-0 top-0.5 rounded-[2px] bg-[var(--accent)] px-1 text-[10px] font-bold text-[var(--accent-ink)]">{alertsCount}</span>}
            </button>
            <button type="button" disabled={restoring} aria-label={favCount ? `Favoritos (${favCount})` : "Favoritos"} className={UTILITY} onClick={() => setPanel("favorites")}>
              <Heart className={cn("size-4", favCount > 0 && "fill-current text-[var(--bad)]")} aria-hidden="true" />
              {favCount > 0 && <span data-testid="nav-favorites-count" className="font-mono-num text-xs font-semibold text-[var(--ink)]">{favCount}</span>}
            </button>
            <button type="button" disabled={restoring} onClick={() => setPanel("basket")}
              className="inline-flex min-h-10 cursor-pointer items-center gap-1.5 rounded-sm bg-[var(--ink)] px-1.5 text-sm font-medium text-[var(--canvas)] hover:opacity-90 sm:px-3">
              <ShoppingBasket className="size-4" aria-hidden="true" />
              <span className="sr-only lg:not-sr-only">Mi Lista</span>
              <span data-testid="nav-basket-count" className="font-mono-num rounded-[2px] bg-[var(--accent)] px-1.5 text-xs font-bold text-[var(--accent-ink)]">{totalQty}</span>
              <span className="sr-only">{totalQty === 1 ? "producto" : "productos"}</span>
            </button>
            <button type="button" aria-label={signedIn ? "Cuenta" : "Ingresar a Cuenta"} onClick={() => setPanel("account")}
              className="inline-flex min-h-10 min-w-8 cursor-pointer items-center justify-center gap-1.5 rounded-sm border border-[var(--hairline-strong)] bg-[var(--surface-elevated)] px-1.5 text-xs font-semibold hover:border-[var(--ink)] sm:px-2.5">
              <UserRound className="size-4" aria-hidden="true" />
              <span className="hidden lg:inline">{signedIn ? "Cuenta" : "Ingresar"}</span>
            </button>
          </div>
        </nav>
      </header>

      {restoring && (
        <p role="status" className="mx-auto w-full max-w-[1240px] px-4 pt-3 text-sm text-muted sm:px-6">
          {syncError ? <>Tu sesión requiere atención. <button type="button" className="cursor-pointer underline" onClick={() => setPanel("account")}>Abrir cuenta</button></> : "Recuperando tu sesión…"}
        </p>
      )}
      <main id="contenido" tabIndex={-1} inert={restoring || undefined} className="mx-auto w-full max-w-[1240px] flex-1 px-4 py-8 sm:px-6 sm:py-10">
        {restoring ? null : children}
      </main>

      <Footer dataDt={metaQuery.data?.data_dt} />
      <MobileBottomNav totalQty={totalQty} />
      <AlertsDrawer open={!restoring && panel === "alerts"} onOpenChange={(open) => onPanelChange("alerts", open)} onRequestAccount={() => setPanel("account")} />
      <FavoritesDrawer open={!restoring && panel === "favorites"} onOpenChange={(open) => onPanelChange("favorites", open)} />
      <BasketDrawer open={!restoring && panel === "basket"} onOpenChange={(open) => onPanelChange("basket", open)} onRequestAccount={() => setPanel(signedIn ? "lists" : "account")} />
      <AccountModal open={panel === "account"} onOpenChange={(open) => onPanelChange("account", open)} onOpenLists={() => setPanel("lists")} />
      <SavedListsDrawer open={!restoring && panel === "lists"} onOpenChange={(open) => onPanelChange("lists", open)} />
      <CommandSearchModal open={!restoring && panel === "command"} onOpenChange={(open) => onPanelChange("command", open)} />
    </div>
  );
}
