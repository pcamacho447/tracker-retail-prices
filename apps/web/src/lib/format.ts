import type { Retailer } from "@/api/client";

export function formatPEN(cents: number): string {
  const safe = Number.isFinite(cents) ? cents : 0;
  const pen = safe / 100;
  const [intPart, decPart] = Math.abs(pen).toFixed(2).split(".");
  const withCommas = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const sign = pen < 0 ? "-" : "";
  return `${sign}S/ ${withCommas}.${decPart}`;
}

export function formatUnitPrice(
  pen: number | null | undefined,
  unit: string | null | undefined,
): string | null {
  if (pen == null || !Number.isFinite(pen) || pen <= 0 || !unit) {
    return null;
  }
  return `S/ ${pen.toFixed(2)} / ${unit}`;
}

export function formatDropPct(pct: number): string {
  const rounded = Math.round(pct);
  return `${rounded > 0 ? -rounded : rounded}%`;
}

const MONTHS_ES = [
  "ene",
  "feb",
  "mar",
  "abr",
  "may",
  "jun",
  "jul",
  "ago",
  "sep",
  "oct",
  "nov",
  "dic",
];

export function formatDateShort(isoDate: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate.trim());
  if (!m) return isoDate;
  const year = m[1];
  const monthIdx = Number(m[2]) - 1;
  const day = m[3];
  const month = MONTHS_ES[monthIdx] ?? m[2];
  return `${day} ${month} ${year}`;
}

export const RETAILER_META: Record<
  Retailer,
  {
    label: string;
    colorHex: string;
    badgeClass: string;
    dotClass: string;
  }
> = {
  plazavea: {
    label: "PlazaVea",
    colorHex: "#DC2626",
    badgeClass: "bg-[#FEF2F2] text-[#B91C1C] border border-[#FECACA]",
    dotClass: "bg-[#DC2626]",
  },
  metro: {
    label: "Metro",
    colorHex: "#D97706",
    badgeClass: "bg-[#FEF08A] text-[#713F12] border border-[#FACC15]",
    dotClass: "bg-[#D97706]",
  },
  wong: {
    label: "Wong",
    colorHex: "#881337",
    badgeClass: "bg-[#FFF1F2] text-[#881337] border border-[#FECDD3]",
    dotClass: "bg-[#881337]",
  },
  tottus: {
    label: "Tottus",
    colorHex: "#3F6212",
    badgeClass: "bg-[#F7FEE7] text-[#3F6212] border border-[#BEF264]",
    dotClass: "bg-[#3F6212]",
  },
};

export const ALL_RETAILERS: Retailer[] = ["plazavea", "metro", "wong", "tottus"];
