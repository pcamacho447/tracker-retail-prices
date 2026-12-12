import { useQuery } from "@tanstack/react-query";
import { Loader2, Search } from "lucide-react";
import { useEffect, useState } from "react";

import { fetchSearch } from "@/api/client";
import { Button } from "@/components/ui/button";
import { formatPEN } from "@/lib/format";
import { useBasketStore } from "@/store/basketStore";

export function QuickAddSearch() {
  const addItem = useBasketStore((s) => s.addItem);
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");

  useEffect(() => {
    const trimmed = query.trim();
    if (trimmed.length < 2) {
      setDebouncedQuery("");
      return;
    }
    const timer = window.setTimeout(() => {
      setDebouncedQuery(trimmed);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [query]);

  const searchQuery = useQuery({
    queryKey: ["quick-add-search", debouncedQuery],
    queryFn: () => fetchSearch({ q: debouncedQuery, page_size: 5 }),
    enabled: debouncedQuery.length >= 2,
  });

  const results = searchQuery.data?.items ?? [];
  const showResults = debouncedQuery.length >= 2 && debouncedQuery === query.trim();

  return (
    <div className="space-y-3 text-left">
      <div className="relative">
        <Search
          className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--ink-faint)]"
          aria-hidden="true"
        />
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Buscar producto para agregar (ej. arroz, leche, detergente)..."
          aria-label="Buscar producto para agregar a la lista"
          className="min-h-11 w-full rounded-md border border-[var(--hairline-strong)] bg-transparent pl-9 pr-3 text-sm text-[var(--ink)] placeholder:text-[var(--ink-muted)] focus:border-[var(--ink)] focus:outline-none"
        />
      </div>

      {showResults ? (
        searchQuery.isLoading ? (
          <div className="flex items-center gap-2 py-2 text-xs text-[var(--ink-muted)]">
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            Buscando productos...
          </div>
        ) : searchQuery.isError ? (
          <p className="text-xs text-[var(--bad)]">
            No se pudo buscar productos. Intenta nuevamente.
          </p>
        ) : results.length === 0 ? (
          <p className="text-xs text-[var(--ink-muted)]">
            No encontramos productos para &ldquo;{debouncedQuery}&rdquo;.
          </p>
        ) : (
          <ul className="divide-y divide-[var(--hairline)]">
            {results.map((item) => (
              <li
                key={item.trade_item_id}
                className="flex flex-wrap items-center justify-between gap-2 py-2.5"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-[var(--ink)]">
                    {item.canonical_name}
                  </p>
                  <p className="text-xs text-[var(--ink-muted)]">
                    <span className="tabular-nums">{item.n_retailers}</span>{" "}
                    {item.n_retailers === 1 ? "tienda" : "tiendas"} · desde{" "}
                    <span className="price-num font-semibold tabular-nums text-[var(--ink)]">
                      {formatPEN(item.min_effective_cents)}
                    </span>
                  </p>
                </div>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => addItem(item.trade_item_id, 1, item.canonical_name)}
                  className="min-h-10 shrink-0"
                >
                  + Agregar
                </Button>
              </li>
            ))}
          </ul>
        )
      ) : null}
    </div>
  );
}
