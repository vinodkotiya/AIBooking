/** "1 booking" / "N bookings"; null when the count is missing or below 1. */
export function bookingCountLabel(n?: number | null): string | null {
  if (typeof n !== "number" || !Number.isInteger(n) || n < 1) return null;
  return n === 1 ? "1 booking" : `${n} bookings`;
}
