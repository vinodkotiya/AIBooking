import "@testing-library/jest-dom/vitest";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import fc from "fast-check";

const listBookings = vi.fn();
vi.mock("../../api/adminBookings", () => ({
  listBookings: (...a: unknown[]) => listBookings(...a),
  confirmBooking: vi.fn(),
  cancelBooking: vi.fn(),
}));
vi.mock("../../api/adminProviders", () => ({ listProviders: vi.fn(async () => []) }));
vi.mock("sonner", () => ({ toast: { success: vi.fn() } }));

import Bookings from "./Bookings";

function booking(i: number, status: string) {
  return {
    id: `b${i}`,
    provider_name: "Ann",
    service_id: "s1",
    service_name: "Cut",
    booking_type: "prepay",
    duration_minutes: 30,
    price: "10.00",
    currency: "USD",
    customer_name: `Cust${i}`,
    customer_email: `c${i}@x.com`,
    customer_phone: "123",
    start_datetime: "2025-03-10T09:30:00Z",
    end_datetime: "2025-03-10T10:00:00Z",
    status,
  };
}

function setMatchMedia(matches: boolean) {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: vi.fn(() => ({ matches, addEventListener: vi.fn(), removeEventListener: vi.fn() })),
  });
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("Feature: admin-confirm-booking, Property 7: Pending-only confirm button", () => {
  // **Validates: Requirements 4.1, 4.2**
  it.each([
    ["desktop table", true],
    ["mobile cards", false],
  ])("shows one Confirm payment button per pending booking (%s)", async (_label, desktop) => {
    setMatchMedia(desktop);
    await fc.assert(
      fc.asyncProperty(
        fc.array(fc.constantFrom("pending", "confirmed", "cancelled"), { maxLength: 8 }),
        async (statuses) => {
          listBookings.mockResolvedValue({
            timezone: "UTC",
            bookings: statuses.map((s, i) => booking(i, s)),
          });
          const { unmount } = render(<Bookings />);
          try {
            if (statuses.length === 0) {
              await screen.findByText("No bookings found.");
            } else {
              await screen.findByText("Cust0");
            }
            const buttons = screen.queryAllByRole("button", { name: /Confirm payment/ });
            expect(buttons).toHaveLength(statuses.filter((s) => s === "pending").length);
            statuses.forEach((s, i) => {
              const b = screen.queryByRole("button", { name: `Confirm payment for Cust${i}` });
              expect(b !== null).toBe(s === "pending");
            });
          } finally {
            unmount();
          }
        },
      ),
      { numRuns: 50 },
    );
  }, 60_000);
});
