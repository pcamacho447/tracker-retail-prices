import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { fetchProductHistory, type OfferDetail, type Retailer } from "@/api/client";
import { RetailerBadge } from "@/components/RetailerBadge";
import { Button } from "@/components/ui/button";
import { formatDateShort, formatPEN, RETAILER_META } from "@/lib/format";
import {
  buildDailyHistorySeries,
  buildStoreBarData,
  computeRetailerPeriodStats,
  computeYDomain,
  slicePointsLastDays,
  type DailyHistoryPoint,
  type StoreBarDatum,
} from "@/lib/history";

type PriceHistoryChartProps = {
  tradeItemId: string;
  offers: OfferDetail[];
  onRequestAlert?: (suggestedCents: number) => void;
};

type TimeframeOption = "7" | "30" | "90" | "all";

export default function PriceHistoryChart({
  tradeItemId,
  offers,
  onRequestAlert,
}: PriceHistoryChartProps) {
  const [view, setView] = useState<"stock" | "bars">("stock");
  const [timeframe, setTimeframe] = useState<TimeframeOption>("90");
  const [selectedRetailer, setSelectedRetailer] = useState<"all" | Retailer>("all");
  const [showCard, setShowCard] = useState(true);

  const apiDays: "30" | "90" | "all" = timeframe === "7" ? "30" : timeframe;

  const historyQuery = useQuery({
    queryKey: ["product-history", tradeItemId, apiDays],
    queryFn: () => fetchProductHistory(tradeItemId, apiDays),
  });

  const events = historyQuery.data?.events ?? [];

  const barData = useMemo(
    () => buildStoreBarData(offers, events),
    [offers, events],
  );
  const hasAnyMedian = barData.some((d) => d.median30dPen != null);

  const {
    points: rawPoints,
    activeRetailers,
    cardRetailers,
    hasCardHistory,
    lastObservedDate,
    isolatedDates,
    changedDates,
    cardPointDates,
  } = useMemo(() => buildDailyHistorySeries(events), [events]);

  const points = useMemo(
    () => slicePointsLastDays(rawPoints, timeframe === "7" ? 7 : null),
    [rawPoints, timeframe],
  );

  useEffect(() => {
    if (
      selectedRetailer !== "all" &&
      activeRetailers.length > 0 &&
      !activeRetailers.includes(selectedRetailer)
    ) {
      setSelectedRetailer("all");
    }
  }, [activeRetailers, selectedRetailer]);

  const effectiveSingleRetailer: Retailer | null =
    activeRetailers.length === 1
      ? activeRetailers[0]
      : selectedRetailer !== "all"
        ? selectedRetailer
        : null;

  const visibleList: Retailer[] = useMemo(
    () =>
      effectiveSingleRetailer ? [effectiveSingleRetailer] : activeRetailers,
    [effectiveSingleRetailer, activeRetailers],
  );

  const includeCardInDomain = showCard && hasCardHistory;
  const yDomain = useMemo(
    () => computeYDomain(points, visibleList, includeCardInDomain),
    [points, visibleList, includeCardInDomain],
  );
  const yDecimals = yDomain[1] - yDomain[0] < 10 ? 2 : 0;

  const offersByRetailer = useMemo(
    () => new Map(offers.map((o) => [o.retailer, o])),
    [offers],
  );

  const singleStats = useMemo(
    () =>
      effectiveSingleRetailer
        ? computeRetailerPeriodStats(
            points,
            effectiveSingleRetailer,
            offersByRetailer.get(effectiveSingleRetailer),
          )
        : null,
    [points, effectiveSingleRetailer, offersByRetailer],
  );

  const allStats = useMemo(
    () =>
      activeRetailers
        .map((r) =>
          computeRetailerPeriodStats(points, r, offersByRetailer.get(r)),
        )
        .filter((s): s is NonNullable<typeof s> => s !== null),
    [points, activeRetailers, offersByRetailer],
  );

  const validOfferPrices = offers
    .map((o) => o.selling_price_cents)
    .filter((c) => Number.isFinite(c) && c > 0);
  const minValidOfferCents =
    validOfferPrices.length > 0 ? Math.min(...validOfferPrices) : null;
  const suggestedAlertCents =
    minValidOfferCents != null && minValidOfferCents > 1
      ? Math.min(minValidOfferCents - 1, Math.max(1, Math.round(minValidOfferCents * 0.9)))
      : null;

  return (
    <section
      aria-label="Evolución de precios por supermercado"
      className="rounded-xl border border-slate-200 bg-white p-4 sm:p-6"
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-[#0F172A]">
            Evolución de precios por supermercado
          </h2>
          <p className="text-xs text-[#475569]">
            {view === "stock"
              ? "Seguimiento diario de precios y variación en el periodo"
              : "Comparativa por supermercado: precio normal hoy vs mediana 30d"}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1" role="group" aria-label="Tipo de gráfico">
            <Button
              size="sm"
              variant={view === "stock" ? "primary" : "secondary"}
              onClick={() => setView("stock")}
            >
              Tendencia
            </Button>
            <Button
              size="sm"
              variant={view === "bars" ? "primary" : "secondary"}
              onClick={() => setView("bars")}
            >
              Barras
            </Button>
          </div>

          {view === "stock" ? (
            <div className="flex items-center gap-1" role="group" aria-label="Rango de historial">
              {(
                [
                  ["7", "7d"],
                  ["30", "30d"],
                  ["90", "90d"],
                  ["all", "Todo"],
                ] as const
              ).map(([opt, label]) => (
                <Button
                  key={opt}
                  size="sm"
                  variant={timeframe === opt ? "primary" : "secondary"}
                  onClick={() => setTimeframe(opt)}
                >
                  {label}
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
            <div className="mb-3 flex flex-wrap items-center gap-1.5" role="group" aria-label="Seleccionar supermercado">
              {activeRetailers.length > 1 ? (
                <>
                  <button
                    type="button"
                    aria-pressed={selectedRetailer === "all"}
                    onClick={() => setSelectedRetailer("all")}
                    className={`min-h-8 rounded-full border px-3 text-xs font-semibold cursor-pointer ${
                      selectedRetailer === "all"
                        ? "border-[#0F766E] bg-[#0F766E] text-white"
                        : "border-slate-300 bg-white text-[#0F172A] hover:bg-slate-50"
                    }`}
                  >
                    Todas ({activeRetailers.length})
                  </button>
                  {activeRetailers.map((ret) => {
                    const active = selectedRetailer === ret;
                    return (
                      <button
                        key={ret}
                        type="button"
                        aria-pressed={active}
                        onClick={() => setSelectedRetailer(ret)}
                        className={`min-h-8 rounded-full border px-3 text-xs font-semibold cursor-pointer ${
                          active
                            ? "border-[#0F172A] bg-[#0F172A] text-white"
                            : "border-slate-300 bg-white text-[#0F172A] hover:bg-slate-50"
                        }`}
                      >
                        <span
                          style={{
                            color: active ? "#FFFFFF" : RETAILER_META[ret].colorHex,
                          }}
                        >
                          ●{" "}
                        </span>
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
                  className={`min-h-8 rounded-full border px-3 text-xs font-semibold cursor-pointer ${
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

          {singleStats ? (
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg bg-slate-50 px-3.5 py-2.5">
              <div className="flex flex-wrap items-center gap-2.5">
                <RetailerBadge retailer={singleStats.retailer} />
                <span className="text-2xl font-bold text-[#0F172A] tabular-nums">
                  {formatPEN(Math.round(singleStats.currentPen * 100))}
                </span>
                {singleStats.deltaPen < 0 ? (
                  <span className="rounded-md bg-[#DCFCE7] px-2 py-0.5 text-xs font-semibold text-[#15803D] tabular-nums">
                    ▼ {formatPEN(Math.round(singleStats.deltaPen * 100))} ({singleStats.deltaPct}%)
                  </span>
                ) : singleStats.deltaPen > 0 ? (
                  <span className="rounded-md bg-red-100 px-2 py-0.5 text-xs font-semibold text-[#DC2626] tabular-nums">
                    ▲ +{formatPEN(Math.round(singleStats.deltaPen * 100))} (+{singleStats.deltaPct}%)
                  </span>
                ) : (
                  <span className="rounded-md bg-slate-200 px-2 py-0.5 text-xs font-medium text-[#475569]">
                    Sin cambio en el periodo
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-4 text-xs text-[#475569] tabular-nums">
                <span>
                  Mín: <strong className="text-[#0F172A]">S/ {singleStats.minPen.toFixed(2)}</strong>
                </span>
                {singleStats.median30dPen != null ? (
                  <span>
                    Mediana 30d:{" "}
                    <strong className="text-[#0F172A]">
                      S/ {singleStats.median30dPen.toFixed(2)}
                    </strong>
                  </span>
                ) : null}
                <span>
                  Máx: <strong className="text-[#0F172A]">S/ {singleStats.maxPen.toFixed(2)}</strong>
                </span>
              </div>
            </div>
          ) : allStats.length > 0 ? (
            <div className="mb-4 flex flex-wrap gap-2">
              {allStats.map((st) => (
                <button
                  key={st.retailer}
                  type="button"
                  onClick={() => setSelectedRetailer(st.retailer)}
                  className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs hover:bg-slate-100 cursor-pointer tabular-nums"
                >
                  <span
                    className="font-bold"
                    style={{ color: RETAILER_META[st.retailer].colorHex }}
                  >
                    {RETAILER_META[st.retailer].label}
                  </span>
                  <span className="font-bold text-[#0F172A]">
                    S/ {st.currentPen.toFixed(2)}
                  </span>
                  {st.deltaPen < 0 ? (
                    <span className="font-semibold text-[#15803D]">
                      {st.deltaPct}%
                    </span>
                  ) : st.deltaPen > 0 ? (
                    <span className="font-semibold text-[#DC2626]">
                      +{st.deltaPct}%
                    </span>
                  ) : (
                    <span className="text-[#475569]">0%</span>
                  )}
                </button>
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
                <AreaChart data={points} margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
                  <defs>
                    {visibleList.map((ret) => (
                      <linearGradient
                        key={`grad-${ret}`}
                        id={`stock-grad-${ret}`}
                        x1="0"
                        y1="0"
                        x2="0"
                        y2="1"
                      >
                        <stop
                          offset="5%"
                          stopColor={RETAILER_META[ret].colorHex}
                          stopOpacity={0.2}
                        />
                        <stop
                          offset="95%"
                          stopColor={RETAILER_META[ret].colorHex}
                          stopOpacity={0.01}
                        />
                      </linearGradient>
                    ))}
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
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
                    cursor={{ stroke: "#64748B", strokeWidth: 1, strokeDasharray: "3 3" }}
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
                            const key = String(entry.dataKey);
                            if (typeof val !== "number" || key.startsWith("card_")) return null;
                            const ret = key as Retailer;
                            const cardKey = `card_${ret}` as keyof DailyHistoryPoint;
                            const cardVal = row ? row[cardKey] : null;
                            return (
                              <div key={key} className="space-y-0.5">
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
                  {singleStats?.median30dPen != null ? (
                    <ReferenceLine
                      y={singleStats.median30dPen}
                      stroke="#475569"
                      strokeDasharray="4 4"
                      label={{
                        value: `Mediana 30d: S/ ${singleStats.median30dPen.toFixed(2)}`,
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
                    const useFill = effectiveSingleRetailer !== null;
                    return (
                      <Area
                        key={ret}
                        type="linear"
                        dataKey={ret}
                        name={RETAILER_META[ret].label}
                        stroke={stroke}
                        strokeWidth={2.25}
                        fill={useFill ? `url(#stock-grad-${ret})` : "none"}
                        fillOpacity={1}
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
                            <Area
                              key={`card-${ret}`}
                              type="linear"
                              dataKey={cardKey}
                              name={`${RETAILER_META[ret].label} (Tarjeta)`}
                              stroke={stroke}
                              strokeWidth={1.75}
                              strokeDasharray="5 4"
                              fill="none"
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
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </>
      )}
      {onRequestAlert && suggestedAlertCents != null ? (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5">
          <span className="text-xs font-medium text-[#475569]">
            ¿Esperas un mejor precio?
          </span>
          <button
            type="button"
            onClick={() => onRequestAlert(suggestedAlertCents)}
            className="price-pen inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-[#5EEAD4] bg-white px-3 text-xs font-semibold text-[#0F766E] transition-colors hover:bg-[#F0FDFA] cursor-pointer"
          >
            Avísame si baja de {formatPEN(suggestedAlertCents)}
          </button>
        </div>
      ) : null}
    </section>
  );
}
