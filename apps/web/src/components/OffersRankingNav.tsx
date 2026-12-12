import { Link } from "@tanstack/react-router";

import type { DealsSearchParams } from "@/router";

const linkClass = "inline-flex min-h-10 items-center border-b-2 border-transparent px-1 text-sm font-medium text-muted hover:text-ink aria-[current=page]:border-ink aria-[current=page]:font-semibold aria-[current=page]:text-ink";

export function OffersRankingNav({
  department,
  regular,
  retailer,
  tab,
  page,
}: DealsSearchParams) {
  return (
    <nav aria-label="Ofertas y ranking" className="flex items-center gap-6 border-b border-hairline">
      <Link
        to="/ofertas"
        search={{ department, regular, retailer, tab, page }}
        activeOptions={{ exact: true, includeSearch: false }}
        className={linkClass}
      >
        Ofertas
      </Link>
      <Link
        to="/ranking"
        search={{ department, regular }}
        activeOptions={{ exact: true, includeSearch: false }}
        className={linkClass}
      >
        Ranking
      </Link>
    </nav>
  );
}
