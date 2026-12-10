import { fetchSearch } from "@/api/client";

export type PresetBasketId = "canasta-basica" | "desayuno" | "limpieza" | "bebe";

export type PresetBasketTerm = { query: string; qty: number };

export type PresetBasketDefinition = {
  id: PresetBasketId;
  title: string;
  subtitle: string;
  terms: PresetBasketTerm[];
};

export type ResolvedPresetEntry = {
  id: string;
  qty: number;
  name: string;
};

export const PRESET_BASKETS: PresetBasketDefinition[] = [
  {
    id: "canasta-basica",
    title: "Canasta Básica INEI",
    subtitle: "10 esenciales de despensa y frescos",
    terms: [
      { query: "arroz", qty: 2 },
      { query: "aceite vegetal", qty: 1 },
      { query: "leche evaporada", qty: 3 },
      { query: "azúcar rubia", qty: 1 },
      { query: "huevos", qty: 1 },
      { query: "fideos", qty: 2 },
      { query: "atún", qty: 2 },
      { query: "detergente", qty: 1 },
      { query: "papel higiénico", qty: 1 },
      { query: "pollo", qty: 1 },
    ],
  },
  {
    id: "desayuno",
    title: "Desayuno Familiar",
    subtitle: "6 básicos para la mañana",
    terms: [
      { query: "leche evaporada", qty: 2 },
      { query: "café", qty: 1 },
      { query: "pan de molde", qty: 1 },
      { query: "mantequilla", qty: 1 },
      { query: "avena", qty: 1 },
      { query: "huevos", qty: 1 },
    ],
  },
  {
    id: "limpieza",
    title: "Limpieza del Hogar",
    subtitle: "6 infaltables de lavado y desinfección",
    terms: [
      { query: "detergente", qty: 1 },
      { query: "lejía", qty: 1 },
      { query: "lavavajillas", qty: 1 },
      { query: "suavizante", qty: 1 },
      { query: "limpiatodo", qty: 1 },
      { query: "papel toalla", qty: 1 },
    ],
  },
  {
    id: "bebe",
    title: "Esenciales de Bebé",
    subtitle: "4 productos de cuidado diario",
    terms: [
      { query: "pañales", qty: 1 },
      { query: "toallitas húmedas", qty: 1 },
      { query: "shampoo bebé", qty: 1 },
      { query: "cereal infantil", qty: 1 },
    ],
  },
];

const PRESET_IDS = new Set<string>(PRESET_BASKETS.map((p) => p.id));

export function isPresetBasketId(value: string | undefined): value is PresetBasketId {
  return typeof value === "string" && PRESET_IDS.has(value);
}

function clampQty(qty: number): number {
  if (!Number.isFinite(qty)) return 1;
  return Math.max(1, Math.min(99, Math.round(qty)));
}

export async function resolvePresetBasket(
  presetId: PresetBasketId,
): Promise<ResolvedPresetEntry[]> {
  const preset = PRESET_BASKETS.find((p) => p.id === presetId);
  if (!preset) return [];

  const settled = await Promise.all(
    preset.terms.map(async (term) => {
      let res = await fetchSearch({
        q: term.query,
        only_comparable: true,
        page_size: 1,
      });
      if (res.items.length === 0) {
        res = await fetchSearch({
          q: term.query,
          only_comparable: false,
          page_size: 1,
        });
      }
      const first = res.items[0];
      if (!first) return null;
      return {
        id: first.trade_item_id,
        qty: clampQty(term.qty),
        name: first.canonical_name,
      };
    }),
  );

  const deduped = new Map<string, ResolvedPresetEntry>();
  for (const entry of settled) {
    if (!entry) continue;
    const existing = deduped.get(entry.id);
    if (existing) {
      existing.qty = clampQty(existing.qty + entry.qty);
    } else {
      deduped.set(entry.id, { ...entry });
    }
  }

  return Array.from(deduped.values());
}
