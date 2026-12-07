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
import { formatDateShort, formatPEN, RETAILER_META } from "@/lib/format";
import { buildDailyHistorySeries, type DailyHistoryPoint } from "@/lib/history";

type PriceHistoryChartProps = {
  tradeItemId: string;
  offers: OfferDetail[];
};

export default function PriceHistoryChart({
  tradeItemId,
  offers,
}: PriceHistoryChartProps) {
  const [days, setDays] = useState<"30" | "90" | "all">("90");

  const historyQuery = useQuery({
    queryKey: ["product-history", tradeItemId, days],
    queryFn: () => fetchProductHistory(tradeItemId, days),
  });

  const mediansByRetailer = useMemo(
    () =>
      offers
        .filter((o) => o.median_30d_cents != null && o.median_30d_cents > 0)
        .map((o) => ({
          retailer: o.retailer,
          medianCents: o.median_30d_cents!,
          medianPen: Number((o.median_30d_cents! / 100).toFixed(2)),
        })),
    [offers],
  );

  const singleMedian = mediansByRetailer.length === 1 ? mediansByRetailer[0] : null;

  const { points, activeRetailers, lastObservedDate, isolatedDates } = useMemo(
    () => buildDailyHistorySeries(historyQuery.data?.events ?? []),
    [historyQuery.data],
  );

  return (
    <section
      aria-label="Historial de precios"
      className="rounded-xl border border-slate-200 bg-white p-4 sm:p-6"
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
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

      {mediansByRetailer.length > 0 ? (
        <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg bg-slate-50 px-3 py-2 text-xs text-[#475569]">
          <span className="font-semibold text-[#0F172A]">Mediana 30d:</span>
          {mediansByRetailer.map((m) => (
            <span key={m.retailer} className="inline-flex items-center gap-1.5 tabular-nums">
              <span
                className="font-semibold"
                style={{ color: RETAILER_META[m.retailer].colorHex }}
              >
                {RETAILER_META[m.retailer].label}:
              </span>
              <span className="font-medium text-[#0F172A]">
                {formatPEN(m.medianCents)}
              </span>
            </span>
          ))}
        </div>
      ) : null}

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
                  const row = payload[0]?.payload as DailyHistoryPoint | undefined;
                  return (
                    <div className="rounded-lg border border-slate-200 bg-white p-2.5 text-xs shadow-md">
                      <p className="mb-1 font-semibold text-[#0F172A]">
                        {formatDateShort(String(label))}
                      </p>
                      {payload.map((entry) => {
                        const val = entry.value;
                        const ret = entry.dataKey as Retailer;
                        if (typeof val !== "number") return null;
                        const cardKey = `card_${ret}` as keyof DailyHistoryPoint;
                        const cardVal = row ? row[cardKey] : null;
                        return (
                          <div key={String(entry.dataKey)} className="space-y-0.5">
                            <p className="flex items-center justify-between gap-3 tabular-nums">
                              <span style={{ color: entry.color }} className="font-medium">
                                {entry.name}
                              </span>
                              <span className="font-semibold text-[#0F172A]">
                                {formatPEN(Math.round(val * 100))}
                              </span>
                            </p>
                            {typeof cardVal === "number" ? (
                              <p className="text-right text-[11px] text-[#0F766E] tabular-nums">
                                Tarjeta: {formatPEN(Math.round(cardVal * 100))}
                              </p>
                            ) : null}
                          </div>
                        );
                      })}
                    </div>
                  );
                }}
              />
              <Legend />
              {singleMedian ? (
                <ReferenceLine
                  y={singleMedian.medianPen}
                  stroke="#475569"
                  strokeDasharray="4 4"
                  label={{
                    value: `Mediana 30d ${RETAILER_META[singleMedian.retailer].label}: S/ ${singleMedian.medianPen.toFixed(2)}`,
                    position: "insideTopRight",
                    fill: "#475569",
                    fontSize: 11,
                  }}
                />
              ) : null}
              {activeRetailers.map((ret) => {
                const lastDt = lastObservedDate[ret];
                const isoSet = isolatedDates[ret];
                const stroke = RETAILER_META[ret].colorHex;
                return (
                  <Line
                    key={ret}
                    type="stepAfter"
                    dataKey={ret}
                    name={RETAILER_META[ret].label}
                    stroke={stroke}
                    strokeWidth={2}
                    connectNulls={false}
                    dot={(dotProps: {
                      cx?: number;
                      cy?: number;
                      payload?: DailyHistoryPoint;
                    }) => {
                      const dt = dotProps.payload?.dt;
                      const val = dotProps.payload?.[ret];
                      if (
                        typeof dotProps.cx !== "number" ||
                        typeof dotProps.cy !== "number" ||
                        typeof val !== "number" ||
                        !dt
                      ) {
                        return <g key={`${ret}-${dt ?? "none"}`} />;
                      }
                      if (dt === lastDt || isoSet.has(dt)) {
                        return (
                          <circle
                            key={`${ret}-${dt}`}
                            cx={dotProps.cx}
                            cy={dotProps.cy}
                            r={4}
                            fill={stroke}
                            stroke="#FFFFFF"
                            strokeWidth={1.5}
                          />
                        );
                      }
                      return <g key={`${ret}-${dt}`} />;
                    }}
                  />
                );
              })}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </section>
  );
}
