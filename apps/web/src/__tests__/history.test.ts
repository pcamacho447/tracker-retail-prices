import { describe, expect, it } from "vitest";

import { buildDailyHistorySeries } from "@/lib/history";

describe("buildDailyHistorySeries", () => {
  it("expands RLE spans day-by-day, preserves genuine gaps, and tracks lastObservedDate", () => {
    const res = buildDailyHistorySeries([
      {
        retailer: "wong",
        valid_from: "2026-12-01",
        valid_to: "2026-12-03",
        selling_price_cents: 20990,
        list_price_cents: null,
        card_price_cents: 19990,
      },
      {
        retailer: "wong",
        valid_from: "2026-12-05",
        valid_to: "2026-12-05",
        selling_price_cents: 9990,
        list_price_cents: null,
        card_price_cents: null,
      },
      {
        retailer: "plazavea",
        valid_from: "2026-12-01",
        valid_to: "2026-12-05",
        selling_price_cents: 9990,
        list_price_cents: null,
        card_price_cents: null,
      },
    ]);

    expect(res.points.map((p) => p.dt)).toEqual([
      "2026-12-01",
      "2026-12-02",
      "2026-12-03",
      "2026-12-04",
      "2026-12-05",
    ]);
    expect(res.points[1].wong).toBe(209.9);
    expect(res.points[1].card_wong).toBe(199.9);
    expect(res.points[3].wong).toBeNull();
    expect(res.points[3].plazavea).toBe(99.9);
    expect(res.lastObservedDate.wong).toBe("2026-12-05");
    expect(res.isolatedDates.wong.has("2026-12-05")).toBe(true);
  });
});
