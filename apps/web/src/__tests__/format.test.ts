import { describe, expect, it } from "vitest";

import {
  ALL_RETAILERS,
  formatDateShort,
  formatDropPct,
  formatPEN,
  formatUnitPrice,
  RETAILER_META,
} from "@/lib/format";

describe("format helpers", () => {
  it("formats PEN cents deterministically", () => {
    expect(formatPEN(1290)).toBe("S/ 12.90");
    expect(formatPEN(125050)).toBe("S/ 1,250.50");
    expect(formatPEN(0)).toBe("S/ 0.00");
  });

  it("formats unit prices and drop percentages", () => {
    expect(formatUnitPrice(4.5, "kg")).toBe("S/ 4.50 / kg");
    expect(formatUnitPrice(null, "kg")).toBeNull();
    expect(formatDropPct(-18.4)).toBe("-18%");
    expect(formatDateShort("2026-12-07")).toBe("07 dic 2026");
  });

  it("defines distinct retailer metadata with pill badge and dot classes", () => {
    expect(RETAILER_META.tottus.colorHex).toBe("#3F6212");
    expect(RETAILER_META.tottus.colorHex).not.toBe("#047857");
    expect(RETAILER_META.metro.colorHex).toBe("#D97706");
    for (const r of ALL_RETAILERS) {
      expect(RETAILER_META[r].badgeClass).not.toContain("border");
      expect(RETAILER_META[r].dotClass).toContain("bg-");
    }
  });
});
