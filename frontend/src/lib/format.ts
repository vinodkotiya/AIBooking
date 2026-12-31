export const DEFAULT_CURRENCY = "CAD";

/** Note shown next to the price of a `free`-type service. */
export const PAY_LATER_NOTE = "Pay later";

/** Display label for a stored booking type. The stored value stays `free` or `prepay`. */
export function bookingTypeLabel(type: "free" | "prepay" | string): string {
  return type === "free" ? "Free Appointment Booking (Pay Later)" : "Prepay";
}

/**
 * "Free" when the price is 0, otherwise the price in the tenant currency
 * (two decimals, currency symbol from Intl). Falls back to two decimals when
 * the currency is missing or unknown to Intl.
 */
export function formatPrice(price: number | string | null, currency?: string | null): string {
  if (price === null) return "Price on request";
  const n = typeof price === "string" ? Number(price) : price;
  if (n === 0) return "Free";
  if (!currency) return n.toFixed(2);
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(n);
  } catch {
    return `${n.toFixed(2)} ${currency}`;
  }
}

/** Format a UTC ISO instant as a local time of day in the given IANA timezone. */
export function formatSlotTime(utcIso: string, tz: string): string {
  return new Intl.DateTimeFormat("en-US", {
    timeZone: tz,
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(utcIso));
}
