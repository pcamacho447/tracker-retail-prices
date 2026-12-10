import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { Heart, ShoppingBasket } from "lucide-react";
import { useState } from "react";

import { fetchMeta } from "@/api/client";
import { FavoritesDrawer } from "@/components/FavoritesDrawer";
import { Footer } from "@/components/Footer";
import { MobileBottomNav } from "@/components/MobileBottomNav";
import { formatDateShort } from "@/lib/format";
import { cn } from "@/lib/utils";
import { DEFAULT_HOME_SEARCH } from "@/router";
import { useBasketStore } from "@/store/basketStore";
import { useFavoritesStore } from "@/store/favoritesStore";

export function Layout({ children }: { children: React.ReactNode }) {
  const [favoritesOpen, setFavoritesOpen] = useState(false);
  const items = useBasketStore((s) => s.items);
  const totalQty = Object.values(items).reduce((acc, it) => acc + it.qty, 0);
  const favCount = useFavoritesStore((s) => Object.keys(s.items).length);

  const metaQuery = useQuery({
    queryKey: ["meta"],
    queryFn: fetchMeta,
    staleTime: 5 * 60_000,
  });

  return (
    <div className="flex min-h-screen flex-col bg-[var(--canvas)] pb-20 text-[var(--ink)] overflow-x-clip md:pb-12">
      <header className="sticky top-0 z-30 border-b border-[var(--hairline)] bg-[var(--canvas)]/85 backdrop-blur-md">
        <div className="mx-auto flex h-14 w-full max-w-[1200px] items-center justify-between gap-4 px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <Link
              to="/"
              search={DEFAULT_HOME_SEARCH}
              className="flex items-center gap-2 text-base font-semibold tracking-tight text-[var(--ink)]"
            >
              <span
                className="inline-block h-2 w-2 rounded-full bg-[var(--ink)]"
                aria-hidden="true"
              />
              <span>CanastaPE</span>
            </Link>
            {metaQuery.data ? (
              <span className="hidden text-xs text-[var(--ink-muted)] tabular-nums sm:inline-block">
                Actualizado {formatDateShort(metaQuery.data.data_dt)}
              </span>
            ) : null}
          </div>

          <nav aria-label="Navegación principal" className="flex items-center gap-4 sm:gap-5">
            <Link
              to="/"
              search={DEFAULT_HOME_SEARCH}
              className="hidden sm:inline-flex min-h-10 items-center text-sm font-medium text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)]"
            >
              Explorar
            </Link>
            <Link
              to="/ofertas"
              className="hidden sm:inline-flex min-h-10 items-center text-sm font-medium text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)]"
            >
              Ofertas
            </Link>
            <Link
              to="/ranking"
              className="hidden sm:inline-flex min-h-10 items-center text-sm font-medium text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)]"
            >
              Ranking
            </Link>
            <button
              type="button"
              onClick={() => setFavoritesOpen(true)}
              className="inline-flex min-h-10 items-center gap-1.5 text-sm font-medium text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)] cursor-pointer"
            >
              <Heart
                className={cn(
                  "h-4 w-4",
                  favCount > 0 ? "fill-current text-[var(--bad)]" : "text-[var(--ink-muted)]",
                )}
                strokeWidth={1.75}
                aria-hidden="true"
              />
              <span className="sr-only sm:not-sr-only">Favoritos</span>
              {favCount > 0 ? (
                <span
                  data-testid="nav-favorites-count"
                  className="price-num text-xs font-semibold tabular-nums text-[var(--ink)]"
                >
                  {favCount}
                </span>
              ) : null}
            </button>
            <Link
              to="/lista"
              className="inline-flex min-h-9 items-center gap-2 rounded-md bg-[var(--ink)] px-3 text-sm font-medium text-[var(--canvas)] transition-opacity hover:opacity-90"
            >
              <ShoppingBasket className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
              <span>Mi Lista</span>
              <span
                data-testid="nav-basket-count"
                className="price-num text-xs font-semibold tabular-nums opacity-85"
              >
                {totalQty}
              </span>
            </Link>
          </nav>
        </div>
      </header>

      <main className="mx-auto w-full max-w-[1200px] flex-1 px-4 py-8 sm:px-6 sm:py-10">
        {children}
      </main>

      <Footer dataDt={metaQuery.data?.data_dt} />
      <MobileBottomNav totalQty={totalQty} />
      <FavoritesDrawer open={favoritesOpen} onOpenChange={setFavoritesOpen} />
    </div>
  );
}
