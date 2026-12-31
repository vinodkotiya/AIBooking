import type { BookingResponse } from "../../api/publicApi";

/** Pure decision: redirect if and only if the response carries a non-null payment_url. */
export function shouldRedirectToPayment(booking: Pick<BookingResponse, "payment_url">): boolean {
  return booking.payment_url != null && booking.payment_url !== "";
}

/**
 * If the booking has a payment URL, navigate to it and return true; otherwise
 * return false so the caller shows the confirmation step.
 * `navigate` is injectable for tests; defaults to window.location.assign.
 */
export function redirectToPaymentIfNeeded(
  booking: Pick<BookingResponse, "payment_url"> & Partial<Pick<BookingResponse, "status">>,
  navigate: (url: string) => void = (url) => window.location.assign(url),
): boolean {
  if (shouldRedirectToPayment(booking)) {
    navigate(booking.payment_url as string);
    return true;
  }
  return false;
}
