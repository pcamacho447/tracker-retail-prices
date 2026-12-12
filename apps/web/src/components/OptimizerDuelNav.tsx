import { Link } from "@tanstack/react-router";

import { useBasketStore } from "@/store/basketStore";

const DEFAULT_DUEL_PAIR = "plaza-vea-vs-tottus";

type DuelSearch = { scope?: "list" | "catalog"; department?: string };

const tabClass = "inline-flex min-h-11 items-center border-b-2 px-1 text-sm font-semibold";
const activeTabClass = "border-[var(--ink)] text-[var(--ink)]";
const inactiveTabClass = "border-transparent text-[var(--ink-muted)] hover:border-[var(--hairline-strong)] hover:text-[var(--ink)]";

export function OptimizerDuelNav({ active, pair = DEFAULT_DUEL_PAIR, search }: {
  active: "optimizer" | "duel";
  pair?: string;
  search?: DuelSearch;
}) {
  const hasItems = useBasketStore((state) => Object.keys(state.items).length > 0);
  const duelSearch = search ?? (hasItems ? { scope: "list" as const } : {});

  return (
    <nav aria-label="Optimizador y duelo" className="flex gap-6 border-b border-[var(--hairline)]">
      <Link
        to="/lista"
        aria-current={active === "optimizer" ? "page" : undefined}
        className={`${tabClass} ${active === "optimizer" ? activeTabClass : inactiveTabClass}`}
      >
        Optimizador
      </Link>
      <Link
        to="/comparar/$pair"
        params={{ pair }}
        search={duelSearch}
        aria-current={active === "duel" ? "page" : undefined}
        className={`${tabClass} ${active === "duel" ? activeTabClass : inactiveTabClass}`}
      >
        Duelo de cadenas
      </Link>
    </nav>
  );
}

const CARD_LABELS = [
  ["oh", "Tarjeta Oh!"],
  ["cmr", "CMR Falabella"],
  ["cencosud", "Tarjeta Cencosud"],
] as const;

export function OptimizerCardWallet() {
  const cards = useBasketStore((state) => state.cards);
  const toggleCard = useBasketStore((state) => state.toggleCard);

  return (
    <section aria-label="Billetera de tarjetas" className="flex flex-wrap items-center gap-x-5 gap-y-3 border-b border-[var(--hairline)] pb-5">
      <h2 className="text-sm font-semibold text-[var(--ink)]">Billetera de tarjetas</h2>
      <div className="flex flex-wrap gap-2">
        {CARD_LABELS.map(([key, label]) => (
          <button
            key={key}
            type="button"
            aria-pressed={cards[key]}
            onClick={() => toggleCard(key)}
            className={`min-h-10 cursor-pointer rounded-md border px-3 text-xs font-medium transition-colors ${cards[key]
              ? "border-[var(--ink)] bg-[var(--ink)] text-[var(--canvas)]"
              : "border-[var(--hairline-strong)] text-[var(--ink)] hover:bg-[var(--surface-subtle)]"}`}
          >
            {label}
          </button>
        ))}
      </div>
    </section>
  );
}
