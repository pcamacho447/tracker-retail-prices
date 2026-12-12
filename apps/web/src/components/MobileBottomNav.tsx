import { Link, useRouterState } from "@tanstack/react-router";
import { Search, ShoppingBasket, TrendingDown } from "lucide-react";

import { cn } from "@/lib/utils";
import { DEFAULT_HOME_SEARCH } from "@/router";

type Hub = "explore" | "offers" | "optimizer";

export function getActiveHub(pathname: string): Hub | null {
  if (pathname === "/" || pathname.startsWith("/producto/") || pathname.startsWith("/categoria/")) return "explore";
  if (pathname === "/ofertas" || pathname === "/ranking") return "offers";
  if (pathname === "/lista" || pathname.startsWith("/comparar/")) return "optimizer";
  return null;
}

const tabs = [
  { hub: "explore", to: "/", text: "Explorar", Icon: Search },
  { hub: "offers", to: "/ofertas", text: "Ofertas y Ranking", Icon: TrendingDown },
  { hub: "optimizer", to: "/lista", text: "Optimizador y Duelo", Icon: ShoppingBasket },
] as const;

export function MobileBottomNav({ totalQty }: { totalQty: number }) {
  const currentHub = useRouterState({ select: (s) => getActiveHub(s.location.pathname) });

  return (
    <nav aria-label="Navegación móvil inferior" className="hairline-t fixed inset-x-0 bottom-0 z-30 bg-[var(--canvas)]/95 backdrop-blur-md md:hidden">
      <div className="grid grid-cols-3">
        {tabs.map(({ hub, to, text, Icon }) => (
          <Link key={hub} to={to} search={hub === "explore" ? DEFAULT_HOME_SEARCH : undefined}
            activeOptions={{ exact: true, includeSearch: false }} aria-current={currentHub === hub ? "page" : undefined}
            className={cn("flex min-h-14 flex-col items-center justify-center gap-1 px-1 text-center text-[11px] leading-tight",
              currentHub === hub ? "font-semibold text-[var(--ink)]" : "text-[var(--ink-muted)] hover:text-[var(--ink)]")}>
            <span className="relative inline-flex">
              <Icon className="size-5" strokeWidth={1.75} aria-hidden="true" />
              {hub === "optimizer" && totalQty > 0 && (
                <span className="font-mono-num absolute -right-2.5 -top-1.5 rounded-[2px] bg-[var(--accent)] px-1 text-[10px] font-bold text-[var(--accent-ink)]" aria-hidden="true">
                  {totalQty}
                </span>
              )}
            </span>
            {text}
          </Link>
        ))}
      </div>
    </nav>
  );
}
