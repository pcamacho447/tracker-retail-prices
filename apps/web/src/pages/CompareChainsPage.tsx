import { Link, useNavigate, useParams, useSearch } from "@tanstack/react-router";
import { ArrowRight } from "lucide-react";

import type { Retailer } from "@/api/client";
import { AdSlot } from "@/components/AdSlot";
import { HeadToHeadDuel } from "@/components/HeadToHeadDuel";
import { OptimizerCardWallet, OptimizerDuelNav } from "@/components/OptimizerDuelNav";
import { RETAILER_META } from "@/lib/format";
import { buildBreadcrumbJsonLd, getSiteOrigin, useDocumentMeta } from "@/lib/seo";

export type ComparePairDef = {
  slug: string;
  left: Retailer;
  right: Retailer;
  label: string;
};

export const COMPARE_PAIRS: ComparePairDef[] = [
  {
    slug: "plaza-vea-vs-tottus",
    left: "plazavea",
    right: "tottus",
    label: "PlazaVea vs Tottus",
  },
  {
    slug: "plaza-vea-vs-metro",
    left: "plazavea",
    right: "metro",
    label: "PlazaVea vs Metro",
  },
  {
    slug: "metro-vs-tottus",
    left: "metro",
    right: "tottus",
    label: "Metro vs Tottus",
  },
  {
    slug: "wong-vs-tottus",
    left: "wong",
    right: "tottus",
    label: "Wong vs Tottus",
  },
  {
    slug: "wong-vs-plaza-vea",
    left: "wong",
    right: "plazavea",
    label: "Wong vs PlazaVea",
  },
  {
    slug: "wong-vs-metro",
    left: "wong",
    right: "metro",
    label: "Wong vs Metro",
  },
];

const SLUG_TO_RETAILER: Record<string, Retailer> = {
  "plaza-vea": "plazavea",
  plazavea: "plazavea",
  metro: "metro",
  wong: "wong",
  tottus: "tottus",
};

function retailerToSlug(retailer: Retailer): string {
  return retailer === "plazavea" ? "plaza-vea" : retailer;
}

function comparePairSlug(left: Retailer, right: Retailer): string {
  return `${retailerToSlug(left)}-vs-${retailerToSlug(right)}`;
}

export function parseComparePair(rawPair: string): ComparePairDef | null {
  const normalized = rawPair.trim().toLowerCase();
  const parts = normalized.split("-vs-");
  if (parts.length !== 2 || parts.some((part) => !Object.hasOwn(SLUG_TO_RETAILER, part))) return null;
  const left = SLUG_TO_RETAILER[parts[0]];
  const right = SLUG_TO_RETAILER[parts[1]];
  if (!left || !right || left === right) return null;

  const canonicalSlug = comparePairSlug(left, right);
  const matched = COMPARE_PAIRS.find((p) => p.slug === canonicalSlug);
  if (matched) return matched;

  return {
    slug: canonicalSlug,
    left,
    right,
    label: `${RETAILER_META[left].label} vs ${RETAILER_META[right].label}`,
  };
}

export function CompareChainsPage() {
  const route = "/comparar/$pair";
  const { pair } = useParams({ from: route });
  const search = useSearch({ from: route });
  const navigate = useNavigate({ from: route });
  const pairConfig = parseComparePair(pair);

  useDocumentMeta({
    title: pairConfig
      ? `${pairConfig.label}: ¿Cuál es más barato hoy en Perú?`
      : "Comparativa no encontrada",
    description: pairConfig
      ? `Compara los precios de ${RETAILER_META[pairConfig.left].label} y ${RETAILER_META[pairConfig.right].label} en tu lista de compras o en el catálogo.`
      : "Comparativa de supermercados no disponible.",
    canonicalPath: `/comparar/${encodeURIComponent(pairConfig?.slug ?? pair)}`,
    jsonLd: pairConfig
      ? buildBreadcrumbJsonLd(
          [
            { name: "Inicio", path: "/" },
            { name: "Ranking", path: "/ranking" },
            { name: pairConfig.label, path: `/comparar/${pairConfig.slug}` },
          ],
          getSiteOrigin(),
        )
      : null,
  });

  if (!pairConfig) {
    return (
      <div className="space-y-6 py-12 text-center">
        <div className="space-y-2">
          <h1 className="text-xl font-semibold text-[var(--ink)]">Comparativa no encontrada</h1>
          <p className="text-sm text-[var(--ink-muted)]">Elige un par de supermercados para comparar.</p>
        </div>
        <div className="flex flex-wrap justify-center gap-2">
          {COMPARE_PAIRS.map((candidate) => (
            <Link
              key={candidate.slug}
              to={route}
              params={{ pair: candidate.slug }}
              className="inline-flex min-h-10 items-center rounded-md border border-[var(--hairline-strong)] px-3 text-sm font-medium text-[var(--ink)] transition-colors hover:bg-[var(--surface-subtle)]"
            >
              {candidate.label}
            </Link>
          ))}
        </div>
        <Link
          to="/ranking"
          className="inline-flex min-h-11 items-center rounded-md bg-[var(--ink)] px-4 text-sm font-semibold text-[var(--canvas)] transition-opacity hover:opacity-90"
        >
          Ver ranking diario
        </Link>
      </div>
    );
  }

  const otherPairs = COMPARE_PAIRS.filter((candidate) =>
    ![pairConfig.left, pairConfig.right].includes(candidate.left) ||
    ![pairConfig.left, pairConfig.right].includes(candidate.right),
  );

  return (
    <div className="space-y-8">
      <OptimizerDuelNav active="duel" pair={pairConfig.slug} search={search} />
      <header className="space-y-2">
        <h1 className="text-2xl font-semibold tracking-tight text-[var(--ink)] sm:text-3xl">
          {pairConfig.label}: comparativa de precios hoy
        </h1>
      </header>
      <OptimizerCardWallet />
      <HeadToHeadDuel
        key={pairConfig.slug}
        left={pairConfig.left}
        right={pairConfig.right}
        search={search}
        pair={pairConfig.slug}
        onPairChange={(left, right) => {
          void navigate({ params: { pair: comparePairSlug(left, right) }, search, resetScroll: false });
        }}
        onDepartmentChange={(department) => {
          void navigate({ search: { ...search, department }, resetScroll: false });
        }}
      />
      <section aria-label="Otras comparativas" className="border-t border-[var(--hairline)] pt-8">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-[var(--ink)]">Otras comparativas 1 vs 1</h2>
          <Link
            to="/ranking"
            className="inline-flex items-center gap-1 text-xs font-medium text-[var(--ink)] underline-offset-4 hover:underline"
          >
            Ver ranking completo
            <ArrowRight className="size-3.5" aria-hidden="true" />
          </Link>
        </div>
        <div className="mt-4 divide-y divide-[var(--hairline)] border-y border-[var(--hairline)]">
          {otherPairs.map((candidate) => (
            <Link
              key={candidate.slug}
              to={route}
              params={{ pair: candidate.slug }}
              search={search}
              className="flex items-center justify-between py-3.5 text-sm font-medium text-[var(--ink)] transition-colors hover:bg-[var(--surface-subtle)]"
            >
              {candidate.label}
              <ArrowRight className="size-4 text-[var(--ink-faint)]" aria-hidden="true" />
            </Link>
          ))}
        </div>
      </section>
      <AdSlot slotId="compare-post-list" variant="post-list" />
    </div>
  );
}
