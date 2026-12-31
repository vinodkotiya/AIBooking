import type { DurationPrice } from "@/api/publicApi";
import { formatPrice } from "@/lib/format";

export type PriceSummary =
  | { kind: "chip"; durationMinutes: number; price: string }
  | { kind: "from"; price: string }
  | { kind: "onRequest" };

const isVisible = (d: DurationPrice) => !d.hide_price && d.price !== null;

/**
 * Hidden options (hide_price true or price null) are ignored. None visible gives "onRequest",
 * a single option gives a chip, several give "from" the lowest visible price.
 */
export function priceSummary(
  durationPrices: DurationPrice[],
  currency?: string | null,
): PriceSummary | null {
  if (durationPrices.length === 0) return null;
  const visible = durationPrices.filter(isVisible);
  if (visible.length === 0) return { kind: "onRequest" };
  if (durationPrices.length === 1) {
    const d = visible[0];
    return {
      kind: "chip",
      durationMinutes: d.duration_minutes,
      price: formatPrice(d.price, currency),
    };
  }
  const min = Math.min(...visible.map((d) => Number(d.price)));
  return { kind: "from", price: formatPrice(min, currency) };
}
