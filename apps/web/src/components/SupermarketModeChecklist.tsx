import { useState, type ReactNode } from "react";

import type { LineBreakdown, Retailer } from "@/api/client";
import { Button } from "@/components/ui/button";
import { formatPEN } from "@/lib/format";
import type { PersistedBasketItem } from "@/store/basketStore";

export function SupermarketModeChecklist({ groups, items, ready, children }: {
  groups: ReadonlyMap<Retailer, LineBreakdown[]>;
  items: Record<string, PersistedBasketItem>;
  ready: boolean;
  children: (checkboxFor: (line: LineBreakdown) => ReactNode) => ReactNode;
}) {
  const [active, setActive] = useState(false);
  const [checked, setChecked] = useState<Record<string, string>>({});
  const keyFor = (line: LineBreakdown) =>
    JSON.stringify([items[line.trade_item_id]?.addedAt, line.retailer, line.qty]);
  const lines = [...groups.values()].flat();
  const marked = lines.filter((line) => checked[line.trade_item_id] === keyFor(line));
  const markedCents = marked.reduce((total, line) => total + line.line_total_cents, 0);
  const pendingCents = lines.reduce((total, line) => total + line.line_total_cents, 0) - markedCents;

  function checkboxFor(line: LineBreakdown) {
    if (!active || !ready) return null;
    const key = keyFor(line);
    return (
      <input
        type="checkbox"
        aria-label={`${line.qty} × ${line.canonical_name}`}
        checked={checked[line.trade_item_id] === key}
        onChange={(event) => {
          const mark = event.target.checked;
          setChecked((previous) => ({ ...previous, [line.trade_item_id]: mark ? key : "" }));
        }}
        className="mt-1 size-5 shrink-0 cursor-pointer accent-[var(--good)]"
      />
    );
  }

  return (
    <section aria-label="Checklist del supermercado" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-semibold text-[var(--ink)]">Compra por supermercado</h2>
        <Button
          type="button"
          variant={active ? "primary" : "secondary"}
          aria-pressed={active}
          onClick={() => setActive((enabled) => !enabled)}
        >
          Modo Supermercado
        </Button>
      </div>
      {active && ready && lines.length > 0 ? (
        <div className="space-y-2 border-y border-[var(--hairline)] py-3 text-xs">
          <div aria-live="polite" className="flex flex-wrap items-baseline justify-between gap-2">
            <p className="font-semibold">{marked.length} de {lines.length} productos marcados</p>
            <p className="price-num tabular-nums text-[var(--ink-muted)]">
              <span className="font-semibold text-[var(--good)]">{formatPEN(markedCents)} en el carrito</span>
              {" · "}Faltan {formatPEN(pendingCents)}
            </p>
          </div>
          <progress
            aria-label="Progreso de la compra"
            value={marked.length}
            max={lines.length}
            className="h-1.5 w-full accent-[var(--good)]"
          />
          {marked.length > 0 ? (
            <button
              type="button"
              onClick={() => setChecked({})}
              className="min-h-10 text-[var(--ink-muted)] underline underline-offset-4 hover:text-[var(--ink)]"
            >
              Reiniciar marcas
            </button>
          ) : null}
        </div>
      ) : active ? (
        <p role="status" className="text-sm text-[var(--ink-muted)]">
          {ready ? "No hay productos disponibles para marcar." : "Esperando la asignación de productos."}
        </p>
      ) : null}
      {children(checkboxFor)}
    </section>
  );
}
