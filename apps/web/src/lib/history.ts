import type { PriceChangeEvent, Retailer } from "@/api/client";
import { ALL_RETAILERS } from "@/lib/format";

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
  lastObservedDate: Partial<Record<Retailer, string>>;
  isolatedDates: Record<Retailer, Set<string>>;
};

function addDaysIso(iso: string, delta: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + delta));
  return dt.toISOString().slice(0, 10);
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

  if (events.length === 0) {
    return {
      points: [],
      activeRetailers: [],
      lastObservedDate: {},
      isolatedDates,
    };
  }

  let minDt = events[0].valid_from;
  let maxDt = events[0].valid_to;
  const present = new Set<Retailer>();

  for (const ev of events) {
    present.add(ev.retailer);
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

  for (const ret of activeRetailers) {
    for (let i = 0; i < points.length; i += 1) {
      if (points[i][ret] == null) continue;
      const prevVal = i > 0 ? points[i - 1][ret] : null;
      const nextVal = i + 1 < points.length ? points[i + 1][ret] : null;
      if (prevVal == null && nextVal == null) {
        isolatedDates[ret].add(points[i].dt);
      }
    }
  }

  return { points, activeRetailers, lastObservedDate, isolatedDates };
}
