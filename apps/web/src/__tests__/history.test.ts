import { describe, expect, it } from "vitest";

import {
  buildDailyHistorySeries,
  buildStoreBarData,
  clipHistoryEvents,
  computeRetailerPeriodStats,
  computeYDomain,
  slicePointsLastDays,
} from "@/lib/history";

describe("history helpers", () => {
  it("clips overlapping price spans to the selected window anchored at the catalog date", () => {
    const events = [
      { retailer: "metro" as const, valid_from: "2026-11-01", valid_to: "2026-12-02", selling_price_cents: 1200 },
      { retailer: "plazavea" as const, valid_from: "2026-11-15", valid_to: "2026-11-30", selling_price_cents: 1300 },
      { retailer: "wong" as const, valid_from: "2026-12-06", valid_to: "2026-12-10", selling_price_cents: 1100 },
    ];

    const points = buildDailyHistorySeries(clipHistoryEvents(events, "2026-12-07", 7));
    expect(points.activeRetailers).toEqual(["metro", "wong"]);
    expect(points.points).toHaveLength(7);
    expect(points.points[0]).toMatchObject({ dt: "2026-12-01", metro: 12 });
    expect(points.points.at(-1)).toMatchObject({ dt: "2026-12-07", wong: 11 });
  });

  it("expands RLE spans day-by-day, tracks changedDates, and computes zoomed Y domain", () => {
    const events = [
      {
        retailer: "wong" as const,
        valid_from: "2026-12-01",
        valid_to: "2026-12-02",
        selling_price_cents: 20990,
        list_price_cents: null,
        card_price_cents: 19990,
      },
      {
        retailer: "wong" as const,
        valid_from: "2026-12-03",
        valid_to: "2026-12-03",
        selling_price_cents: 9990,
        list_price_cents: null,
        card_price_cents: null,
      },
      {
        retailer: "plazavea" as const,
        valid_from: "2026-12-01",
        valid_to: "2026-12-03",
        selling_price_cents: 9990,
        list_price_cents: null,
        card_price_cents: null,
      },
    ];

    const res = buildDailyHistorySeries(events);
    expect(res.points.map((p) => p.dt)).toEqual([
      "2026-12-01",
      "2026-12-02",
      "2026-12-03",
    ]);
    expect(res.changedDates.wong.has("2026-12-03")).toBe(true);
    expect(res.lastObservedDate.wong).toBe("2026-12-03");

    const [yMin, yMax] = computeYDomain(res.points, ["wong", "plazavea"]);
    expect(yMin).toBeGreaterThan(0);
    expect(yMin).toBeLessThan(99.9);
    expect(yMax).toBeGreaterThan(209.9);

    const bars = buildStoreBarData(
      [
        {
          retailer: "wong",
          sku_id: "1",
          raw_name: "Gin",
          availability_status: "in_stock",
          selling_price_cents: 9990,
          median_30d_cents: 20990,
          promo_raw_labels: [],
          is_fake_discount: false,
        },
        {
          retailer: "plazavea",
          sku_id: "2",
          raw_name: "Gin",
          availability_status: "in_stock",
          selling_price_cents: 8990,
          median_30d_cents: 8990,
          promo_raw_labels: [],
          is_fake_discount: false,
        },
      ],
      events,
    );
    expect(bars.map((b) => b.retailer)).toEqual(["plazavea", "wong"]);
    expect(bars[1].todayPen).toBe(99.9);
    expect(bars[1].median30dPen).toBe(209.9);
    expect(bars[1].maxPen).toBe(209.9);
    expect(buildStoreBarData([{
      retailer: "wong",
      sku_id: "1",
      raw_name: "Gin",
      availability_status: "in_stock",
      selling_price_cents: 9990,
      median_30d_cents: 20990,
      promo_raw_labels: [],
      is_fake_discount: false,
    }], []).at(0)).toMatchObject({ todayPen: 99.9, median30dPen: 209.9, minPen: null, maxPen: null });
  });

  it("detects card-only variations and tightly zooms sub-1-sol Y domains", () => {
    const res = buildDailyHistorySeries([
      {
        retailer: "plazavea",
        valid_from: "2026-12-01",
        valid_to: "2026-12-02",
        selling_price_cents: 360,
        list_price_cents: null,
        card_price_cents: null,
      },
      {
        retailer: "plazavea",
        valid_from: "2026-12-03",
        valid_to: "2026-12-03",
        selling_price_cents: 320,
        list_price_cents: null,
        card_price_cents: 290,
      },
    ]);
    expect(res.hasCardHistory).toBe(true);
    expect(res.cardRetailers).toEqual(["plazavea"]);
    expect(res.cardPointDates.plazavea.has("2026-12-03")).toBe(true);

    const [yMinNormal, yMaxNormal] = computeYDomain(res.points, ["plazavea"], false);
    expect(yMinNormal).toBeCloseTo(3.1, 2);
    expect(yMaxNormal).toBeCloseTo(3.7, 2);

    const [yMinCard, yMaxCard] = computeYDomain(res.points, ["plazavea"], true);
    expect(yMinCard).toBeLessThan(2.9);
    expect(yMaxCard).toBeGreaterThan(3.6);
  });

  it("slices last N days and computes retailer period delta stats", () => {
    const res = buildDailyHistorySeries([
      {
        retailer: "wong",
        valid_from: "2026-12-01",
        valid_to: "2026-12-03",
        selling_price_cents: 20000,
        list_price_cents: null,
        card_price_cents: null,
      },
      {
        retailer: "wong",
        valid_from: "2026-12-04",
        valid_to: "2026-12-05",
        selling_price_cents: 15000,
        list_price_cents: null,
        card_price_cents: null,
      },
    ]);
    const sliced = slicePointsLastDays(res.points, 3);
    expect(sliced.map((p) => p.dt)).toEqual(["2026-12-03", "2026-12-04", "2026-12-05"]);

    const stats = computeRetailerPeriodStats(sliced, "wong", {
      retailer: "wong",
      sku_id: "1",
      raw_name: "Test",
      availability_status: "in_stock",
      selling_price_cents: 15000,
      median_30d_cents: 20000,
      promo_raw_labels: [],
      is_fake_discount: false,
    });
    expect(stats).not.toBeNull();
    expect(stats!.firstPen).toBe(200);
    expect(stats!.currentPen).toBe(150);
    expect(stats!.deltaPen).toBe(-50);
    expect(stats!.deltaPct).toBe(-25);
    expect(stats!.observations).toBe(3);
  });
});
