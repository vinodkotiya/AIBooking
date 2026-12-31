import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const listBookings = vi.fn();
const confirmBooking = vi.fn();
const cancelBooking = vi.fn();
const remindBooking = vi.fn();
vi.mock("../../api/adminBookings", () => ({
  listBookings: (...a: unknown[]) => listBookings(...a),
  confirmBooking: (...a: unknown[]) => confirmBooking(...a),
  cancelBooking: (...a: unknown[]) => cancelBooking(...a),
  remindBooking: (...a: unknown[]) => remindBooking(...a),
}));
vi.mock("../../api/adminProviders", () => ({ listProviders: vi.fn(async () => []) }));
const toastSuccess = vi.fn();
vi.mock("sonner", () => ({ toast: { success: (...a: unknown[]) => toastSuccess(...a) } }));

import Bookings from "./Bookings";
import { ConflictError, RateLimitError } from "../../api/client";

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

const DATA = {
  timezone: "UTC",
  bookings: [booking("b1", "pending", "Pat"), booking("b2", "confirmed", "Cora"), booking("b3", "cancelled", "Cal")],
};

function setMatchMedia(matches: boolean) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({ matches, addEventListener: vi.fn(), removeEventListener: vi.fn() })),
  );
  Object.defineProperty(window, "matchMedia", { configurable: true, writable: true, value: (globalThis as any).matchMedia });
}

beforeEach(() => {
  listBookings.mockResolvedValue(DATA);
  setMatchMedia(true);
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe.each([
  ["desktop table", true],
  ["mobile cards", false],
])("Bookings confirm (%s)", (_label, desktop) => {
  beforeEach(() => setMatchMedia(desktop));

  it("shows Confirm payment only on pending bookings, with amber badge", async () => {
    render(<Bookings />);
    await screen.findByText("Pat");
    expect(screen.getAllByRole("button", { name: /Confirm payment/ })).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Confirm payment for Pat" })).toBeInTheDocument();
    expect(screen.getByText("pending")).toHaveClass("bg-amber-100");
  });

  it("sends nothing when the window.confirm dialog is declined", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(false);
    render(<Bookings />);
    fireEvent.click(await screen.findByRole("button", { name: "Confirm payment for Pat" }));
    expect(confirmBooking).not.toHaveBeenCalled();
    expect(listBookings).toHaveBeenCalledTimes(1);
  });

  it("confirms, toasts and reloads on success", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    confirmBooking.mockResolvedValue({});
    render(<Bookings />);
    fireEvent.click(await screen.findByRole("button", { name: "Confirm payment for Pat" }));
    await waitFor(() => expect(confirmBooking).toHaveBeenCalledWith("b1"));
    await waitFor(() => expect(toastSuccess).toHaveBeenCalledWith("Booking confirmed"));
    await waitFor(() => expect(listBookings).toHaveBeenCalledTimes(2));
  });

  it("shows the server message on 409 and reloads", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    confirmBooking.mockRejectedValue(new ConflictError({ detail: "Booking is cancelled" }));
    render(<Bookings />);
    fireEvent.click(await screen.findByRole("button", { name: "Confirm payment for Pat" }));
    expect(await screen.findByText("Booking is cancelled")).toBeInTheDocument();
    expect(toastSuccess).not.toHaveBeenCalled();
    await waitFor(() => expect(listBookings).toHaveBeenCalledTimes(2));
    expect(screen.getByText("Booking is cancelled")).toBeInTheDocument();
  });

  it("shows a generic error for other failures", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    confirmBooking.mockRejectedValue(new Error("boom"));
    render(<Bookings />);
    fireEvent.click(await screen.findByRole("button", { name: "Confirm payment for Pat" }));
    expect(await screen.findByText("Could not confirm booking.")).toBeInTheDocument();
    await waitFor(() => expect(listBookings).toHaveBeenCalledTimes(2));
    expect(screen.getByText("Could not confirm booking.")).toBeInTheDocument();
    expect(toastSuccess).not.toHaveBeenCalled();
  });

  it("shows Remind on pending and confirmed rows only, and reminds", async () => {
    remindBooking.mockResolvedValue({ sent: true });
    render(<Bookings />);
    await screen.findByText("Pat");
    expect(screen.getAllByRole("button", { name: /Send reminder/ })).toHaveLength(2);
    expect(screen.queryByRole("button", { name: "Send reminder for Cal" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Send reminder for Pat" }));
    await waitFor(() => expect(remindBooking).toHaveBeenCalledWith("b1"));
    await waitFor(() => expect(toastSuccess).toHaveBeenCalledWith("Reminder sent"));
  });

  it("shows the server message on 429 without reloading", async () => {
    remindBooking.mockRejectedValue(new RateLimitError(null, { detail: "Too soon" }));
    render(<Bookings />);
    fireEvent.click(await screen.findByRole("button", { name: "Send reminder for Pat" }));
    expect(await screen.findByText("Too soon")).toBeInTheDocument();
    expect(listBookings).toHaveBeenCalledTimes(1);
  });

  it("shows the server message on 409 and reloads", async () => {
    remindBooking.mockRejectedValue(new ConflictError({ detail: "Cancelled bookings cannot be reminded" }));
    render(<Bookings />);
    fireEvent.click(await screen.findByRole("button", { name: "Send reminder for Pat" }));
    await waitFor(() => expect(listBookings).toHaveBeenCalledTimes(2));
    expect(screen.getByText("Cancelled bookings cannot be reminded")).toBeInTheDocument();
  });

  it("shows a fallback message for other remind failures", async () => {
    remindBooking.mockRejectedValue(new Error("boom"));
    render(<Bookings />);
    fireEvent.click(await screen.findByRole("button", { name: "Send reminder for Pat" }));
    expect(await screen.findByText("Could not send reminder.")).toBeInTheDocument();
  });
});

