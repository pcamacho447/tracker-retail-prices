import { Sparkles } from "lucide-react";

import type { LineBreakdown } from "@/api/client";
import { Button } from "@/components/ui/button";
import { formatPEN } from "@/lib/format";
import { useBasketStore, type CardKey } from "@/store/basketStore";

const CARD_KEYS: Partial<Record<string, CardKey>> = {
  "Oh!": "oh",
  CMR: "cmr",
  Cencosud: "cencosud",
};

export function PromoTierBanner({ line }: { line: LineBreakdown }) {
  const setQty = useBasketStore((state) => state.setQty);
  const setCard = useBasketStore((state) => state.setCard);
  const currentQty = useBasketStore((state) => state.items[line.trade_item_id]?.qty);
  const hint = line.next_tier_hint;
  if (!hint || currentQty !== line.qty) return null;

  const card = hint.card_program ? CARD_KEYS[hint.card_program] : undefined;
  if (hint.kind === "card_savings") {
    if (!card) return null;
    return (
      <button
        type="button"
        onClick={() => setCard(card, true)}
        className="inline-flex min-h-10 items-center gap-1.5 text-xs font-medium text-[var(--good)] underline-offset-4 hover:underline"
      >
        <Sparkles className="size-3.5 shrink-0" aria-hidden="true" />
        Activar tarjeta {hint.card_program} y ahorrar {formatPEN(hint.potential_savings_cents)}
      </button>
    );
  }

  if (hint.add_qty < 1 || hint.target_qty > 99 || line.qty + hint.add_qty !== hint.target_qty) {
    return null;
  }

  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-l-2 border-[var(--good)] bg-[var(--surface-subtle)] px-3 py-2 text-xs">
      <div className="space-y-0.5">
        <p className="flex items-center gap-1.5 font-semibold text-[var(--good)]">
          <Sparkles className="size-3.5 shrink-0" aria-hidden="true" />
          Promoción por cantidad{hint.promo_type ? ` · ${hint.promo_type}` : ""}
        </p>
        <p className="text-[var(--ink-muted)]">
          {hint.target_qty} unidades por {formatPEN(hint.next_total_cents)} · Ahorro de{" "}
          {formatPEN(hint.potential_savings_cents)} frente al precio normal
        </p>
      </div>
      <Button
        type="button"
        variant="secondary"
        size="sm"
        onClick={() => setQty(line.trade_item_id, hint.target_qty)}
      >
        Agrega +{hint.add_qty} para llevar {hint.target_qty}
      </Button>
    </div>
  );
}
