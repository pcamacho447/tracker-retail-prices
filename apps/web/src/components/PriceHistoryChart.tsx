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
      className="space-y-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-[var(--ink)]">
            Evolución de precios por supermercado
          </h2>
          <p className="text-xs text-[var(--ink-muted)]">
            {view === "stock"
              ? "Seguimiento diario de precios y variación en el periodo"
              : "Comparativa por supermercado: precio normal hoy vs mediana 30d"}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-4">
          <div className="flex items-center gap-2 border-b border-[var(--hairline)]" role="group" aria-label="Tipo de gráfico">
            <button
              type="button"
              aria-pressed={view === "stock"}
              onClick={() => setView("stock")}
              className={`min-h-8 px-1.5 py-1 text-xs transition-colors cursor-pointer ${
                view === "stock"
                  ? "border-b-2 border-[var(--ink)] font-semibold text-[var(--ink)]"
                  : "border-b-2 border-transparent text-[var(--ink-muted)] hover:text-[var(--ink)]"
              }`}
            >
              Tendencia
            </button>
            <button
              type="button"
              aria-pressed={view === "bars"}
              onClick={() => setView("bars")}
              className={`min-h-8 px-1.5 py-1 text-xs transition-colors cursor-pointer ${
                view === "bars"
                  ? "border-b-2 border-[var(--ink)] font-semibold text-[var(--ink)]"
                  : "border-b-2 border-transparent text-[var(--ink-muted)] hover:text-[var(--ink)]"
              }`}
            >
              Barras
            </button>
          </div>

          {view === "stock" ? (
            <div className="flex items-center gap-2 border-b border-[var(--hairline)]" role="group" aria-label="Rango de historial">
              {(
                [
                  ["7", "7d"],
                  ["30", "30d"],
                  ["90", "90d"],
                  ["all", "Todo"],
                ] as const
              ).map(([opt, label]) => (
                <button
                  key={opt}
                  type="button"
                  aria-pressed={timeframe === opt}
                  onClick={() => setTimeframe(opt)}
                  className={`price-num tabular-nums min-h-8 px-1.5 py-1 text-xs transition-colors cursor-pointer ${
                    timeframe === opt
                      ? "border-b-2 border-[var(--ink)] font-semibold text-[var(--ink)]"
                      : "border-b-2 border-transparent text-[var(--ink-muted)] hover:text-[var(--ink)]"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          ) : null}
        </div>
      </div>

      {view === "bars" ? (
        barData.length === 0 ? (
          <div className="flex h-48 items-center justify-center text-sm text-[var(--ink-muted)]">
            No hay ofertas disponibles para graficar.
          </div>
        ) : (
          <div className="h-72 w-full min-w-0">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={barData}
                margin={{ top: 22, right: 16, left: 0, bottom: 8 }}
              >
                <CartesianGrid strokeDasharray="2 3" stroke="rgba(20, 20, 19, 0.08)" vertical={false} />
                <XAxis
                  dataKey="label"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fontSize: 11, fill: "#6B6A65" }}
                />
                <YAxis
                  tickFormatter={(v: number) => `S/ ${v.toFixed(0)}`}
                  axisLine={false}
                  tickLine={false}
                  tick={{ fontSize: 11, fill: "#6B6A65" }}
                  width={56}
                />
                <Tooltip
                  wrapperStyle={{ pointerEvents: "none" }}
                  content={({ active, payload }) => {
                    if (!active || !payload || payload.length === 0) return null;
                    const d = payload[0]?.payload as StoreBarDatum | undefined;
                    if (!d) return null;
                    return (
                      <div className="rounded-md border border-[var(--hairline-strong)] bg-[var(--surface-elevated)] px-3 py-2 text-xs shadow-sm space-y-1 price-num tabular-nums">
                        <p className="flex items-center gap-1.5 font-semibold text-[var(--ink)]">
                          <span
                            className="h-1.5 w-1.5 rounded-full shrink-0"
                            style={{ backgroundColor: d.colorHex }}
                            aria-hidden="true"
                          />
                          {d.label}
                        </p>
                        <p className="text-[var(--ink)]">
                          Precio hoy: <span className="font-semibold">S/ {d.todayPen.toFixed(2)}</span>
                        </p>
                        {d.median30dPen != null ? (
                          <p className="text-[var(--ink-muted)]">
                            Mediana 30d: <span className="font-semibold">S/ {d.median30dPen.toFixed(2)}</span>
                          </p>
                        ) : null}
                        {d.cardPen != null ? (
                          <p className="text-[var(--ink-muted)]">
                            Tarjeta: <span className="font-semibold">S/ {d.cardPen.toFixed(2)}</span>
                          </p>
                        ) : null}
                        <p className="text-[var(--ink-muted)]">
                          Rango: S/ {d.minPen.toFixed(2)} – S/ {d.maxPen.toFixed(2)}
                        </p>
                      </div>
                    );
                  }}
                />
                <Legend iconType="circle" iconSize={6} />
                <Bar dataKey="todayPen" name="Precio hoy" radius={[2, 2, 0, 0]} maxBarSize={56}>
                  {barData.map((entry) => (
                    <Cell key={entry.retailer} fill={entry.colorHex} />
                  ))}
                  <LabelList
                    dataKey="todayPen"
                    position="top"
                    formatter={(v: number) => `S/ ${v.toFixed(2)}`}
                    style={{ fill: "#141413", fontSize: 11, fontWeight: 600 }}
                  />
                </Bar>
                {hasAnyMedian ? (
                  <Bar
                    dataKey="median30dPen"
                    name="Mediana 30d"
                    fill="#9C9A92"
                    radius={[2, 2, 0, 0]}
                    maxBarSize={56}
                  >
                    <LabelList
                      dataKey="median30dPen"
                      position="top"
                      formatter={(v: number) =>
                        typeof v === "number" ? `S/ ${v.toFixed(2)}` : ""
                      }
                      style={{ fill: "#6B6A65", fontSize: 11 }}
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
            <div className="flex flex-wrap items-center gap-3 border-b border-[var(--hairline)]" role="group" aria-label="Seleccionar supermercado">
              {activeRetailers.length > 1 ? (
                <>
                  <button
                    type="button"
                    aria-pressed={selectedRetailer === "all"}
                    onClick={() => setSelectedRetailer("all")}
                    className={`price-num tabular-nums min-h-8 inline-flex items-center px-1 py-1 text-xs transition-colors cursor-pointer ${
                      selectedRetailer === "all"
                        ? "border-b-2 border-[var(--ink)] font-semibold text-[var(--ink)]"
                        : "border-b-2 border-transparent text-[var(--ink-muted)] hover:text-[var(--ink)]"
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
                        className={`min-h-8 inline-flex items-center gap-1.5 px-1 py-1 text-xs transition-colors cursor-pointer ${
                          active
                            ? "border-b-2 border-[var(--ink)] font-semibold text-[var(--ink)]"
                            : "border-b-2 border-transparent text-[var(--ink-muted)] hover:text-[var(--ink)]"
                        }`}
                      >
                        <span
                          className={`h-1.5 w-1.5 rounded-full shrink-0 ${RETAILER_META[ret].dotClass}`}
                          aria-hidden="true"
                        />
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
                  className={`min-h-8 inline-flex items-center px-1 py-1 text-xs transition-colors cursor-pointer ${
                    showCard
                      ? "border-b-2 border-[var(--ink)] font-semibold text-[var(--ink)]"
                      : "border-b-2 border-transparent text-[var(--ink-muted)] hover:text-[var(--ink)]"
                  }`}
                >
                  Precio tarjeta
                </button>
              ) : null}
            </div>
          ) : null}

          {singleStats ? (
            <div className="flex flex-wrap items-baseline justify-between gap-3 border-b border-[var(--hairline)] pb-3">
              <div className="flex flex-wrap items-baseline gap-2.5">
                <span className="inline-flex items-center gap-1.5 text-sm font-medium text-[var(--ink)]">
                  <span
                    className={`h-1.5 w-1.5 rounded-full shrink-0 ${RETAILER_META[singleStats.retailer].dotClass}`}
                    aria-hidden="true"
                  />
                  {RETAILER_META[singleStats.retailer].label}
                </span>
                <span className="text-2xl font-bold text-[var(--ink)] price-num tabular-nums">
                  {formatPEN(Math.round(singleStats.currentPen * 100))}
                </span>
                {singleStats.deltaPen < 0 ? (
                  <span className="text-xs font-semibold text-[var(--good)] price-num tabular-nums">
                    ▼ {formatPEN(Math.round(singleStats.deltaPen * 100))} ({singleStats.deltaPct}%)
                  </span>
                ) : singleStats.deltaPen > 0 ? (
                  <span className="text-xs font-semibold text-[var(--bad)] price-num tabular-nums">
                    ▲ +{formatPEN(Math.round(singleStats.deltaPen * 100))} (+{singleStats.deltaPct}%)
                  </span>
                ) : (
                  <span className="text-xs font-medium text-[var(--ink-muted)]">
                    Sin cambio en el periodo
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-4 text-xs text-[var(--ink-muted)] price-num tabular-nums">
                <span>
                  Mín: <strong className="font-semibold text-[var(--ink)]">S/ {singleStats.minPen.toFixed(2)}</strong>
                </span>
                {singleStats.median30dPen != null ? (
                  <span>
                    Mediana 30d:{" "}
                    <strong className="font-semibold text-[var(--ink)]">
                      S/ {singleStats.median30dPen.toFixed(2)}
                    </strong>
                  </span>
                ) : null}
                <span>
                  Máx: <strong className="font-semibold text-[var(--ink)]">S/ {singleStats.maxPen.toFixed(2)}</strong>
                </span>
              </div>
            </div>
          ) : allStats.length > 0 ? (
            <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-[var(--hairline)] pb-3">
              {allStats.map((st) => (
                <button
                  key={st.retailer}
                  type="button"
                  onClick={() => setSelectedRetailer(st.retailer)}
                  className="inline-flex items-center gap-1.5 text-xs hover:text-[var(--ink)] cursor-pointer price-num tabular-nums"
                >
                  <span
                    className={`h-1.5 w-1.5 rounded-full shrink-0 ${RETAILER_META[st.retailer].dotClass}`}
                    aria-hidden="true"
                  />
                  <span className="font-medium text-[var(--ink)]">
                    {RETAILER_META[st.retailer].label}
                  </span>
                  <span className="font-semibold text-[var(--ink)]">
                    S/ {st.currentPen.toFixed(2)}
                  </span>
                  {st.deltaPen < 0 ? (
                    <span className="font-semibold text-[var(--good)]">
                      {st.deltaPct}%
                    </span>
                  ) : st.deltaPen > 0 ? (
                    <span className="font-semibold text-[var(--bad)]">
                      +{st.deltaPct}%
                    </span>
                  ) : (
                    <span className="text-[var(--ink-muted)]">0%</span>
                  )}
                </button>
              ))}
            </div>
          ) : null}

          {historyQuery.isLoading ? (
            <div className="flex h-72 items-center justify-center text-sm text-[var(--ink-muted)]">
              Cargando historial...
            </div>
          ) : points.length === 0 ? (
            <div className="flex h-48 items-center justify-center text-sm text-[var(--ink-muted)]">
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
                  <CartesianGrid strokeDasharray="2 3" stroke="rgba(20, 20, 19, 0.08)" vertical={false} />
                  <XAxis
                    dataKey="dt"
                    padding={{ left: 16, right: 24 }}
                    tickFormatter={(v: string) => formatDateShort(v).slice(0, 6)}
                    axisLine={false}
                    tickLine={false}
                    tick={{ fontSize: 11, fill: "#6B6A65" }}
                    minTickGap={24}
                  />
                  <YAxis
                    tickFormatter={(v: number) => `S/ ${v.toFixed(yDecimals)}`}
                    axisLine={false}
                    tickLine={false}
                    tick={{ fontSize: 11, fill: "#6B6A65" }}
                    width={64}
                    domain={yDomain}
                  />
                  <Tooltip
                    cursor={{ stroke: "#9C9A92", strokeWidth: 1, strokeDasharray: "3 3" }}
                    wrapperStyle={{ pointerEvents: "none" }}
                    content={({ active, payload, label }) => {
                      if (!active || !payload || payload.length === 0) return null;
                      const row = payload[0]?.payload as DailyHistoryPoint | undefined;
                      return (
                        <div className="rounded-md border border-[var(--hairline-strong)] bg-[var(--surface-elevated)] px-3 py-2 text-xs shadow-sm price-num tabular-nums">
                          <p className="mb-1 font-semibold text-[var(--ink)]">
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
                                <p className="flex items-center justify-between gap-3">
                                  <span style={{ color: entry.color }} className="font-medium">
                                    {entry.name}
                                  </span>
                                  <span className="font-semibold text-[var(--ink)]">
                                    {formatPEN(Math.round(val * 100))}
                                  </span>
                                </p>
                                {typeof cardVal === "number" ? (
                                  <p className="text-right text-[11px] text-[var(--ink-muted)]">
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
                  <Legend iconType="circle" iconSize={6} />
                  {singleStats?.median30dPen != null ? (
                    <ReferenceLine
                      y={singleStats.median30dPen}
                      stroke="#6B6A65"
                      strokeDasharray="4 4"
                      label={{
                        value: `Mediana 30d: S/ ${singleStats.median30dPen.toFixed(2)}`,
                        position: "insideTopRight",
                        fill: "#6B6A65",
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
                                stroke="#FAF9F6"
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
                                    fill="#FAF9F6"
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
        <div className="border-t border-[var(--hairline)] pt-3 flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-medium text-[var(--ink-muted)]">
            ¿Esperas un mejor precio?
          </span>
          <button
            type="button"
            onClick={() => onRequestAlert(suggestedAlertCents)}
            className="price-num tabular-nums inline-flex min-h-10 items-center gap-1.5 rounded-md border border-[var(--hairline-strong)] bg-transparent px-3 text-xs font-semibold text-[var(--ink)] transition-colors hover:bg-[var(--surface-subtle)] cursor-pointer"
          >
            Avísame si baja de {formatPEN(suggestedAlertCents)}
          </button>
        </div>
      ) : null}
    </section>
  );
}
