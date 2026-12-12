import { Link, useNavigate, useSearch } from "@tanstack/react-router";
import { ArrowRight, ShoppingBasket } from "lucide-react";

import { buildBreadcrumbJsonLd, getSiteOrigin, useDocumentMeta } from "@/lib/seo";
import { COMPARE_PAIRS } from "@/pages/CompareChainsPage";
import { OffersRankingWorkspace } from "@/pages/DealsPage";
import type { DealsSearchParams } from "@/router";

export function RankingPage() {
  const search = useSearch({ from: "/ranking" });
  const navigate = useNavigate({ from: "/ranking" });

  useDocumentMeta({
    title: "¿Qué supermercado está más barato hoy en Perú? Ranking diario",
    description:
      "Índice Base 100 de los precios de PlazaVea, Metro, Wong y Tottus en Perú, calculado con productos disponibles en común.",
    canonicalPath: "/ranking",
    jsonLd: buildBreadcrumbJsonLd(
      [
        { name: "Inicio", path: "/" },
        { name: "Ranking", path: "/ranking" },
      ],
      getSiteOrigin(),
    ),
  });

  function openDeals(patch: Partial<DealsSearchParams>) {
    void navigate({
      to: "/ofertas",
      search: { ...search, ...patch },
      resetScroll: false,
    });
  }

  function updateRanking(patch: Pick<DealsSearchParams, "department" | "regular">) {
    void navigate({
      search: (previous) => ({ ...previous, ...patch }),
      resetScroll: false,
    });
  }

  return (
    <OffersRankingWorkspace
      heading="¿Qué supermercado está más barato hoy en Perú?"
      description="Compara cuánto cuesta la misma canasta en las cadenas y explora las ofertas auditadas por departamento."
      search={search}
      onDealsChange={openDeals}
      onDepartmentChange={(department) => updateRanking({ department })}
      onRegularChange={(regular) => updateRanking({ regular })}
      adSlotId="ranking-post-list"
    >
      <section aria-label="Comparativas cara a cara" className="space-y-4 border-t border-hairline pt-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-extrabold text-ink">Comparativas directas 1 vs 1</h2>
          <Link
            to="/lista"
            search={{ preset: "canasta-basica" }}
            className="inline-flex min-h-10 items-center gap-2 rounded-sm bg-ink px-3 text-xs font-semibold text-canvas hover:opacity-90"
          >
            <ShoppingBasket className="size-4" aria-hidden="true" />
            Cargar la Canasta Básica en Mi Lista
          </Link>
        </div>
        <div className="grid gap-x-6 sm:grid-cols-2 lg:grid-cols-3">
          {COMPARE_PAIRS.map((pair) => (
            <Link
              key={pair.slug}
              to="/comparar/$pair"
              params={{ pair: pair.slug }}
              className="flex min-h-10 items-center justify-between gap-2 border-b border-hairline py-2 text-sm font-medium text-ink hover:bg-surface-subtle"
            >
              <span>{pair.label}</span>
              <ArrowRight className="size-4 shrink-0" aria-hidden="true" />
            </Link>
          ))}
        </div>
      </section>
    </OffersRankingWorkspace>
  );
}
