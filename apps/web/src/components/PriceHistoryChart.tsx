import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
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
  clipHistoryEvents,
  computeRetailerPeriodStats,
  computeYDomain,
  type DailyHistoryPoint,
  type StoreBarDatum,
} from "@/lib/history";

type PriceHistoryChartProps = {
  tradeItemId: string;
  dataDate: string;
  offers: OfferDetail[];
  onRequestAlert?: (suggestedCents: number) => void;
};

type TimeframeOption = "7" | "30" | "90";

function chartLegendLabel(value: string) {
  return <span className="text-xs text-[var(--ink)]">{value}</span>;
}

export default function PriceHistoryChart({
  tradeItemId,
  dataDate,
  offers,
  onRequestAlert,
}: PriceHistoryChartProps) {
  const [view, setView] = useState<"stock" | "bars">("stock");
  const [timeframe, setTimeframe] = useState<TimeframeOption>("90");
  const [selectedRetailer, setSelectedRetailer] = useState<"all" | Retailer>("all");
  const [showCard, setShowCard] = useState(true);

  const days = view === "bars" ? 30 : Number(timeframe);
  const apiDays = days === 90 ? "90" : "30";

  const historyQuery = useQuery({
    queryKey: ["product-history", tradeItemId, apiDays],
    queryFn: () => fetchProductHistory(tradeItemId, apiDays),
  });

  const historyEvents = historyQuery.data?.events;
  const events = useMemo(
    () => clipHistoryEvents(historyEvents ?? [], dataDate, days),
    [historyEvents, dataDate, days],
  );

  const barData = useMemo(
    () => buildStoreBarData(offers, events),
    [offers, events],
  );
  const hasAnyMedian = barData.some((d) => d.median30dPen != null);
  const hasAnyCardPrice = barData.some((d) => d.cardPen != null);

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

  const includeCardInDomain = showCard && hasCardHistory;
  const medianReference = singleStats?.median30dPen;
  const yDomain = useMemo(() => {
    const [min, max] = computeYDomain(points, visibleList, includeCardInDomain);
    if (medianReference == null) return [min, max];
    return [Math.min(min, medianReference - 0.1), Math.max(max, medianReference + 0.1)];
  }, [points, visibleList, includeCardInDomain, medianReference]);
  const yDecimals = yDomain[1] - yDomain[0] < 10 ? 2 : 0;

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
                accessibilityLayer
                data={barData}
                margin={{ top: 22, right: 16, left: 0, bottom: 8 }}
              >
                <CartesianGrid strokeDasharray="2 3" stroke="var(--hairline)" vertical={false} />
                <XAxis
                  dataKey="label"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fontSize: 11, fill: "var(--ink-muted)" }}
                />
                <YAxis
                  tickFormatter={(v: number) => `S/ ${v.toFixed(0)}`}
                  axisLine={false}
                  tickLine={false}
                  tick={{ fontSize: 11, fill: "var(--ink-muted)" }}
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
                        {d.minPen != null && d.maxPen != null ? (
                          <p className="text-[var(--ink-muted)]">
                            Rango 30d: S/ {d.minPen.toFixed(2)} – S/ {d.maxPen.toFixed(2)}
                          </p>
                        ) : null}
                      </div>
                    );
                  }}
                />
                <Legend iconType="circle" iconSize={6} formatter={chartLegendLabel} />
                <Bar dataKey="todayPen" name="Precio hoy" fill="var(--ink)" radius={[2, 2, 0, 0]} maxBarSize={56}>
                  {barData.map((entry) => (
                    <Cell key={entry.retailer} fill={entry.colorHex} />
                  ))}
                </Bar>
                {hasAnyMedian ? (
                  <Bar
                    dataKey="median30dPen"
                    name="Mediana 30d"
                    fill="var(--ink-faint)"
                    radius={[2, 2, 0, 0]}
                    maxBarSize={56}
                  />
                ) : null}
                {hasAnyCardPrice ? (
                  <Bar
                    dataKey="cardPen"
                    name="Precio tarjeta"
                    fill="var(--ink-muted)"
                    radius={[2, 2, 0, 0]}
                    maxBarSize={56}
                  />
                ) : null}
              </BarChart>
            </ResponsiveContainer>
            <table className="sr-only">
              <caption>Comparativa de precios por supermercado</caption>
              <thead>
                <tr>
                  <th scope="col">Supermercado</th>
                  <th scope="col">Precio hoy</th>
                  {hasAnyMedian ? <th scope="col">Mediana 30d</th> : null}
                  {hasAnyCardPrice ? <th scope="col">Precio tarjeta</th> : null}
                </tr>
              </thead>
              <tbody>
                {barData.map((store) => (
                  <tr key={store.retailer}>
                    <th scope="row">{store.label}</th>
                    <td>{formatPEN(Math.round(store.todayPen * 100))}</td>
                    {hasAnyMedian ? <td>{store.median30dPen == null ? "Sin datos" : formatPEN(Math.round(store.median30dPen * 100))}</td> : null}
                    {hasAnyCardPrice ? <td>{store.cardPen == null ? "Sin datos" : formatPEN(Math.round(store.cardPen * 100))}</td> : null}
                  </tr>
                ))}
              </tbody>
            </table>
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
            <div role="status" className="relative flex h-72 items-center justify-center text-sm text-[var(--ink)]">
              <div className="absolute inset-0 motion-safe:animate-pulse bg-[var(--surface-subtle)]" aria-hidden="true" />
              <span className="relative">Cargando historial…</span>
            </div>
          ) : historyQuery.isError ? (
            <div className="flex h-48 flex-wrap items-center justify-center gap-3 text-sm text-[var(--ink-muted)]">
              <span>No pudimos cargar el historial.</span>
              <button type="button" onClick={() => void historyQuery.refetch()} className="min-h-11 cursor-pointer font-medium text-[var(--ink)] underline underline-offset-4">Reintentar</button>
            </div>
          ) : points.length === 0 ? (
            <div className="flex h-48 items-center justify-center text-sm text-[var(--ink-muted)]">
              No hay eventos históricos registrados para este rango.
            </div>
          ) : (
            <div className="h-72 w-full min-w-0">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart accessibilityLayer data={points} margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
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
                  <CartesianGrid strokeDasharray="2 3" stroke="var(--hairline)" vertical={false} />
                  <XAxis
                    dataKey="dt"
                    padding={{ left: 16, right: 24 }}
                    tickFormatter={(v: string) => formatDateShort(v).slice(0, 6)}
                    axisLine={false}
                    tickLine={false}
                    tick={{ fontSize: 11, fill: "var(--ink-muted)" }}
                    minTickGap={24}
                  />
                  <YAxis
                    tickFormatter={(v: number) => `S/ ${v.toFixed(yDecimals)}`}
                    axisLine={false}
                    tickLine={false}
                    tick={{ fontSize: 11, fill: "var(--ink-muted)" }}
                    width={64}
                    domain={yDomain}
                  />
                  <Tooltip
                    cursor={{ stroke: "var(--ink-faint)", strokeWidth: 1, strokeDasharray: "3 3" }}
                    wrapperStyle={{ pointerEvents: "none" }}
                    content={({ active, payload, label }) => {
                      if (!active || !payload || payload.length === 0) return null;
                      const row = payload[0]?.payload as DailyHistoryPoint | undefined;
                      return (
                        <div className="rounded-md border border-[var(--hairline-strong)] bg-[var(--surface-elevated)] px-3 py-2 text-xs shadow-sm price-num tabular-nums">
                          <p className="mb-1 font-semibold text-[var(--ink)]">
                            {formatDateShort(String(label))}
                          </p>
                          {row ? visibleList.map((ret) => {
                            const val = row[ret];
                            const cardVal = row[`card_${ret}`];
                            if (val == null && (!showCard || cardVal == null)) return null;
                            const { dotClass, label: retailerLabel } = RETAILER_META[ret];
                            return (
                              <div key={ret} className="space-y-0.5">
                                <p className="flex items-center justify-between gap-3 text-[var(--ink)]">
                                  <span className="inline-flex items-center gap-1.5 font-medium">
                                    <span className={`size-1.5 shrink-0 rounded-full ${dotClass}`} aria-hidden="true" />
                                    {retailerLabel}
                                  </span>
                                  {val != null ? <span className="font-semibold">{formatPEN(Math.round(val * 100))}</span> : null}
                                </p>
                                {showCard && cardVal != null ? (
                                  <p className="text-right text-[11px] text-[var(--ink-muted)]">
                                    Tarjeta: {formatPEN(Math.round(cardVal * 100))}
                                  </p>
                                ) : null}
                              </div>
                            );
                          }) : null}
                        </div>
                      );
                    }}
                  />
                  <Legend iconType="circle" iconSize={6} formatter={chartLegendLabel} />
                  {singleStats?.median30dPen != null ? (
                    <ReferenceLine
                      y={singleStats.median30dPen}
                      stroke="var(--ink-muted)"
                      strokeDasharray="4 4"
                      label={{
                        value: `Mediana 30d: S/ ${singleStats.median30dPen.toFixed(2)}`,
                        position: "insideTopRight",
                        fill: "var(--ink-muted)",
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
                                stroke="var(--canvas)"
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
                                    fill="var(--canvas)"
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
