import type { OfferDetail, PriceChangeEvent, Retailer } from "@/api/client";
import { ALL_RETAILERS, RETAILER_META } from "@/lib/format";

export type DailyHistoryPoint = {
  dt: string;
  plazavea: number | null;
  metro: number | null;
  wong: number | null;
  tottus: number | null;
  card_plazavea: number | null;
  card_metro: number | null;
  card_wong: number | null;
  card_tottus: number | null;
};

export type DailyHistorySeries = {
  points: DailyHistoryPoint[];
  activeRetailers: Retailer[];
  cardRetailers: Retailer[];
  hasCardHistory: boolean;
  lastObservedDate: Partial<Record<Retailer, string>>;
  isolatedDates: Record<Retailer, Set<string>>;
  changedDates: Record<Retailer, Set<string>>;
  cardPointDates: Record<Retailer, Set<string>>;
};

export type StoreBarDatum = {
  retailer: Retailer;
  label: string;
  colorHex: string;
  todayPen: number;
  median30dPen: number | null;
  cardPen: number | null;
  minPen: number | null;
  maxPen: number | null;
};

function addDaysIso(iso: string, delta: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + delta));
  return dt.toISOString().slice(0, 10);
}

export function clipHistoryEvents(
  events: PriceChangeEvent[],
  endDate: string,
  days: number,
): PriceChangeEvent[] {
  const startDate = addDaysIso(endDate, 1 - days);
  return events.flatMap((event) => {
    if (event.valid_to < startDate || event.valid_from > endDate) return [];
    return [{
      ...event,
      valid_from: event.valid_from < startDate ? startDate : event.valid_from,
      valid_to: event.valid_to > endDate ? endDate : event.valid_to,
    }];
  });
}

export function buildDailyHistorySeries(
  events: PriceChangeEvent[],
): DailyHistorySeries {
  const isolatedDates: Record<Retailer, Set<string>> = {
    plazavea: new Set(),
    metro: new Set(),
    wong: new Set(),
    tottus: new Set(),
  };
  const changedDates: Record<Retailer, Set<string>> = {
    plazavea: new Set(),
    metro: new Set(),
    wong: new Set(),
    tottus: new Set(),
  };
  const cardPointDates: Record<Retailer, Set<string>> = {
    plazavea: new Set(),
    metro: new Set(),
    wong: new Set(),
    tottus: new Set(),
  };

  if (events.length === 0) {
    return {
      points: [],
      activeRetailers: [],
      cardRetailers: [],
      hasCardHistory: false,
      lastObservedDate: {},
      isolatedDates,
      changedDates,
      cardPointDates,
    };
  }

  let minDt = events[0].valid_from;
  let maxDt = events[0].valid_to;
  const present = new Set<Retailer>();
  const cardPresent = new Set<Retailer>();

  for (const ev of events) {
    present.add(ev.retailer);
    if (ev.card_price_cents != null) {
      cardPresent.add(ev.retailer);
    }
    if (ev.valid_from < minDt) minDt = ev.valid_from;
    if (ev.valid_to > maxDt) maxDt = ev.valid_to;
  }

  const pointMap = new Map<string, DailyHistoryPoint>();
  for (let curr = minDt; curr <= maxDt; curr = addDaysIso(curr, 1)) {
    pointMap.set(curr, {
      dt: curr,
      plazavea: null,
      metro: null,
      wong: null,
      tottus: null,
      card_plazavea: null,
      card_metro: null,
      card_wong: null,
      card_tottus: null,
    });
  }

  const lastObservedDate: Partial<Record<Retailer, string>> = {};
  for (const ev of events) {
    const spPen = Number((ev.selling_price_cents / 100).toFixed(2));
    const cpPen =
      ev.card_price_cents != null
        ? Number((ev.card_price_cents / 100).toFixed(2))
        : null;
    const cardKey = `card_${ev.retailer}` as keyof DailyHistoryPoint;
    for (let curr = ev.valid_from; curr <= ev.valid_to; curr = addDaysIso(curr, 1)) {
      const pt = pointMap.get(curr);
      if (pt) {
        (pt[ev.retailer] as number | null) = spPen;
        (pt[cardKey] as number | null) = cpPen;
      }
    }
    const prevLast = lastObservedDate[ev.retailer];
    if (!prevLast || ev.valid_to > prevLast) {
      lastObservedDate[ev.retailer] = ev.valid_to;
    }
  }

  const points = Array.from(pointMap.values());
  const activeRetailers = ALL_RETAILERS.filter((r) => present.has(r));
  const cardRetailers = ALL_RETAILERS.filter((r) => cardPresent.has(r));

  for (const ret of activeRetailers) {
    const cardKey = `card_${ret}` as keyof DailyHistoryPoint;
    let lastCardDt: string | null = null;
    for (let i = 0; i < points.length; i += 1) {
      const currVal = points[i][ret];
      if (currVal != null) {
        const prevVal = i > 0 ? points[i - 1][ret] : null;
        const nextVal = i + 1 < points.length ? points[i + 1][ret] : null;
        if (prevVal == null && nextVal == null) {
          isolatedDates[ret].add(points[i].dt);
        }
        if (i > 0 && prevVal != null && currVal !== prevVal) {
          changedDates[ret].add(points[i].dt);
        }
      }

      const currCard = points[i][cardKey];
      if (typeof currCard === "number") {
        lastCardDt = points[i].dt;
        const prevCard = i > 0 ? points[i - 1][cardKey] : null;
        const nextCard = i + 1 < points.length ? points[i + 1][cardKey] : null;
        if (
          (prevCard == null && nextCard == null) ||
          (typeof prevCard === "number" && currCard !== prevCard)
        ) {
          cardPointDates[ret].add(points[i].dt);
        }
      }
    }
    if (lastCardDt) {
      cardPointDates[ret].add(lastCardDt);
    }
  }

  return {
    points,
    activeRetailers,
    cardRetailers,
    hasCardHistory: cardRetailers.length > 0,
    lastObservedDate,
    isolatedDates,
    changedDates,
    cardPointDates,
  };
}

