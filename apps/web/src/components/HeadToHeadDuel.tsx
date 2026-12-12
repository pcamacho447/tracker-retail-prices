import { hashKey, useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { ArrowLeftRight } from "lucide-react";
import { useId, useState } from "react";

import {
  MAX_BASKET_ITEMS,
  fetchCatalogDuel,
  fetchMeta,
  postCompareBasket,
  type BasketCompareItem,
  type BasketCompareResponse,
  type CatalogDuelResponse,
  type CatalogDuelRow,
  type Retailer,
} from "@/api/client";
import { RetailerBadge } from "@/components/RetailerBadge";
import { Button } from "@/components/ui/button";
import { ALL_RETAILERS, formatDateShort, formatPEN, RETAILER_META } from "@/lib/format";
import { cardsToApiList, useBasketStore } from "@/store/basketStore";

type DuelFilter = "all" | "left" | "right";
type DuelRow = CatalogDuelRow | BasketCompareItem;
type DuelResult = {
  date: string;
  commonCount: number;
  leftWins: number;
  rightWins: number;
  ties: number;
  leftTotal: number;
  rightTotal: number;
  winner: CatalogDuelResponse["winner"];
  savings: number;
  savingsPct: number;
  rows: Record<DuelFilter, DuelRow[]>;
  coverage?: {
    leftOnly: number;
    rightOnly: number;
    neither: number;
  };
};

const selectClass = "min-h-11 max-w-full rounded-md border border-[var(--hairline-strong)] bg-[var(--canvas)] px-2.5 text-sm font-medium text-[var(--ink)]";
const scopeClass = "inline-flex min-h-10 items-center rounded-md border px-3 text-sm font-medium transition-colors";
const scopeActive = "border-[var(--ink)] bg-[var(--ink)] text-[var(--canvas)]";
const scopeInactive = "border-[var(--hairline-strong)] text-[var(--ink)] hover:bg-[var(--surface-subtle)]";

function catalogResult(data: CatalogDuelResponse): DuelResult {
  const savings = Math.abs(data.left_total_cents - data.right_total_cents);
  const highestTotal = Math.max(data.left_total_cents, data.right_total_cents);
  return {
    date: data.data_dt,
    commonCount: data.common_count,
    leftWins: data.left_wins_count,
    rightWins: data.right_wins_count,
    ties: data.ties_count,
    leftTotal: data.left_total_cents,
    rightTotal: data.right_total_cents,
    winner: data.winner,
    savings,
    savingsPct: data.savings_pct ?? (highestTotal > 0 ? Math.round(savings * 10_000 / highestTotal) / 100 : 0),
    rows: { all: data.sample_rows, left: data.top_left_wins, right: data.top_right_wins },
  };
}

function listResult(data: BasketCompareResponse): DuelResult {
  const leftWins = data.common_items.filter((row) => row.winner === "left");
  const rightWins = data.common_items.filter((row) => row.winner === "right");
  return {
    date: data.data_dt,
    commonCount: data.common_items.length,
    leftWins: leftWins.length,
    rightWins: rightWins.length,
    ties: data.common_items.length - leftWins.length - rightWins.length,
    leftTotal: data.left_common_total_cents,
    rightTotal: data.right_common_total_cents,
    winner: data.winner,
    savings: data.savings_cents,
    savingsPct: data.savings_pct,
    rows: {
      all: [...data.common_items, ...data.left_only_items, ...data.right_only_items, ...data.neither_items],
      left: leftWins,
      right: rightWins,
    },
    coverage: {
      leftOnly: data.left_only_items.length,
      rightOnly: data.right_only_items.length,
      neither: data.neither_items.length,
    },
  };
}

function WinShareBar({ left, right, result }: { left: Retailer; right: Retailer; result: DuelResult }) {
  const shares = [
    { label: RETAILER_META[left].label, count: result.leftWins, color: RETAILER_META[left].colorHex },
    { label: RETAILER_META[right].label, count: result.rightWins, color: RETAILER_META[right].colorHex },
    { label: "Empates", count: result.ties, color: "var(--ink-faint)" },
  ].map((share) => ({
    ...share,
    percent: Math.round(share.count / result.commonCount * 100),
  }));

  return (
    <div className="space-y-2">
      <div
        role="img"
        aria-label={shares.map(({ label, percent }) => `${label} ${percent}%`).join(", ")}
        className="flex h-2.5 w-full overflow-hidden rounded-full bg-[var(--surface-subtle)]"
      >
        {shares.map(({ label, count, color }) => (
          <span key={label} style={{ flexGrow: count, flexBasis: 0, backgroundColor: color }} />
        ))}
      </div>
      <ul className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-[var(--ink-muted)]">
        {shares.map(({ label, count, percent, color }) => (
          <li key={label} className="flex items-center gap-1.5">
            <span className="size-2 shrink-0 rounded-full" style={{ backgroundColor: color }} aria-hidden="true" />
            {label} · {count} ({percent}%)
          </li>
        ))}
      </ul>
    </div>
  );
}

function DuelPrice({ cents, mechanism, wins }: {
  cents: number | null;
  mechanism?: BasketCompareItem["left_mechanism"];
  wins: boolean;
}) {
  return (
    <td className={`px-2 py-3 text-right sm:px-3 ${wins ? "font-semibold text-[var(--good)]" : ""}`}>
      {cents === null ? (
        <span className="text-xs text-[var(--ink-muted)]">Sin precio</span>
      ) : (
        <span className="price-num whitespace-nowrap tabular-nums">{formatPEN(cents)}</span>
      )}
      {mechanism === "card" || mechanism === "promo" ? (
        <span className="block text-xs text-[var(--ink-muted)]">
          {mechanism === "card" ? "Tarjeta" : "Promo"}
        </span>
      ) : null}
    </td>
  );
}

function DuelProductRow({ row }: { row: DuelRow }) {
  const nameId = useId();
  const item = useBasketStore((state) => state.items[row.trade_item_id]);
  const addItem = useBasketStore((state) => state.addItem);
  const name = row.canonical_name ?? item?.name ?? "Producto sin ficha";

  return (
    <tr>
      <th scope="row" className="py-3 pr-2 text-left font-medium">
        <span id={nameId}>
          {row.slug ? (
            <Link
              to="/producto/$tradeItemId"
              params={{ tradeItemId: row.trade_item_id }}
              className="underline-offset-4 hover:underline"
            >
              {name}
            </Link>
          ) : name}
        </span>
        {"qty" in row ? <span className="block text-xs text-[var(--ink-muted)]">×{row.qty}</span> : null}
      </th>
      <DuelPrice cents={row.left_cents} mechanism={"left_mechanism" in row ? row.left_mechanism : undefined} wins={row.winner === "left"} />
      <DuelPrice cents={row.right_cents} mechanism={"right_mechanism" in row ? row.right_mechanism : undefined} wins={row.winner === "right"} />
      <td className="py-3 pl-2 text-right">
        <Button
          type="button"
          variant="secondary"
          size="sm"
          aria-describedby={nameId}
          disabled={item?.qty === 99}
          onClick={() => addItem(row.trade_item_id, 1, row.canonical_name ?? undefined)}
          className="min-h-10"
        >
          + Lista
        </Button>
        {item ? <span className="mt-1 block text-xs text-[var(--ink-muted)]">{item.qty} en lista</span> : null}
      </td>
    </tr>
  );
}

export function HeadToHeadDuel({ left, right, pair, search, onPairChange, onDepartmentChange }: {
  left: Retailer;
  right: Retailer;
  pair: string;
  search: { scope?: "list" | "catalog"; department?: string };
  onPairChange: (left: Retailer, right: Retailer) => void;
  onDepartmentChange: (department: string | undefined) => void;
}) {
  const [filter, setFilter] = useState<DuelFilter>("all");
  const scope = search.scope ?? "catalog";
  const [page, setPage] = useState({ scope, department: search.department, topN: 12 });
  const sameScope = page.scope === scope && page.department === search.department;
  if (!sameScope) setPage({ scope, department: search.department, topN: 12 });
  const topN = sameScope ? page.topN : 12;
  const items = useBasketStore((state) => state.items);
  const cards = useBasketStore((state) => state.cards);
  const includeListedUnknown = useBasketStore((state) => state.includeListedUnknown);
  const cardsHeld = cardsToApiList(cards);
  const catalogFilters = {
    department: search.department,
    cards_held: cardsHeld,
    include_listed_unknown: includeListedUnknown,
  };
  const catalogKey = ["catalog-duel", left, right, catalogFilters] as const;
  const listRequest = {
    left,
    right,
    items: Object.entries(items).map(([trade_item_id, item]) => ({ trade_item_id, qty: item.qty })),
    cards_held: cardsHeld,
    include_listed_unknown: includeListedUnknown,
  };
  const overItemLimit = listRequest.items.length > MAX_BASKET_ITEMS;
  const { data: meta } = useQuery({
    queryKey: ["meta"],
    queryFn: fetchMeta,
    staleTime: 5 * 60_000,
    enabled: scope === "catalog",
  });
  const catalogQuery = useQuery({
    queryKey: [...catalogKey, topN],
    queryFn: () => fetchCatalogDuel(left, right, { ...catalogFilters, top_n: topN }),
    enabled: scope === "catalog",
    placeholderData: (previous, previousQuery) =>
      previousQuery && hashKey(previousQuery.queryKey.slice(0, -1)) === hashKey(catalogKey) ? previous : undefined,
    select: catalogResult,
  });
  const listQuery = useQuery({
    queryKey: ["list-duel", listRequest],
    queryFn: () => postCompareBasket(listRequest),
    enabled: scope === "list" && listRequest.items.length > 0 && !overItemLimit,
    select: listResult,
  });
  const query = scope === "list" ? listQuery : catalogQuery;
  const result = query.data;
  const leftName = RETAILER_META[left].label;
  const rightName = RETAILER_META[right].label;
  const departments = meta?.departments ?? [];
  const scopeOptions = [["list", "Sobre Mi Lista"], ["catalog", "Todo el Catálogo"]] as const;
  const filters = [
    { key: "all", label: "Todos" },
    { key: "left", label: `Gana ${leftName} (${result?.leftWins ?? 0})` },
    { key: "right", label: `Gana ${rightName} (${result?.rightWins ?? 0})` },
  ] as const;

  return (
    <section aria-label="Duelo directo entre supermercados" className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--hairline)] pb-5">
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Supermercados del duelo">
          <select
            aria-label="Supermercado A"
            value={left}
            onChange={(event) => onPairChange(event.target.value as Retailer, right)}
            className={selectClass}
          >
            {ALL_RETAILERS.filter((retailer) => retailer !== right).map((retailer) => (
              <option key={retailer} value={retailer}>{RETAILER_META[retailer].label}</option>
            ))}
          </select>
          <Button
            type="button"
            size="icon"
            variant="secondary"
            aria-label="Intercambiar cadenas"
            onClick={() => onPairChange(right, left)}
            className="size-11"
          >
            <ArrowLeftRight className="size-4" aria-hidden="true" />
          </Button>
          <select
            aria-label="Supermercado B"
            value={right}
            onChange={(event) => onPairChange(left, event.target.value as Retailer)}
            className={selectClass}
          >
            {ALL_RETAILERS.filter((retailer) => retailer !== left).map((retailer) => (
              <option key={retailer} value={retailer}>{RETAILER_META[retailer].label}</option>
            ))}
          </select>
        </div>
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Alcance del duelo">
          {scopeOptions.map(([option, label]) => (
            <Link
              key={option}
              to="/comparar/$pair"
              params={{ pair }}
              search={{ scope: option, department: search.department }}
              resetScroll={false}
              aria-current={scope === option ? "true" : undefined}
              onClick={() => setFilter("all")}
              className={`${scopeClass} ${scope === option ? scopeActive : scopeInactive}`}
            >
              {label}
            </Link>
          ))}
        </div>
        {scope === "catalog" && (departments.length > 0 || search.department) ? (
          <select
            aria-label="Categoría del catálogo"
            value={search.department ?? ""}
            onChange={(event) => {
              setFilter("all");
              onDepartmentChange(event.target.value || undefined);
            }}
            className={selectClass}
          >
            <option value="">Todas las categorías</option>
            {search.department && !departments.some((department) => department.slug === search.department) ? (
              <option value={search.department}>{search.department}</option>
            ) : null}
            {departments.map((department) => (
              <option key={department.slug} value={department.slug}>{department.label}</option>
            ))}
          </select>
        ) : null}
      </div>

      {scope === "list" && listRequest.items.length === 0 ? (
        <div className="space-y-3 py-5">
          <p className="text-sm text-[var(--ink-muted)]">Tu lista está vacía.</p>
          <Link to="/lista" className="text-sm font-semibold underline underline-offset-4">Agregar productos a Mi Lista</Link>
        </div>
      ) : scope === "list" && overItemLimit ? (
        <div className="space-y-3 py-5">
          <p role="status" className="text-sm text-[var(--ink-muted)]">
            Tu lista tiene {listRequest.items.length} productos. Reduce la lista al límite de {MAX_BASKET_ITEMS} productos distintos para comparar precios.
          </p>
          <Link to="/lista" className="text-sm font-semibold underline underline-offset-4">Editar Mi Lista</Link>
        </div>
      ) : query.isLoading ? (
        <p role="status" className="py-5 text-sm text-[var(--ink-muted)]">Calculando comparativa cara a cara...</p>
      ) : query.isError ? (
        <div className="space-y-3 py-5">
          <p role="alert" className="text-sm text-[var(--bad)]">No pudimos calcular la comparativa en este momento.</p>
          <Button type="button" variant="secondary" onClick={() => void query.refetch()}>Reintentar</Button>
        </div>
      ) : result ? (
        <>
          <DuelSummary result={result} left={left} right={right} />
          {(result.commonCount > 0 || result.coverage) ? (
            <div className="space-y-3">
              <h2 className="text-base font-semibold text-[var(--ink)]">Comparación producto por producto</h2>
              <div role="group" aria-label="Filtrar productos del duelo" className="flex flex-wrap gap-2">
                {filters.map(({ key, label }) => (
                  <Button
                    key={key}
                    type="button"
                    size="sm"
                    variant={filter === key ? "primary" : "secondary"}
                    aria-pressed={filter === key}
                    onClick={() => setFilter(key)}
                    className="min-h-10"
                  >
                    {label}
                  </Button>
                ))}
              </div>
              {scope === "catalog" ? (
                <p className="text-xs text-[var(--ink-muted)]">
                  {filter === "all"
                    ? "Productos en común ordenados por mayor diferencia de precio."
                    : "Productos con mayor diferencia a favor de esta cadena."}
                </p>
              ) : null}
              {result.rows[filter].length > 0 ? (
                <div className="overflow-x-auto">
                  <table aria-label="Precios por producto" className="w-full border-collapse text-sm text-[var(--ink)]">
                    <thead className="border-b border-[var(--hairline-strong)] text-xs text-[var(--ink-muted)]">
                      <tr>
                        <th scope="col" className="py-2.5 pr-2 text-left">Producto</th>
                        <th scope="col" className="px-2 py-2.5 text-right sm:px-3">{leftName}</th>
                        <th scope="col" className="px-2 py-2.5 text-right sm:px-3">{rightName}</th>
                        <th scope="col" className="py-2.5 pl-2 text-right">Mi Lista</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--hairline)] border-b border-[var(--hairline)]">
                      {result.rows[filter].map((row) => <DuelProductRow key={row.trade_item_id} row={row} />)}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="py-4 text-sm text-[var(--ink-muted)]">Sin productos en este filtro.</p>
              )}
              {scope === "catalog" && (topN < 50 || catalogQuery.isPlaceholderData) && result.commonCount > result.rows[filter].length ? (
                <Button
                  type="button"
                  variant="secondary"
                  aria-disabled={catalogQuery.isPlaceholderData || undefined}
                  onClick={() => {
                    if (!catalogQuery.isPlaceholderData) setPage({ ...page, topN: topN === 12 ? 25 : 50 });
                  }}
                >
                  Ver más productos
                </Button>
              ) : null}
            </div>
          ) : null}
        </>
      ) : null}
    </section>
  );
}

