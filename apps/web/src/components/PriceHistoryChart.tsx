import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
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
import {
  buildDailyHistorySeries,
  buildStoreBarData,
  computeYDomain,
  type DailyHistoryPoint,
  type StoreBarDatum,
} from "@/lib/history";

type PriceHistoryChartProps = {
  tradeItemId: string;
  offers: OfferDetail[];
};

export default function PriceHistoryChart({
  tradeItemId,
  offers,
}: PriceHistoryChartProps) {
  const [view, setView] = useState<"bars" | "timeline">("bars");
  const [days, setDays] = useState<"30" | "90" | "all">("90");
  const [showCard, setShowCard] = useState(true);

  const historyQuery = useQuery({
    queryKey: ["product-history", tradeItemId, days],
    queryFn: () => fetchProductHistory(tradeItemId, days),
  });

  const events = historyQuery.data?.events ?? [];

  const barData = useMemo(
    () => buildStoreBarData(offers, events),
    [offers, events],
  );
  const hasAnyMedian = barData.some((d) => d.median30dPen != null);

  const {
    points,
    activeRetailers,
    cardRetailers,
    hasCardHistory,
    lastObservedDate,
    isolatedDates,
    changedDates,
    cardPointDates,
  } = useMemo(() => buildDailyHistorySeries(events), [events]);

  const [visibleRetailers, setVisibleRetailers] = useState<Retailer[]>([]);
  useEffect(() => {
    setVisibleRetailers(activeRetailers);
  }, [activeRetailers]);

  const visibleList =
    visibleRetailers.length > 0 ? visibleRetailers : activeRetailers;
  const includeCardInDomain = showCard && hasCardHistory;
  const yDomain = useMemo(
    () => computeYDomain(points, visibleList, includeCardInDomain),
    [points, visibleList, includeCardInDomain],
  );
  const yDecimals = yDomain[1] - yDomain[0] < 10 ? 2 : 0;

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

  const toggleRetailer = (ret: Retailer) => {
    setVisibleRetailers((prev) => {
      if (prev.includes(ret)) {
        return prev.length > 1 ? prev.filter((r) => r !== ret) : prev;
      }
      return [...prev, ret];
    });
  };

  return (
    <section
      aria-label="Historial de precios"
      className="rounded-xl border border-slate-200 bg-white p-4 sm:p-6"
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-[#0F172A]">
            Comportamiento e historial de precios
          </h2>
          <p className="text-xs text-[#475569]">
            {view === "bars"
              ? "Comparativa por supermercado: precio normal hoy vs mediana 30d"
              : "Evolución diaria por supermercado (eje Y ajustado al rango real)"}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1" role="group" aria-label="Tipo de gráfico">
            <Button
              size="sm"
              variant={view === "bars" ? "primary" : "secondary"}
              onClick={() => setView("bars")}
            >
              Por tienda
            </Button>
            <Button
              size="sm"
              variant={view === "timeline" ? "primary" : "secondary"}
              onClick={() => setView("timeline")}
            >
              En el tiempo
            </Button>
          </div>

          {view === "timeline" ? (
            <div className="flex items-center gap-1" role="group" aria-label="Rango de historial">
              {(["30", "90", "all"] as const).map((opt) => (
                <Button
                  key={opt}
                  size="sm"
                  variant={days === opt ? "primary" : "secondary"}
                  onClick={() => setDays(opt)}
                >
                  {opt === "all" ? "Todo" : `${opt}d`}
                </Button>
              ))}
            </div>
          ) : null}
        </div>
      </div>

      {view === "bars" ? (
        barData.length === 0 ? (
          <div className="flex h-48 items-center justify-center text-sm text-[#475569]">
            No hay ofertas disponibles para graficar.
          </div>
        ) : (
          <div className="h-72 w-full min-w-0">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={barData}
                margin={{ top: 22, right: 16, left: 0, bottom: 8 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                <XAxis
                  dataKey="label"
                  tick={{ fontSize: 12, fill: "#0F172A", fontWeight: 600 }}
                />
                <YAxis
                  tickFormatter={(v: number) => `S/ ${v.toFixed(0)}`}
                  tick={{ fontSize: 12, fill: "#475569" }}
                  width={56}
                />
                <Tooltip
                  wrapperStyle={{ pointerEvents: "none" }}
                  content={({ active, payload }) => {
                    if (!active || !payload || payload.length === 0) return null;
                    const d = payload[0]?.payload as StoreBarDatum | undefined;
                    if (!d) return null;
                    return (
                      <div className="rounded-lg border border-slate-200 bg-white p-2.5 text-xs shadow-md space-y-1 tabular-nums">
                        <p className="font-bold" style={{ color: d.colorHex }}>
                          {d.label}
                        </p>
                        <p className="text-[#0F172A]">
                          Precio hoy: <span className="font-semibold">S/ {d.todayPen.toFixed(2)}</span>
                        </p>
                        {d.median30dPen != null ? (
                          <p className="text-[#475569]">
                            Mediana 30d: <span className="font-semibold">S/ {d.median30dPen.toFixed(2)}</span>
                          </p>
                        ) : null}
                        {d.cardPen != null ? (
                          <p className="text-[#0F766E]">
                            Tarjeta: <span className="font-semibold">S/ {d.cardPen.toFixed(2)}</span>
                          </p>
                        ) : null}
                        <p className="text-[#475569]">
                          Rango: S/ {d.minPen.toFixed(2)} – S/ {d.maxPen.toFixed(2)}
                        </p>
                      </div>
                    );
                  }}
                />
                <Legend />
                <Bar dataKey="todayPen" name="Precio hoy" radius={[6, 6, 0, 0]} maxBarSize={56}>
                  {barData.map((entry) => (
                    <Cell key={entry.retailer} fill={entry.colorHex} />
                  ))}
                  <LabelList
                    dataKey="todayPen"
                    position="top"
                    formatter={(v: number) => `S/ ${v.toFixed(2)}`}
                    style={{ fill: "#0F172A", fontSize: 11, fontWeight: 600 }}
                  />
                </Bar>
                {hasAnyMedian ? (
                  <Bar
                    dataKey="median30dPen"
                    name="Mediana 30d"
                    fill="#94A3B8"
                    radius={[6, 6, 0, 0]}
                    maxBarSize={56}
                  >
                    <LabelList
                      dataKey="median30dPen"
                      position="top"
                      formatter={(v: number) =>
                        typeof v === "number" ? `S/ ${v.toFixed(2)}` : ""
                      }
                      style={{ fill: "#475569", fontSize: 11 }}
                    />
                  </Bar>
                ) : null}
              </BarChart>
            </ResponsiveContainer>
          </div>
        )
      ) : (
        <>
          {(activeRetailers.length > 1 || hasCardHistory) ? (
            <div className="mb-3 flex flex-wrap items-center gap-1.5">
              {activeRetailers.length > 1 ? (
                <>
                  <span className="text-xs font-medium text-[#475569]">Tiendas:</span>
                  {activeRetailers.map((ret) => {
                    const active = visibleList.includes(ret);
                    return (
                      <button
                        key={ret}
                        type="button"
                        aria-pressed={active}
                        onClick={() => toggleRetailer(ret)}
                        className={`min-h-8 rounded-full border px-2.5 text-xs font-semibold cursor-pointer ${
                          active
                            ? "border-slate-300 bg-white text-[#0F172A]"
                            : "border-slate-200 bg-slate-100 text-[#475569] opacity-60"
                        }`}
                      >
                        <span style={{ color: RETAILER_META[ret].colorHex }}>● </span>
                        {RETAILER_META[ret].label}
                      </button>
                    );
                  })}
                </>
              ) : null}
              {hasCardHistory ? (
                <button
                  type="button"
                  aria-pressed={showCard}
                  onClick={() => setShowCard((v) => !v)}
                  className={`min-h-8 rounded-full border px-2.5 text-xs font-semibold cursor-pointer ${
                    showCard
                      ? "border-[#0F766E] bg-[#CCFBF1] text-[#0F766E]"
                      : "border-slate-200 bg-slate-100 text-[#475569]"
                  }`}
                >
                  Precio tarjeta
                </button>
              ) : null}
            </div>
          ) : null}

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
                    padding={{ left: 16, right: 24 }}
                    tickFormatter={(v: string) => formatDateShort(v).slice(0, 6)}
                    tick={{ fontSize: 12, fill: "#475569" }}
                    minTickGap={24}
                  />
                  <YAxis
                    tickFormatter={(v: number) => `S/ ${v.toFixed(yDecimals)}`}
                    tick={{ fontSize: 12, fill: "#475569" }}
                    width={64}
                    domain={yDomain}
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
                  {visibleList.map((ret) => {
                    const lastDt = lastObservedDate[ret];
                    const isoSet = isolatedDates[ret];
                    const chgSet = changedDates[ret];
                    const stroke = RETAILER_META[ret].colorHex;
                    return (
                      <Line
                        key={ret}
                        type="step"
                        dataKey={ret}
                        name={RETAILER_META[ret].label}
                        stroke={stroke}
                        strokeWidth={2}
                        connectNulls={false}
                        isAnimationActive={false}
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
                          if (dt === lastDt || isoSet.has(dt) || chgSet.has(dt)) {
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
                  {showCard
                    ? visibleList
                        .filter((ret) => cardRetailers.includes(ret))
                        .map((ret) => {
                          const cardKey = `card_${ret}` as keyof DailyHistoryPoint;
                          const cSet = cardPointDates[ret];
                          const stroke = RETAILER_META[ret].colorHex;
                          return (
                            <Line
                              key={`card-${ret}`}
                              type="step"
                              dataKey={cardKey}
                              name={`${RETAILER_META[ret].label} (Tarjeta)`}
                              stroke={stroke}
                              strokeWidth={2}
                              strokeDasharray="5 4"
                              connectNulls={false}
                              isAnimationActive={false}
                              dot={(dotProps: {
                                cx?: number;
                                cy?: number;
                                payload?: DailyHistoryPoint;
                              }) => {
                                const dt = dotProps.payload?.dt;
                                const val = dotProps.payload?.[cardKey];
                                if (
                                  typeof dotProps.cx !== "number" ||
                                  typeof dotProps.cy !== "number" ||
                                  typeof val !== "number" ||
                                  !dt ||
                                  !cSet.has(dt)
                                ) {
                                  return <g key={`card-${ret}-${dt ?? "none"}`} />;
                                }
                                return (
                                  <circle
                                    key={`card-${ret}-${dt}`}
                                    cx={dotProps.cx}
                                    cy={dotProps.cy}
                                    r={3.5}
                                    fill="#FFFFFF"
                                    stroke={stroke}
                                    strokeWidth={2}
                                  />
                                );
                              }}
                            />
                          );
                        })
                    : null}
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </>
      )}
    </section>
  );
}
