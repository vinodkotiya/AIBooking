import { describe, expect, it, vi } from "vitest";
import * as fc from "fast-check";
import { redirectToPaymentIfNeeded, shouldRedirectToPayment } from "./paymentRedirect";

// Feature: provider-services-pricing, Property 24: Payment redirect decision
// **Validates: Requirements 11.4, 11.5**
describe("Feature: provider-services-pricing, Property 24: Payment redirect decision", () => {
  const status = fc.constantFrom("pending", "confirmed", "cancelled", undefined);
  const paymentUrl = fc.oneof(fc.constant(null), fc.constant(""), fc.webUrl(), fc.string({ minLength: 1 }));

  it("redirects iff payment_url is non-null (non-empty)", () => {
    fc.assert(
      fc.property(status, paymentUrl, (st, url) => {
        const nav = vi.fn();
        const expected = url !== null && url !== "";
        const booking = st === undefined ? { payment_url: url } : { status: st as "pending" | "confirmed" | "cancelled", payment_url: url };
        expect(shouldRedirectToPayment(booking)).toBe(expected);
        expect(redirectToPaymentIfNeeded(booking, nav)).toBe(expected);
        if (expected) {
          expect(nav).toHaveBeenCalledTimes(1);
          expect(nav).toHaveBeenCalledWith(url);
        } else {
          expect(nav).not.toHaveBeenCalled();
        }
      }),
      { numRuns: 100 },
    );
  });
});