function DuelSummary({ result, left, right }: { result: DuelResult; left: Retailer; right: Retailer }) {
  const leftName = RETAILER_META[left].label;
  const rightName = RETAILER_META[right].label;
  const { coverage, commonCount } = result;
  const winner = result.winner === "left" ? leftName : rightName;

  return (
    <section aria-label="Resultado cara a cara" className="space-y-4 border-b border-[var(--hairline)] pb-5">
      {commonCount > 0 ? (
        <div className="grid gap-6 md:grid-cols-3 md:items-center">
          <div>
            <p className="text-xs font-medium text-[var(--ink-muted)]">Resultado en productos en común</p>
            <h2 className="mt-1 text-xl font-semibold text-[var(--ink)]">
              {result.winner === "tie" ? "Empate" : `${winner} tiene el menor total`}
            </h2>
            {result.savings > 0 ? (
              <p className="price-num mt-1 text-sm font-semibold text-[var(--good)]">
                Ahorro de {formatPEN(result.savings)} ({result.savingsPct}%)
              </p>
            ) : null}
          </div>
          <WinShareBar left={left} right={right} result={result} />
          <div className="grid grid-cols-2 gap-4">
            {([[left, result.leftTotal], [right, result.rightTotal]] as const).map(([retailer, cents]) => (
              <div key={retailer} className="space-y-1">
                <RetailerBadge retailer={retailer} />
                <p className="price-num price-pen text-lg font-semibold tabular-nums text-[var(--ink)]">{formatPEN(cents)}</p>
              </div>
            ))}
          </div>
        </div>
      ) : (
        <p className="text-sm text-[var(--ink-muted)]">No hay precios en común para comparar.</p>
      )}
      <p className="text-xs text-[var(--ink-muted)]">
        {coverage
          ? `${commonCount} de ${commonCount + coverage.leftOnly + coverage.rightOnly + coverage.neither} productos en común`
          : `${commonCount} ${commonCount === 1 ? "producto" : "productos"} en común`}
        {" · "}Datos al {formatDateShort(result.date)}
      </p>
      {coverage && (coverage.leftOnly > 0 || coverage.rightOnly > 0 || coverage.neither > 0) ? (
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-[var(--ink-muted)]">
          {coverage.leftOnly > 0 ? <li>Solo en {leftName} · {coverage.leftOnly}</li> : null}
          {coverage.rightOnly > 0 ? <li>Solo en {rightName} · {coverage.rightOnly}</li> : null}
          {coverage.neither > 0 ? <li>Sin precio en ambas cadenas · {coverage.neither}</li> : null}
        </ul>
      ) : null}
    </section>
  );
}
