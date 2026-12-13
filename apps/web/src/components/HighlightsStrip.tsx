import { Link } from "@tanstack/react-router";
import { ArrowRight, Plus } from "lucide-react";

import type { DealHighlightsResponse } from "@/api/client";
import { formatDropPct, formatPEN, RETAILER_META } from "@/lib/format";
import { useBasketStore } from "@/store/basketStore";

export function HighlightsStrip({
  data,
  onShowTraps,
}: {
  data: DealHighlightsResponse;
  onShowTraps: () => void;
}) {
  const addItem = useBasketStore((state) => state.addItem);
  const { hallazgo, trampa } = data;

  return (
    <section
      aria-label="Hallazgo y trampa de la semana"
      className="grid border border-border lg:grid-cols-[7fr_5fr]"
    >
      <div className="flex flex-col justify-between gap-4 bg-ink p-4 text-canvas sm:p-6">
        <div className="space-y-2">
          <div className="font-mono-num flex flex-wrap items-center justify-between gap-2 text-xs font-bold">
            <span className="bg-accent px-2 py-0.5 text-accent-ink">Hallazgo de la semana</span>
            {hallazgo?.is_new_30d_low && <span className="text-accent">Mínimo 30 días</span>}
          </div>
          {hallazgo ? (
            <>
              <h2 className="text-2xl leading-tight font-extrabold sm:text-3xl">
                {hallazgo.canonical_name} · {formatDropPct(hallazgo.drop_vs_median_pct)} en{" "}
                {RETAILER_META[hallazgo.retailer].label}
              </h2>
              <p className="text-sm text-canvas/85">
                Hoy a <strong className="price-num text-canvas">{formatPEN(hallazgo.selling_price_cents)}</strong>{" "}
                frente a su referencia de 30 días ({formatPEN(hallazgo.ref_price_cents ?? hallazgo.median_30d_cents)}).
              </p>
            </>
          ) : (
            <p className="text-sm text-canvas/85">Sin bajadas verificadas en este filtro.</p>
          )}
        </div>
        {hallazgo && (
          <div className="flex flex-wrap gap-2.5">
            <Link
              to="/producto/$tradeItemId"
              params={{ tradeItemId: hallazgo.trade_item_id }}
              className="inline-flex min-h-9 items-center gap-2 rounded-sm bg-accent px-3 text-xs font-bold text-accent-ink focus-visible:outline-canvas"
            >
              Ver gráfico <ArrowRight className="size-3.5" aria-hidden="true" />
            </Link>
            <button
              type="button"
              className="inline-flex min-h-9 cursor-pointer items-center gap-1.5 rounded-sm border border-canvas/35 px-3 text-xs font-semibold hover:bg-canvas hover:text-ink focus-visible:outline-canvas"
              onClick={() => addItem(hallazgo.trade_item_id, 1, hallazgo.canonical_name)}
            >
              <Plus className="size-3.5" aria-hidden="true" />
              Sumar a Mi Lista
            </button>
          </div>
        )}
      </div>
      <div className="flex flex-col justify-between gap-4 border-t border-border bg-surface p-4 sm:p-6 lg:border-t-0 lg:border-l">
        <div className="space-y-2">
          <div className="font-mono-num flex flex-wrap items-center justify-between gap-2 text-xs font-bold">
            <span className="bg-bad px-2 py-0.5 text-white">Trampa detectada</span>
            {trampa && <span className="text-bad">{Math.round(trampa.advertised_discount_pct)}% anunciado</span>}
          </div>
          {trampa ? (
            <>
              <h2 className="text-xl leading-tight font-extrabold text-ink">
                Ojo con {trampa.canonical_name}
              </h2>
              <p className="text-sm text-muted">
                {RETAILER_META[trampa.retailer].label} lo anuncia a{" "}
                <strong className="price-num text-ink">{formatPEN(trampa.selling_price_cents)}</strong>{" "}
                frente al precio de lista de {formatPEN(trampa.list_price_cents)}.
                {trampa.median_30d_cents != null && ` Su mediana de 30 días es ${formatPEN(trampa.median_30d_cents)}.`}
              </p>
            </>
          ) : (
            <p className="text-sm text-muted">Sin ofertas infladas detectadas en este filtro.</p>
          )}
        </div>
        {trampa && (
          <div className="flex flex-wrap items-center justify-between gap-x-4">
            <Link
              to="/producto/$tradeItemId"
              params={{ tradeItemId: trampa.trade_item_id }}
              className="inline-flex min-h-9 items-center gap-1 text-xs font-bold text-bad underline underline-offset-4"
            >
              Ver historial <ArrowRight className="size-3.5" aria-hidden="true" />
            </Link>
            <button
              type="button"
              onClick={onShowTraps}
              className="min-h-9 cursor-pointer text-xs font-medium text-ink underline underline-offset-4"
            >
              Ver todas las trampas
            </button>
          </div>
        )}
      </div>
    </section>
  );
}
