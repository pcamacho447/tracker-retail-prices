import { describe, expect, it } from "vitest";

import { formatDateShort, formatDropPct, formatPEN, formatUnitPrice } from "@/lib/format";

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
});
