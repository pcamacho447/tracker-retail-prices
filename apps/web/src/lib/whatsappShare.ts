import type {
  BasketOptimizeResponse,
  LineBreakdown,
  Retailer,
} from "@/api/client";
import { formatPEN, RETAILER_META } from "@/lib/format";
import type {
  CardKey,
  PersistedBasketItem,
  PersistedBasketState,
} from "@/store/basketStore";

const CARD_KEYS: CardKey[] = ["oh", "cmr", "cencosud"];

function clampQty(qty: number): number {
  if (!Number.isFinite(qty)) return 1;
  return Math.max(1, Math.min(99, Math.round(qty)));
}

export function serializeBasketToQuery(
  items: Record<string, PersistedBasketItem>,
  cards: PersistedBasketState["cards"],
): { items: string; cards?: string } {
  const itemParts: string[] = [];
  for (const [rawId, meta] of Object.entries(items)) {
    const id = rawId.trim();
    if (!id || !meta || !Number.isFinite(meta.qty) || meta.qty <= 0) continue;
    itemParts.push(`${encodeURIComponent(id)}:${clampQty(meta.qty)}`);
  }

  const activeCards = CARD_KEYS.filter((k) => Boolean(cards[k]));
  return {
    items: itemParts.join(","),
    ...(activeCards.length > 0 ? { cards: activeCards.join(",") } : {}),
  };
}

export function parseBasketFromQuery(
  itemsParam?: string | null,
  cardsParam?: string | null,
): {
  entries: Array<{ id: string; qty: number }>;
  cards: { oh: boolean; cmr: boolean; cencosud: boolean };
  hasCardsParam: boolean;
} {
  const deduped = new Map<string, number>();

  if (typeof itemsParam === "string" && itemsParam.trim().length > 0) {
    for (const token of itemsParam.split(",")) {
      const trimmed = token.trim();
      if (!trimmed) continue;

      const colonIdx = trimmed.lastIndexOf(":");
      const rawId = colonIdx === -1 ? trimmed : trimmed.slice(0, colonIdx);
      const rawQty = colonIdx === -1 ? "1" : trimmed.slice(colonIdx + 1);

      let decodedId = rawId.trim();
      try {
        decodedId = decodeURIComponent(decodedId).trim();
      } catch {
        // Keep raw decodedId if malformed percent encoding
      }
      if (!decodedId) continue;

      const parsedQty = rawQty.trim() === "" ? Number.NaN : Number(rawQty);
      if (!Number.isFinite(parsedQty) || parsedQty <= 0) continue;

      const clamped = clampQty(parsedQty);
      const prev = deduped.get(decodedId);
      deduped.set(decodedId, prev ? clampQty(prev + clamped) : clamped);
    }
  }

  const cards = { oh: false, cmr: false, cencosud: false };
  const hasCardsParam = typeof cardsParam === "string" && cardsParam.trim().length > 0;
  if (hasCardsParam) {
    for (const token of cardsParam.split(",")) {
      const key = token.trim().toLowerCase();
      if (key === "oh" || key === "cmr" || key === "cencosud") {
        cards[key] = true;
      }
    }
  }

  return {
    entries: Array.from(deduped.entries()).map(([id, qty]) => ({ id, qty })),
    cards,
    hasCardsParam,
  };
}

export function buildWhatsAppSharePayload(
  data: BasketOptimizeResponse,
  origin: string,
  cards: PersistedBasketState["cards"],
  { includeDelivery = false }: { includeDelivery?: boolean } = {},
): { text: string; shareUrl: string; whatsappUrl: string } {
  const itemMap: Record<string, PersistedBasketItem> = {};
  const now = new Date().toISOString();

  for (const line of data.per_item_breakdown) {
    const existing = itemMap[line.trade_item_id];
    itemMap[line.trade_item_id] = {
      qty: clampQty((existing?.qty ?? 0) + line.qty),
      addedAt: now,
      name: line.canonical_name,
    };
  }
  for (const miss of data.missing_items) {
    if (!itemMap[miss.trade_item_id]) {
      itemMap[miss.trade_item_id] = {
        qty: clampQty(miss.qty),
        addedAt: now,
      };
    }
  }

  const serialized = serializeBasketToQuery(itemMap, cards);
  const cleanOrigin = origin.replace(/\/+$/, "");
  const shareUrl = `${cleanOrigin}/lista?items=${serialized.items}${
    serialized.cards ? `&cards=${serialized.cards}` : ""
  }`;

  const groupedByRetailer = new Map<Retailer, LineBreakdown[]>();
  for (const line of data.per_item_breakdown) {
    const list = groupedByRetailer.get(line.retailer) ?? [];
    list.push(line);
    groupedByRetailer.set(line.retailer, list);
  }

  const lines: string[] = ["🛒 *Mi Lista Inteligente (CanastaPE)*", ""];

  for (const [retailer, storeLines] of groupedByRetailer.entries()) {
    const storeLabel = RETAILER_META[retailer]?.label ?? retailer;
    const storeSubtotal = storeLines.reduce((acc, l) => acc + l.line_total_cents, 0);
    lines.push(`*${storeLabel}* (${formatPEN(storeSubtotal)})`);
    for (const item of storeLines) {
      lines.push(`• ${item.qty} x ${item.canonical_name}`);
    }
    lines.push("");
  }

  if (includeDelivery) {
    const { best_split: split, missing_items: missing, per_item_breakdown: priced } = data;
    if (priced.length > 0) {
      const totalLabel = missing.length > 0 ? "Subtotal con cobertura parcial" : "Total estimado";
      lines.push(`*${totalLabel}:* ${formatPEN(split.net_total_cents ?? split.total_cents)}`);
      if (split.delivery_cost_cents > 0) {
        lines.push(`Incluye ${formatPEN(split.delivery_cost_cents)} de envío o movilidad adicional.`);
      }
    }
    if (missing.length > 0) {
      lines.push(`${priced.length} de ${priced.length + missing.length} productos cotizados.`);
    } else if (
      data.single_store_ranking.some((store) => store.complete) &&
      data.split_recommended &&
      data.net_savings_vs_best_single_cents > 0
    ) {
      lines.push(
        `💰 *Ahorro neto frente a una tienda:* ${formatPEN(data.net_savings_vs_best_single_cents)}`,
      );
    }
  } else {
    lines.push(`*Total óptimo:* ${formatPEN(data.best_split.total_cents)}`);
    if (data.savings_vs_best_single_cents > 0) {
      lines.push(
        `💰 *Ahorro vs mejor tienda única:* ${formatPEN(data.savings_vs_best_single_cents)}`,
      );
    }
  }
  lines.push("");
  lines.push(`Ver lista interactiva: ${shareUrl}`);

  const text = lines.join("\n");
  const whatsappUrl = `https://wa.me/?text=${encodeURIComponent(text)}`;

  return { text, shareUrl, whatsappUrl };
}
