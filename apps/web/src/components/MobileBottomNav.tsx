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
      className="fixed inset-x-0 bottom-0 z-30 border-t border-[var(--hairline)] bg-[var(--canvas)]/95 backdrop-blur-md md:hidden"
    >
      <div className="grid grid-cols-4">
        <Link
          to="/"
          search={DEFAULT_HOME_SEARCH}
          aria-current={isExplorar ? "page" : undefined}
          className={`flex min-h-14 flex-col items-center justify-center gap-1 text-[11px] transition-colors ${
            isExplorar
              ? "font-semibold text-[var(--ink)]"
              : "font-medium text-[var(--ink-muted)] hover:text-[var(--ink)]"
          }`}
        >
          <Search className="h-5 w-5" strokeWidth={1.75} aria-hidden="true" />
          <span>Explorar</span>
        </Link>

        <Link
          to="/ofertas"
          aria-current={isOfertas ? "page" : undefined}
          className={`flex min-h-14 flex-col items-center justify-center gap-1 text-[11px] transition-colors ${
            isOfertas
              ? "font-semibold text-[var(--ink)]"
              : "font-medium text-[var(--ink-muted)] hover:text-[var(--ink)]"
          }`}
        >
          <TrendingDown className="h-5 w-5" strokeWidth={1.75} aria-hidden="true" />
          <span>Ofertas</span>
        </Link>

        <Link
          to="/ranking"
          aria-current={isRanking ? "page" : undefined}
          className={`flex min-h-14 flex-col items-center justify-center gap-1 text-[11px] transition-colors ${
            isRanking
              ? "font-semibold text-[var(--ink)]"
              : "font-medium text-[var(--ink-muted)] hover:text-[var(--ink)]"
          }`}
        >
          <Trophy className="h-5 w-5" strokeWidth={1.75} aria-hidden="true" />
          <span>Ranking</span>
        </Link>

        <Link
          to="/lista"
          aria-label={totalQty > 0 ? `Abrir canasta (${totalQty})` : "Abrir canasta"}
          aria-current={isLista ? "page" : undefined}
          className={`relative flex min-h-14 flex-col items-center justify-center gap-1 text-[11px] transition-colors ${
            isLista
              ? "font-semibold text-[var(--ink)]"
              : "font-medium text-[var(--ink-muted)] hover:text-[var(--ink)]"
          }`}
        >
          <span className="relative inline-flex">
            <ShoppingBasket className="h-5 w-5" strokeWidth={1.75} aria-hidden="true" />
            {totalQty > 0 ? (
              <span className="price-num absolute -right-2.5 -top-1.5 inline-flex min-w-4 items-center justify-center rounded-full bg-[var(--ink)] px-1 text-[10px] font-semibold leading-4 text-[var(--canvas)] tabular-nums">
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
