import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { Heart, ShoppingBasket, Tag } from "lucide-react";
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
    <div className="flex min-h-screen flex-col bg-white pb-24 text-[#111827] overflow-x-clip md:pb-12">
      <header className="sticky top-0 z-30 border-b border-neutral-200/70 bg-white/90 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-7xl items-center justify-between gap-3 px-4 sm:px-6">
          <div className="flex items-center gap-2.5">
            <Link
              to="/"
              search={DEFAULT_HOME_SEARCH}
              className="flex items-center gap-2 text-base font-semibold tracking-tight text-[#111827]"
            >
              <span className="inline-flex h-7 w-7 items-center justify-center rounded-lg bg-[#111111] text-white">
                <Tag className="h-3.5 w-3.5" aria-hidden="true" />
              </span>
              <span>CanastaPE</span>
            </Link>
            {metaQuery.data ? (
              <>
                <span aria-hidden="true" className="hidden text-[#6B7280] sm:inline">
                  ·
                </span>
                <span className="hidden text-xs text-[#6B7280] sm:inline-block">
                  Actualizado {formatDateShort(metaQuery.data.data_dt)}
                </span>
              </>
            ) : null}
          </div>

          <nav aria-label="Navegación principal" className="flex items-center gap-1.5 sm:gap-2">
            <Link
              to="/"
              search={DEFAULT_HOME_SEARCH}
              className="hidden sm:inline-flex min-h-11 items-center rounded-lg px-3 text-sm font-medium text-[#4B5563] transition-colors hover:bg-neutral-100 hover:text-[#111827]"
            >
              Explorar
            </Link>
            <Link
              to="/ofertas"
              className="hidden sm:inline-flex min-h-11 items-center rounded-lg px-3 text-sm font-medium text-[#4B5563] transition-colors hover:bg-neutral-100 hover:text-[#111827]"
            >
              Ofertas
            </Link>
            <Link
              to="/ranking"
              className="hidden sm:inline-flex min-h-11 items-center rounded-lg px-3 text-sm font-medium text-[#4B5563] transition-colors hover:bg-neutral-100 hover:text-[#111827]"
            >
              Ranking
            </Link>
            <button
              type="button"
              onClick={() => setFavoritesOpen(true)}
              className="inline-flex min-h-11 items-center gap-1.5 rounded-lg px-2.5 text-sm font-medium text-[#4B5563] transition-colors hover:bg-neutral-100 hover:text-[#111827] cursor-pointer sm:px-3"
            >
              <Heart
                className={cn(
                  "h-4 w-4",
                  favCount > 0 ? "fill-current text-rose-600" : "text-[#4B5563]",
                )}
                aria-hidden="true"
              />
              <span className="sr-only sm:not-sr-only">Favoritos</span>
              {favCount > 0 ? (
                <span
                  data-testid="nav-favorites-count"
                  className="inline-flex min-w-5 items-center justify-center rounded-full bg-neutral-100 px-1.5 py-0.5 text-xs font-semibold tabular-nums text-[#111827]"
                >
                  {favCount}
                </span>
              ) : null}
            </button>
            <Link
              to="/lista"
              className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-[#111111] px-3.5 text-sm font-medium text-white transition-colors hover:bg-[#262626]"
            >
              <ShoppingBasket className="h-4 w-4" aria-hidden="true" />
              <span>Mi Lista</span>
              <span
                data-testid="nav-basket-count"
                className="inline-flex min-w-5 items-center justify-center rounded-full bg-white/15 px-1.5 py-0.5 text-xs font-semibold tabular-nums"
              >
                {totalQty}
              </span>
            </Link>
          </nav>
        </div>
      </header>

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-8 sm:px-6 sm:py-10">{children}</main>

      <Footer dataDt={metaQuery.data?.data_dt} />
      <MobileBottomNav totalQty={totalQty} />
      <FavoritesDrawer open={favoritesOpen} onOpenChange={setFavoritesOpen} />
    </div>
  );
}
