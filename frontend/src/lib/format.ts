/** "Free" when the price is 0, otherwise the price with two decimals. */
export function formatPrice(price: number | string): string {
  const n = typeof price === "string" ? Number(price) : price;
  if (n === 0) return "Free";
  return n.toFixed(2);
}

/** Format a UTC ISO instant as a local time of day in the given IANA timezone. */
export function formatSlotTime(utcIso: string, tz: string): string {
  return new Intl.DateTimeFormat("en-US", {
    timeZone: tz,
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(utcIso));
}
