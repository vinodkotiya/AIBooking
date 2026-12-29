import type { BookingResponse } from "../../api/publicApi";

/**
 * If the booking is pending with a payment URL, navigate to it and return true.
 * `navigate` is injectable for tests; defaults to window.location.assign.
 */
export function redirectToPaymentIfNeeded(
  booking: Pick<BookingResponse, "status" | "payment_url">,
  navigate: (url: string) => void = (url) => window.location.assign(url),
): boolean {
  if (booking.status === "pending" && booking.payment_url) {
    navigate(booking.payment_url);
    return true;
  }
  return false;
}
