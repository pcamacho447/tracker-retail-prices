import { Link, useRouterState } from "@tanstack/react-router";
import { Search, ShoppingBasket, TrendingDown, Trophy } from "lucide-react";

import { DEFAULT_HOME_SEARCH } from "@/router";

export function MobileBottomNav({ totalQty }: { totalQty: number }) {
  const location = useRouterState({ select: (s) => s.location });

  const isLista = location.pathname === "/lista";
  const isOfertas = location.pathname === "/ofertas";
  const isRanking = location.pathname === "/ranking";
  const isExplorar = location.pathname === "/";

  return (
    <nav
      aria-label="Navegación móvil inferior"
      className="fixed inset-x-0 bottom-0 z-30 border-t border-neutral-200/80 bg-white/95 backdrop-blur-md md:hidden"
    >
      <div className="grid grid-cols-4">
        <Link
          to="/"
          search={DEFAULT_HOME_SEARCH}
          aria-current={isExplorar ? "page" : undefined}
          className={`flex min-h-14 flex-col items-center justify-center gap-1 text-xs ${
            isExplorar
              ? "font-semibold text-[#111827]"
              : "font-medium text-[#6B7280] hover:text-[#111827]"
          }`}
        >
          <Search className="h-5 w-5" aria-hidden="true" />
          <span>Explorar</span>
        </Link>

        <Link
          to="/ofertas"
          aria-current={isOfertas ? "page" : undefined}
          className={`flex min-h-14 flex-col items-center justify-center gap-1 text-xs ${
            isOfertas
              ? "font-semibold text-[#111827]"
              : "font-medium text-[#6B7280] hover:text-[#111827]"
          }`}
        >
          <TrendingDown className="h-5 w-5" aria-hidden="true" />
          <span>Ofertas</span>
        </Link>

        <Link
          to="/ranking"
          aria-current={isRanking ? "page" : undefined}
          className={`flex min-h-14 flex-col items-center justify-center gap-1 text-xs ${
            isRanking
              ? "font-semibold text-[#111827]"
              : "font-medium text-[#6B7280] hover:text-[#111827]"
          }`}
        >
          <Trophy className="h-5 w-5" aria-hidden="true" />
          <span>Ranking</span>
        </Link>

        <Link
          to="/lista"
          aria-label={totalQty > 0 ? `Abrir canasta (${totalQty})` : "Abrir canasta"}
          aria-current={isLista ? "page" : undefined}
          className={`relative flex min-h-14 flex-col items-center justify-center gap-1 text-xs ${
            isLista
              ? "font-semibold text-[#111827]"
              : "font-medium text-[#6B7280] hover:text-[#111827]"
          }`}
        >
          <span className="relative inline-flex">
            <ShoppingBasket className="h-5 w-5" aria-hidden="true" />
            {totalQty > 0 ? (
              <span className="absolute -right-2.5 -top-1.5 inline-flex min-w-4 items-center justify-center rounded-full bg-[#111111] px-1 text-[10px] font-semibold leading-4 text-white tabular-nums">
                {totalQty}
              </span>
            ) : null}
          </span>
          <span>Mi Lista</span>
        </Link>
      </div>
    </nav>
  );
}
