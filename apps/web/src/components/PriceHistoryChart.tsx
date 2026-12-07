import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { fetchProductHistory, type OfferDetail, type Retailer } from "@/api/client";
import { Button } from "@/components/ui/button";
import { ALL_RETAILERS, formatDateShort, formatPEN, RETAILER_META } from "@/lib/format";

type PriceHistoryChartProps = {
  tradeItemId: string;
  offers: OfferDetail[];
};

type ChartPoint = {
  dt: string;
  plazavea: number | null;
  metro: number | null;
  wong: number | null;
  tottus: number | null;
};

function addDaysIso(iso: string, delta: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + delta));
  return dt.toISOString().slice(0, 10);
}

export default function PriceHistoryChart({
  tradeItemId,
  offers,
}: PriceHistoryChartProps) {
  const [days, setDays] = useState<"30" | "90" | "all">("90");

  const historyQuery = useQuery({
    queryKey: ["product-history", tradeItemId, days],
    queryFn: () => fetchProductHistory(tradeItemId, days),
  });

  const medianPen = useMemo(() => {
    const meds = offers
      .map((o) => o.median_30d_cents)
      .filter((v): v is number => v != null && v > 0);
    if (meds.length === 0) return null;
    const minMed = Math.min(...meds);
    return Number((minMed / 100).toFixed(2));
  }, [offers]);

  const { points, activeRetailers } = useMemo(() => {
    const events = historyQuery.data?.events ?? [];
    if (events.length === 0) {
      return { points: [] as ChartPoint[], activeRetailers: [] as Retailer[] };
    }

    const byDate = new Map<string, Partial<Record<Retailer, number | null>>>();
    const present = new Set<Retailer>();

    const byRetailer = new Map<Retailer, typeof events>();
    for (const ev of events) {
      present.add(ev.retailer);
      const list = byRetailer.get(ev.retailer) ?? [];
      list.push(ev);
      byRetailer.set(ev.retailer, list);
    }

    for (const [ret, list] of byRetailer.entries()) {
      const sorted = [...list].sort((a, b) => a.valid_from.localeCompare(b.valid_from));
      for (let i = 0; i < sorted.length; i += 1) {
        const ev = sorted[i];
        const pricePen = Number((ev.selling_price_cents / 100).toFixed(2));
        const start = byDate.get(ev.valid_from) ?? {};
        start[ret] = pricePen;
        byDate.set(ev.valid_from, start);

        const end = byDate.get(ev.valid_to) ?? {};
        end[ret] = pricePen;
        byDate.set(ev.valid_to, end);

        const next = sorted[i + 1];
        if (next) {
          const gapDay = addDaysIso(ev.valid_to, 1);
          if (gapDay < next.valid_from) {
            const gapEntry = byDate.get(gapDay) ?? {};
            gapEntry[ret] = null;
            byDate.set(gapDay, gapEntry);
          }
        }
      }
    }

    const sortedDates = Array.from(byDate.keys()).sort();
    const out: ChartPoint[] = sortedDates.map((dt) => {
      const row = byDate.get(dt) ?? {};
      return {
        dt,
        plazavea: row.plazavea ?? null,
        metro: row.metro ?? null,
        wong: row.wong ?? null,
        tottus: row.tottus ?? null,
      };
    });

    return {
      points: out,
      activeRetailers: ALL_RETAILERS.filter((r) => present.has(r)),
    };
  }, [historyQuery.data]);

  return (
    <section
      aria-label="Historial de precios"
      className="rounded-xl border border-slate-200 bg-white p-4 sm:p-6"
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-[#0F172A]">
            Historial de precios
          </h2>
          <p className="text-xs text-[#475569]">
            Evolución diaria por supermercado (huecos indican días sin stock)
          </p>
        </div>
        <div className="flex items-center gap-1.5" role="group" aria-label="Rango de historial">
          {(["30", "90", "all"] as const).map((opt) => (
            <Button
              key={opt}
              size="sm"
              variant={days === opt ? "primary" : "secondary"}
              onClick={() => setDays(opt)}
            >
              {opt === "all" ? "Todo" : `${opt} días`}
            </Button>
          ))}
        </div>
      </div>

      {historyQuery.isLoading ? (
        <div className="flex h-72 items-center justify-center text-sm text-[#475569]">
          Cargando historial...
        </div>
      ) : points.length === 0 ? (
        <div className="flex h-48 items-center justify-center text-sm text-[#475569]">
          No hay eventos históricos registrados para este rango.
        </div>
      ) : (
        <div className="h-72 w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={points} margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
              <XAxis
                dataKey="dt"
                tickFormatter={(v: string) => formatDateShort(v).slice(0, 6)}
                tick={{ fontSize: 12, fill: "#475569" }}
                minTickGap={24}
              />
              <YAxis
                tickFormatter={(v: number) => `S/ ${v.toFixed(0)}`}
                tick={{ fontSize: 12, fill: "#475569" }}
                width={56}
                domain={["auto", "auto"]}
              />
              <Tooltip
                wrapperStyle={{ pointerEvents: "none" }}
                content={({ active, payload, label }) => {
                  if (!active || !payload || payload.length === 0) return null;
                  return (
                    <div className="rounded-lg border border-slate-200 bg-white p-2.5 text-xs shadow-md">
                      <p className="mb-1 font-semibold text-[#0F172A]">
                        {formatDateShort(String(label))}
                      </p>
                      {payload.map((entry) => {
                        const val = entry.value;
                        if (typeof val !== "number") return null;
                        return (
                          <p
                            key={String(entry.dataKey)}
                            className="flex items-center justify-between gap-3 tabular-nums"
                          >
                            <span style={{ color: entry.color }} className="font-medium">
                              {entry.name}
                            </span>
                            <span className="font-semibold text-[#0F172A]">
                              {formatPEN(Math.round(val * 100))}
                            </span>
                          </p>
                        );
                      })}
                    </div>
                  );
                }}
              />
              <Legend />
              {medianPen != null ? (
                <ReferenceLine
                  y={medianPen}
                  stroke="#475569"
                  strokeDasharray="4 4"
                  label={{
                    value: `Mediana 30d: S/ ${medianPen.toFixed(2)}`,
                    position: "insideTopRight",
                    fill: "#475569",
                    fontSize: 11,
                  }}
                />
              ) : null}
              {activeRetailers.map((ret) => (
                <Line
                  key={ret}
                  type="stepAfter"
                  dataKey={ret}
                  name={RETAILER_META[ret].label}
                  stroke={RETAILER_META[ret].colorHex}
                  strokeWidth={2}
                  dot={false}
                  connectNulls={false}
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </section>
  );
}
