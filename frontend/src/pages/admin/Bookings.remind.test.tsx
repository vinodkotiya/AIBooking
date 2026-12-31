import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const listBookings = vi.fn();
const remindBooking = vi.fn();
vi.mock("../../api/adminBookings", () => ({
  listBookings: (...a: unknown[]) => listBookings(...a),
  confirmBooking: vi.fn(),
  cancelBooking: vi.fn(),
  remindBooking: (...a: unknown[]) => remindBooking(...a),
}));
vi.mock("../../api/adminProviders", () => ({ listProviders: vi.fn(async () => []) }));
vi.mock("sonner", () => ({ toast: { success: vi.fn() } }));

import Bookings from "./Bookings";

function booking(id: string, status: string, name: string) {
  return {
    id,
    provider_name: "Ann",
    service_id: "s1",
    service_name: "Cut",
    booking_type: "prepay",
    duration_minutes: 30,
    price: "10.00",
    currency: "USD",
    customer_name: name,
    customer_email: `${name}@x.com`,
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

beforeEach(() => {
  listBookings.mockResolvedValue({
    timezone: "UTC",
    bookings: [booking("b1", "pending", "Pat"), booking("b2", "confirmed", "Cora")],
  });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe.each([
  ["desktop table", true],
  ["mobile cards", false],
])("Bookings remind buttons (%s)", (_label, desktop) => {
  beforeEach(() => setMatchMedia(desktop));

  it("disables all row action buttons while a remind is in progress", async () => {
    let resolve!: (v: unknown) => void;
    remindBooking.mockReturnValue(new Promise((r) => (resolve = r)));
    render(<Bookings />);
    fireEvent.click(await screen.findByRole("button", { name: "Send reminder for Pat" }));
    await waitFor(() => {
      const all = [
        ...screen.getAllByRole("button", { name: /Send reminder/ }),
        ...screen.getAllByRole("button", { name: /Cancel booking/ }),
        ...screen.getAllByRole("button", { name: /Confirm payment/ }),
      ];
      expect(all.length).toBe(5);
      all.forEach((b) => expect(b).toBeDisabled());
    });
    resolve({ sent: true });
    await waitFor(() => expect(screen.getByRole("button", { name: "Send reminder for Pat" })).toBeEnabled());
  });

  it("gives the Remind button the customer name in its accessible name", async () => {
    render(<Bookings />);
    const btn = await screen.findByRole("button", { name: "Send reminder for Cora" });
    expect(btn).toHaveTextContent("Remind");
  });

  it("uses shared outline classes on all actions and destructive classes on Cancel only", async () => {
    render(<Bookings />);
    const confirm = await screen.findByRole("button", { name: "Confirm payment for Pat" });
    const remind = screen.getByRole("button", { name: "Send reminder for Pat" });
    const cancel = screen.getByRole("button", { name: "Cancel booking for Pat" });
    for (const b of [confirm, remind, cancel]) {
      expect(b).toHaveClass("min-h-11", "min-w-11", "bg-transparent");
    }
    expect(cancel).toHaveClass("border-destructive", "text-destructive");
    for (const b of [confirm, remind]) {
      expect(b).not.toHaveClass("border-destructive");
      expect(b).not.toHaveClass("text-destructive");
    }
  });
});
