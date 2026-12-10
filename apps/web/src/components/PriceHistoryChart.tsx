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
      className="border-t border-neutral-200/70 pt-10"
    >
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold tracking-tight text-[#111827]">
            Evolución de precios por supermercado
          </h2>
          <p className="mt-0.5 text-xs text-[#6B7280]">
            {view === "stock"
              ? "Seguimiento diario de precios y variación en el periodo"
              : "Comparativa por supermercado: precio normal hoy vs mediana 30d"}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div
            className="inline-flex items-center gap-0.5 rounded-lg bg-[#F6F6F4] p-0.5"
            role="group"
            aria-label="Tipo de gráfico"
          >
            <Button
              size="sm"
              variant="ghost"
              className={
                view === "stock"
                  ? "min-h-8 bg-white text-[#111827] shadow-2xs hover:bg-white"
                  : "min-h-8 text-[#6B7280] hover:bg-transparent hover:text-[#111827]"
              }
              onClick={() => setView("stock")}
            >
              Tendencia
            </Button>
            <Button
              size="sm"
              variant="ghost"
              className={
                view === "bars"
                  ? "min-h-8 bg-white text-[#111827] shadow-2xs hover:bg-white"
                  : "min-h-8 text-[#6B7280] hover:bg-transparent hover:text-[#111827]"
              }
              onClick={() => setView("bars")}
            >
              Barras
            </Button>
          </div>

          {view === "stock" ? (
            <div
              className="inline-flex items-center gap-0.5 rounded-lg bg-[#F6F6F4] p-0.5"
              role="group"
              aria-label="Rango de historial"
            >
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
                  variant="ghost"
                  className={
                    timeframe === opt
                      ? "min-h-8 bg-white text-[#111827] shadow-2xs hover:bg-white"
                      : "min-h-8 text-[#6B7280] hover:bg-transparent hover:text-[#111827]"
                  }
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
          <div className="flex h-48 items-center justify-center text-sm text-[#6B7280]">
            No hay ofertas disponibles para graficar.
          </div>
        ) : (
          <div className="h-72 w-full min-w-0">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={barData}
                margin={{ top: 22, right: 16, left: 0, bottom: 8 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#F3F4F6" vertical={false} />
                <XAxis
                  dataKey="label"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fontSize: 12, fill: "#111827", fontWeight: 500 }}
                />
                <YAxis
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(v: number) => `S/ ${v.toFixed(0)}`}
                  tick={{ fontSize: 11, fill: "#6B7280" }}
                  width={56}
                />
                <Tooltip
                  wrapperStyle={{ pointerEvents: "none" }}
                  content={({ active, payload }) => {
                    if (!active || !payload || payload.length === 0) return null;
                    const d = payload[0]?.payload as StoreBarDatum | undefined;
                    if (!d) return null;
                    return (
                      <div className="rounded-xl border border-neutral-200/80 bg-white/95 p-3 text-xs shadow-sm space-y-1 tabular-nums">
                        <p className="font-semibold" style={{ color: d.colorHex }}>
                          {d.label}
                        </p>
                        <p className="text-[#111827]">
                          Precio hoy: <span className="font-semibold">S/ {d.todayPen.toFixed(2)}</span>
                        </p>
                        {d.median30dPen != null ? (
                          <p className="text-[#6B7280]">
                            Mediana 30d: <span className="font-medium text-[#111827]">S/ {d.median30dPen.toFixed(2)}</span>
                          </p>
                        ) : null}
                        {d.cardPen != null ? (
                          <p className="text-[#065F46]">
                            Tarjeta: <span className="font-semibold">S/ {d.cardPen.toFixed(2)}</span>
                          </p>
                        ) : null}
                        <p className="text-[#6B7280]">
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
                    style={{ fill: "#111827", fontSize: 11, fontWeight: 500 }}
                  />
                </Bar>
                {hasAnyMedian ? (
                  <Bar
                    dataKey="median30dPen"
                    name="Mediana 30d"
                    fill="#D1D5DB"
                    radius={[6, 6, 0, 0]}
                    maxBarSize={56}
                  >
                    <LabelList
                      dataKey="median30dPen"
                      position="top"
                      formatter={(v: number) =>
                        typeof v === "number" ? `S/ ${v.toFixed(2)}` : ""
                      }
                      style={{ fill: "#6B7280", fontSize: 11 }}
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
            <div className="mb-4 flex flex-wrap items-center gap-1.5" role="group" aria-label="Seleccionar supermercado">
              {activeRetailers.length > 1 ? (
                <>
                  <button
                    type="button"
                    aria-pressed={selectedRetailer === "all"}
                    onClick={() => setSelectedRetailer("all")}
                    className={`min-h-8 rounded-full px-3 text-xs font-medium transition-colors cursor-pointer ${
                      selectedRetailer === "all"
                        ? "bg-[#111111] text-white"
                        : "bg-[#F6F6F4] text-[#111827] hover:bg-neutral-200/70"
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
                        className={`min-h-8 rounded-full px-3 text-xs font-medium transition-colors cursor-pointer ${
                          active
                            ? "bg-[#111111] text-white"
                            : "bg-[#F6F6F4] text-[#111827] hover:bg-neutral-200/70"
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
                  className={`min-h-8 rounded-full px-3 text-xs font-medium transition-colors cursor-pointer ${
                    showCard
                      ? "bg-emerald-50 text-[#065F46]"
                      : "bg-[#F6F6F4] text-[#6B7280] hover:text-[#111827]"
                  }`}
                >
                  Precio tarjeta
                </button>
              ) : null}
            </div>
          ) : null}

          {singleStats ? (
            <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-[#F6F6F4] px-4 py-3">
              <div className="flex flex-wrap items-center gap-3">
                <RetailerBadge retailer={singleStats.retailer} />
                <span className="text-2xl font-semibold tracking-tight text-[#111827] tabular-nums">
                  {formatPEN(Math.round(singleStats.currentPen * 100))}
                </span>
                {singleStats.deltaPen < 0 ? (
                  <span className="text-xs font-medium text-[#065F46] tabular-nums">
                    ▼ {formatPEN(Math.round(singleStats.deltaPen * 100))} ({singleStats.deltaPct}%)
                  </span>
                ) : singleStats.deltaPen > 0 ? (
                  <span className="text-xs font-medium text-rose-700 tabular-nums">
                    ▲ +{formatPEN(Math.round(singleStats.deltaPen * 100))} (+{singleStats.deltaPct}%)
                  </span>
                ) : (
                  <span className="text-xs font-medium text-[#6B7280]">
                    Sin cambio en el periodo
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-4 text-xs text-[#6B7280] tabular-nums">
                <span>
                  Mín: <strong className="font-semibold text-[#111827]">S/ {singleStats.minPen.toFixed(2)}</strong>
                </span>
                {singleStats.median30dPen != null ? (
                  <span>
                    Mediana 30d:{" "}
                    <strong className="font-semibold text-[#111827]">
                      S/ {singleStats.median30dPen.toFixed(2)}
                    </strong>
                  </span>
                ) : null}
                <span>
                  Máx: <strong className="font-semibold text-[#111827]">S/ {singleStats.maxPen.toFixed(2)}</strong>
                </span>
              </div>
            </div>
          ) : allStats.length > 0 ? (
            <div className="mb-5 flex flex-wrap gap-2">
              {allStats.map((st) => (
                <button
                  key={st.retailer}
                  type="button"
                  onClick={() => setSelectedRetailer(st.retailer)}
                  className="flex items-center gap-2 rounded-xl bg-[#F6F6F4] px-3 py-1.5 text-xs transition-colors hover:bg-neutral-200/70 cursor-pointer tabular-nums"
                >
                  <span
                    className="inline-block h-1.5 w-1.5 rounded-full"
                    style={{ backgroundColor: RETAILER_META[st.retailer].colorHex }}
                    aria-hidden="true"
                  />
                  <span className="font-medium text-[#111827]">
                    {RETAILER_META[st.retailer].label}
                  </span>
                  <span className="font-semibold text-[#111827]">
                    S/ {st.currentPen.toFixed(2)}
                  </span>
                  {st.deltaPen < 0 ? (
                    <span className="font-medium text-[#065F46]">
                      {st.deltaPct}%
                    </span>
                  ) : st.deltaPen > 0 ? (
                    <span className="font-medium text-rose-700">
                      +{st.deltaPct}%
                    </span>
                  ) : (
                    <span className="text-[#6B7280]">0%</span>
                  )}
                </button>
              ))}
            </div>
          ) : null}

          {historyQuery.isLoading ? (
            <div className="flex h-72 items-center justify-center text-sm text-[#6B7280]">
              Cargando historial...
            </div>
          ) : points.length === 0 ? (
            <div className="flex h-48 items-center justify-center text-sm text-[#6B7280]">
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
                          stopOpacity={0.16}
                        />
                        <stop
                          offset="95%"
                          stopColor={RETAILER_META[ret].colorHex}
                          stopOpacity={0.01}
                        />
                      </linearGradient>
                    ))}
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#F3F4F6" vertical={false} />
                  <XAxis
                    dataKey="dt"
                    axisLine={false}
                    tickLine={false}
                    padding={{ left: 16, right: 24 }}
                    tickFormatter={(v: string) => formatDateShort(v).slice(0, 6)}
                    tick={{ fontSize: 11, fill: "#6B7280" }}
                    minTickGap={24}
                  />
                  <YAxis
                    axisLine={false}
                    tickLine={false}
                    tickFormatter={(v: number) => `S/ ${v.toFixed(yDecimals)}`}
                    tick={{ fontSize: 11, fill: "#6B7280" }}
                    width={64}
                    domain={yDomain}
                  />
                  <Tooltip
                    cursor={{ stroke: "#9CA3AF", strokeWidth: 1, strokeDasharray: "3 3" }}
                    wrapperStyle={{ pointerEvents: "none" }}
                    content={({ active, payload, label }) => {
                      if (!active || !payload || payload.length === 0) return null;
                      const row = payload[0]?.payload as DailyHistoryPoint | undefined;
                      return (
                        <div className="rounded-xl border border-neutral-200/80 bg-white/95 p-3 text-xs shadow-sm">
                          <p className="mb-1 font-semibold text-[#111827]">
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
                                  <span className="font-semibold text-[#111827]">
                                    {formatPEN(Math.round(val * 100))}
                                  </span>
                                </p>
                                {typeof cardVal === "number" ? (
                                  <p className="text-right text-[11px] text-[#065F46] tabular-nums">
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
                      stroke="#6B7280"
                      strokeDasharray="4 4"
                      label={{
                        value: `Mediana 30d: S/ ${singleStats.median30dPen.toFixed(2)}`,
                        position: "insideTopRight",
                        fill: "#6B7280",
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
        <div className="mt-6 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-[#F6F6F4] px-4 py-3">
          <span className="text-xs font-medium text-[#4B5563]">
            ¿Esperas un mejor precio?
          </span>
          <button
            type="button"
            onClick={() => onRequestAlert(suggestedAlertCents)}
            className="price-pen inline-flex min-h-10 items-center gap-1.5 rounded-lg bg-white px-3.5 text-xs font-medium text-[#111827] shadow-2xs transition-colors hover:bg-neutral-50 cursor-pointer"
          >
            Avísame si baja de {formatPEN(suggestedAlertCents)}
          </button>
        </div>
      ) : null}
    </section>
  );
}