export function computeYDomain(
  points: DailyHistoryPoint[],
  retailers: Retailer[],
  includeCard = false,
): [number, number] {
  const vals: number[] = [];
  for (const pt of points) {
    for (const r of retailers) {
      const v = pt[r];
      if (typeof v === "number" && Number.isFinite(v)) {
        vals.push(v);
      }
      if (includeCard) {
        const cv = pt[`card_${r}` as keyof DailyHistoryPoint];
        if (typeof cv === "number" && Number.isFinite(cv)) {
          vals.push(cv);
        }
      }
    }
  }
  if (vals.length === 0) return [0, 10];
  const minV = Math.min(...vals);
  const maxV = Math.max(...vals);
  if (minV === maxV) {
    const pad = Math.max(0.2, minV * 0.06);
    return [
      Math.max(0, Number((minV - pad).toFixed(2))),
      Number((maxV + pad).toFixed(2)),
    ];
  }
  const span = maxV - minV;
  const pad = Math.max(0.1, span * 0.15);
  return [
    Math.max(0, Number((minV - pad).toFixed(2))),
    Number((maxV + pad).toFixed(2)),
  ];
}

export function buildStoreBarData(
  offers: OfferDetail[],
  events: PriceChangeEvent[],
): StoreBarDatum[] {
  const rangeByRetailer = new Map<Retailer, { min: number; max: number }>();
  for (const ev of events) {
    const p = Number((ev.selling_price_cents / 100).toFixed(2));
    const prev = rangeByRetailer.get(ev.retailer);
    if (!prev) {
      rangeByRetailer.set(ev.retailer, { min: p, max: p });
    } else {
      rangeByRetailer.set(ev.retailer, {
        min: Math.min(prev.min, p),
        max: Math.max(prev.max, p),
      });
    }
  }

  return offers
    .map((o) => {
      const todayPen = Number((o.selling_price_cents / 100).toFixed(2));
      const median30dPen =
        o.median_30d_cents != null && o.median_30d_cents > 0
          ? Number((o.median_30d_cents / 100).toFixed(2))
          : null;
      const cardPen =
        o.card_price_cents != null && o.card_price_cents > 0
          ? Number((o.card_price_cents / 100).toFixed(2))
          : null;
      const rng = rangeByRetailer.get(o.retailer);
      return {
        retailer: o.retailer,
        label: RETAILER_META[o.retailer].label,
        colorHex: RETAILER_META[o.retailer].colorHex,
        todayPen,
        median30dPen,
        cardPen,
        minPen: rng ? Math.min(rng.min, todayPen) : null,
        maxPen: rng ? Math.max(rng.max, todayPen) : null,
      };
    })
    .sort((a, b) => a.todayPen - b.todayPen);
}

export type RetailerPeriodStats = {
  retailer: Retailer;
  firstPen: number;
  currentPen: number;
  deltaPen: number;
  deltaPct: number;
  minPen: number;
  maxPen: number;
  median30dPen: number | null;
  observations: number;
};

export function slicePointsLastDays(
  points: DailyHistoryPoint[],
  maxDays: number | null,
): DailyHistoryPoint[] {
  if (maxDays == null || points.length <= maxDays) {
    return points;
  }
  return points.slice(-maxDays);
}

export function computeRetailerPeriodStats(
  points: DailyHistoryPoint[],
  retailer: Retailer,
  offer?: OfferDetail,
): RetailerPeriodStats | null {
  const vals: number[] = [];
  for (const pt of points) {
    const v = pt[retailer];
    if (typeof v === "number" && Number.isFinite(v)) {
      vals.push(v);
    }
  }
  if (vals.length === 0) return null;
  const firstPen = vals[0];
  const currentPen = vals[vals.length - 1];
  const deltaPen = Number((currentPen - firstPen).toFixed(2));
  const deltaPct =
    firstPen > 0 ? Number((((currentPen - firstPen) / firstPen) * 100).toFixed(1)) : 0;
  const minPen = Math.min(...vals);
  const maxPen = Math.max(...vals);
  const median30dPen =
    offer?.median_30d_cents != null && offer.median_30d_cents > 0
      ? Number((offer.median_30d_cents / 100).toFixed(2))
      : null;

  return {
    retailer,
    firstPen,
    currentPen,
    deltaPen,
    deltaPct,
    minPen,
    maxPen,
    median30dPen,
    observations: vals.length,
  };
}
