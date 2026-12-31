import { describe, expect, it, vi } from "vitest";
import { redirectToPaymentIfNeeded } from "./paymentRedirect";

describe("redirectToPaymentIfNeeded", () => {
  it("navigates for pending bookings with a payment url", () => {
    const nav = vi.fn();
    expect(redirectToPaymentIfNeeded({ status: "pending", payment_url: "https://pay.example/x" }, nav)).toBe(true);
    expect(nav).toHaveBeenCalledWith("https://pay.example/x");
  });

  it("navigates whenever payment_url is non-null, regardless of status", () => {
    const nav = vi.fn();
    expect(redirectToPaymentIfNeeded({ status: "confirmed", payment_url: "https://pay.example/y" }, nav)).toBe(true);
  });

  it("does not navigate for confirmed bookings or missing url", () => {
    const nav = vi.fn();
    expect(redirectToPaymentIfNeeded({ status: "confirmed", payment_url: null }, nav)).toBe(false);
    expect(redirectToPaymentIfNeeded({ status: "pending", payment_url: null }, nav)).toBe(false);
    expect(nav).not.toHaveBeenCalled();
  });
});
