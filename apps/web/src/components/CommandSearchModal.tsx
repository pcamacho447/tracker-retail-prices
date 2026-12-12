import { Dialog } from "@base-ui/react/dialog";
import { useQuery } from "@tanstack/react-query";
import { Link, linkOptions } from "@tanstack/react-router";
import { ArrowUpRight, Palette, Search } from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent, type MouseEvent } from "react";

import { fetchSearch, type TradeItemSummary } from "@/api/client";
import { formatPEN } from "@/lib/format";
import { DEFAULT_HOME_SEARCH } from "@/router";
import { useBasketStore } from "@/store/basketStore";
import { useThemeStore } from "@/store/themeStore";

type CommandSearchModalProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
};

const workspaceActions = [
  {
    title: "Explorar",
    keywords: "inicio catálogo productos",
    link: linkOptions({ to: "/", search: () => DEFAULT_HOME_SEARCH }),
  },
  {
    title: "Ofertas",
    keywords: "bajadas reales promociones descuentos trampas",
    link: linkOptions({ to: "/ofertas" }),
  },
  {
    title: "Ranking Base 100",
    keywords: "índice cadenas supermercados",
    link: linkOptions({ to: "/ranking" }),
  },
  {
    title: "Optimizador",
    keywords: "mi lista canasta ahorros envío",
    link: linkOptions({ to: "/lista" }),
  },
  {
    title: "Duelo de cadenas",
    keywords: "comparar plaza vea plazavea tottus supermercados",
    link: linkOptions({ to: "/comparar/$pair", params: { pair: "plaza-vea-vs-tottus" } }),
  },
  {
    title: "Cargar Canasta Básica INEI",
    keywords: "esenciales preset mi lista optimizador",
    link: linkOptions({ to: "/lista", search: { preset: "canasta-basica" } }),
  },
];

const rowActionClass = "flex min-h-11 min-w-0 flex-1 items-center justify-between gap-3 px-4 py-2 text-left text-sm font-semibold outline-offset-[-2px] hover:bg-[var(--surface-subtle)] focus-visible:bg-[var(--surface-subtle)] focus-visible:outline-2 focus-visible:outline-[var(--ink)]";

function normalizeSearch(value: string) {
  return value.toLowerCase().normalize("NFD").replace(/\p{Diacritic}/gu, "");
}

export function CommandSearchModal({ open, onOpenChange }: CommandSearchModalProps) {
  useEffect(() => {
    function handleShortcut(event: globalThis.KeyboardEvent) {
      if (
        event.defaultPrevented || event.isComposing || event.altKey || event.shiftKey ||
        !(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== "k"
      ) return;

      event.preventDefault();
      if (!event.repeat) onOpenChange(!open);
    }

    window.addEventListener("keydown", handleShortcut);
    return () => window.removeEventListener("keydown", handleShortcut);
  }, [open, onOpenChange]);

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-50 bg-black/55" />
        <CommandSearchContent open={open} onOpenChange={onOpenChange} />
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function CommandSearchContent({ open, onOpenChange }: CommandSearchModalProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const resultsRef = useRef<HTMLUListElement>(null);
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [addedMessage, setAddedMessage] = useState("");
  const addItem = useBasketStore((state) => state.addItem);
  const accent = useThemeStore((state) => state.accent);
  const toggleAccent = useThemeStore((state) => state.toggleAccent);
  const trimmedQuery = query.trim();

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedQuery(trimmedQuery), 220);
    return () => window.clearTimeout(timer);
  }, [trimmedQuery]);

  const searchReady = open && trimmedQuery !== "" && trimmedQuery === debouncedQuery;
  const search = useQuery({
    queryKey: ["command-search", debouncedQuery],
    queryFn: () => fetchSearch({ q: debouncedQuery, page_size: 8 }),
    enabled: searchReady,
    staleTime: 60_000,
    retry: false,
  });
  const products = searchReady ? search.data?.items ?? [] : [];
  const terms = normalizeSearch(trimmedQuery).split(/\s+/);
  const matchesQuery = (label: string) => {
    const text = normalizeSearch(label);
    return terms.every((term) => text.includes(term));
  };
  const actions = workspaceActions.filter(({ title, keywords }) => matchesQuery(`${title} ${keywords}`));
  const themeAction = `Cambiar tema a ${accent === "pop" ? "Coral" : "Pop"}`;
  const showThemeAction = matchesQuery(`${themeAction} acento visual`);
  const isSearching = trimmedQuery !== "" && (!searchReady || search.isPending);
  const searchFailed = searchReady && search.isError;
  const hasResults = products.length > 0 || actions.length > 0 || showThemeAction;
  const noResults = searchReady && search.isSuccess && !hasResults;
  const searchMessage = isSearching ? "Buscando productos…" : noResults ? `Sin resultados para «${trimmedQuery}»` : "";

  function handleKeyboardNavigation(event: KeyboardEvent<HTMLDivElement>) {
    if (event.defaultPrevented || event.nativeEvent.isComposing || event.altKey || event.ctrlKey || event.metaKey) return;

    if (!(event.target instanceof HTMLElement)) return;

    const input = inputRef.current;
    const fromInput = event.target === input;
    const fromResult = resultsRef.current?.contains(event.target);
    if (!fromInput && !fromResult) return;

    const results = Array.from(resultsRef.current?.querySelectorAll<HTMLElement>("[data-command-result]") ?? []);
    if (results.length === 0) return;

    if (event.key === "Enter" && fromInput) {
      event.preventDefault();
      results[0].click();
    }

    if (input && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      event.preventDefault();
      const focusTargets = [input, ...results];
      const row = event.target.closest("li");
      const currentIndex = fromInput ? 0 : focusTargets.findIndex((target) => row?.contains(target));
      const step = event.key === "ArrowDown" ? 1 : -1;
      focusTargets[(currentIndex + step + focusTargets.length) % focusTargets.length].focus();
    }
  }

  function closeForNavigation(event: MouseEvent<HTMLAnchorElement>) {
    if (!event.defaultPrevented && event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
      onOpenChange(false);
    }
  }

  function addProduct(product: TradeItemSummary) {
    addItem(product.trade_item_id, 1, product.canonical_name);
    const { qty } = useBasketStore.getState().items[product.trade_item_id];
    setAddedMessage(`Añadiste ${product.canonical_name} a Mi Lista. Tienes ${qty} en total.`);
  }

  return (
    <Dialog.Popup
      initialFocus={inputRef}
      onKeyDown={handleKeyboardNavigation}
      className="fixed top-[max(1rem,10dvh)] left-1/2 z-50 flex max-h-[calc(90dvh-1rem)] w-[calc(100%-2rem)] max-w-xl -translate-x-1/2 flex-col border border-[var(--hairline-strong)] bg-[var(--canvas)] text-[var(--ink)] shadow-2xl"
    >
      <Dialog.Title className="sr-only">Paleta de comandos rápida</Dialog.Title>
      <div className="flex min-h-14 shrink-0 items-center gap-3 border-b border-[var(--hairline)] bg-[var(--surface-elevated)] px-4">
        <Search className="size-4 shrink-0 text-[var(--ink-muted)]" aria-hidden="true" />
        <input
          ref={inputRef}
          type="search"
          aria-label="Buscar productos o acciones"
          placeholder="Busca un producto o una acción…"
          autoComplete="off"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setAddedMessage("");
          }}
          className="min-h-11 min-w-0 flex-1 bg-transparent text-base outline-offset-2 placeholder:text-[var(--ink-muted)] focus-visible:outline-2 focus-visible:outline-[var(--ink)] sm:text-sm"
        />
        <Dialog.Close
          aria-label="Esc, cerrar búsqueda rápida"
          className="inline-flex min-h-11 min-w-11 shrink-0 cursor-pointer items-center justify-center text-xs font-semibold text-[var(--ink-muted)] hover:text-[var(--ink)] focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
        >
          <kbd className="rounded-xs border border-[var(--hairline-strong)] px-1.5 py-0.5">Esc</kbd>
        </Dialog.Close>
      </div>

      <div className="min-h-0 overflow-y-auto overscroll-contain">
        <ul ref={resultsRef} hidden={!hasResults} aria-label="Resultados y acciones" className="divide-y divide-[var(--hairline)]">
          {products.map((product) => (
            <li key={product.trade_item_id} className="flex items-center gap-2 pr-4">
              <Link
                to="/producto/$tradeItemId"
                params={{ tradeItemId: product.trade_item_id }}
                onClick={closeForNavigation}
                data-command-result=""
                className={rowActionClass}
              >
                <span className="min-w-0">
                  <span className="block truncate">{product.canonical_name}</span>
                  <span className="block truncate text-xs font-normal text-[var(--ink-muted)]">
                    {[product.brand, product.department_label].filter(Boolean).join(" · ")}
                  </span>
                </span>
                <span className="price-pen shrink-0 text-xs">{formatPEN(product.min_selling_cents)}</span>
              </Link>
              <button
                type="button"
                aria-label={`Añadir ${product.canonical_name} a Mi Lista`}
                onClick={() => addProduct(product)}
                className="min-h-11 shrink-0 cursor-pointer border border-[var(--accent-border)] bg-[var(--accent)] px-2 text-xs font-semibold text-[var(--accent-ink)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ink)]"
              >
                + Lista
              </button>
            </li>
          ))}
          {actions.map(({ title, link }) => (
            <li key={title}>
              <Link {...link} onClick={closeForNavigation} data-command-result="" className={rowActionClass}>
                {title}
                <ArrowUpRight className="size-4 shrink-0 text-[var(--ink-muted)]" aria-hidden="true" />
              </Link>
            </li>
          ))}
          {showThemeAction && (
            <li>
              <button
                type="button"
                onClick={() => {
                  toggleAccent();
                  onOpenChange(false);
                }}
                data-command-result=""
                className={`w-full cursor-pointer ${rowActionClass}`}
              >
                {themeAction}
                <Palette className="size-4 shrink-0 text-[var(--ink-muted)]" aria-hidden="true" />
              </button>
            </li>
          )}
        </ul>
        {searchFailed && (
          <p role="alert" className="px-4 py-3 text-sm text-[var(--bad)]">No se pudieron buscar productos.</p>
        )}
        <p role="status" className={searchMessage ? "px-4 py-3 text-sm text-[var(--ink-muted)]" : "sr-only"}>
          {searchMessage}
        </p>
      </div>

      <p role="status" aria-label="Mi Lista" className={addedMessage ? "shrink-0 border-t border-[var(--hairline)] px-4 py-2 text-sm text-[var(--ink-muted)]" : "sr-only"}>
        {addedMessage}
      </p>
      <Dialog.Description className="shrink-0 border-t border-[var(--hairline)] bg-[var(--surface-subtle)] px-4 py-2 text-xs text-[var(--ink-muted)]">
        ↑ ↓ Navegar <span aria-hidden="true">·</span> Enter Abrir <span aria-hidden="true">·</span> Esc Cerrar
      </Dialog.Description>
    </Dialog.Popup>
  );
}
