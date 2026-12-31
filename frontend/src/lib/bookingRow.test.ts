import { describe, it, expect } from "vitest";
import fc from "fast-check";
import { toBookingRow, statusBadgeClass } from "./bookingRow";
import { formatPrice } from "./format";

const ZONES = [
  "UTC",
  "America/New_York",
  "America/Los_Angeles",
  "Europe/London",
  "Europe/Berlin",
  "Asia/Kolkata",
  "Asia/Tokyo",
  "Australia/Sydney",
  "Pacific/Auckland",
  "America/St_Johns",
];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Independent oracle: build the local wall-clock string from numeric parts (hourCycle h23). */
function oracleStart(date: Date, tz: string): string {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: tz,
    year: "numeric",
    month: "numeric",
    day: "numeric",
    hour: "numeric",
    minute: "numeric",
    hourCycle: "h23",
  }).formatToParts(date);
  const get = (t: string) => Number(parts.find((p) => p.type === t)!.value);
  const h24 = get("hour") % 24;
  const h12 = h24 % 12 === 0 ? 12 : h24 % 12;
  const mm = String(get("minute")).padStart(2, "0");
  return `${MONTHS[get("month") - 1]} ${get("day")}, ${get("year")}, ${h12}:${mm} ${h24 < 12 ? "AM" : "PM"}`;
}

const bookingArb = fc.record({
  id: fc.string({ minLength: 1 }),
  service_name: fc.string({ minLength: 1 }),
  customer_name: fc.string({ minLength: 1 }),
  customer_email: fc.emailAddress(),
  customer_phone: fc.string({ minLength: 1 }),
  start: fc.date({ min: new Date("2000-01-01T00:00:00Z"), max: new Date("2090-01-01T00:00:00Z"), noInvalidDate: true }),
  status: fc.constantFrom("confirmed", "pending", "cancelled"),
});

describe("bookingRow", () => {
  // Feature: multi-tenant-booking-mvp, Property 22: Booking status filter and row rendering
  // **Validates: Requirements 13.2**
  it("row contains service, customer, email, phone, local start time and status", () => {
    fc.assert(
      fc.property(bookingArb, fc.constantFrom(...ZONES), (b, tz) => {
        const row = toBookingRow(
          {
            id: b.id,
            service_name: b.service_name,
            customer_name: b.customer_name,
            customer_email: b.customer_email,
            customer_phone: b.customer_phone,
            start_datetime: b.start.toISOString(),
            status: b.status,
          },
          tz,
        );
        expect(row.serviceName).toBe(b.service_name);
        expect(row.customerName).toBe(b.customer_name);
        expect(row.email).toBe(b.customer_email);
        expect(row.phone).toBe(b.customer_phone);
        expect(row.status).toBe(b.status);
        expect(row.startTime).toBe(oracleStart(b.start, tz));
      }),
      { numRuns: 100 },
    );
  });

  it("shows provider, duration, price in snapshot currency and booking type label", () => {
    const base = {
      id: "1",
      customer_name: "C",
      customer_email: "c@x.io",
      customer_phone: "1",
      start_datetime: "2025-03-10T13:30:00Z",
      status: "confirmed",
    };
    const row = toBookingRow(
      { ...base, provider_name: "Dr A", service_name: "Cut", booking_type: "prepay", duration_minutes: 45, price: "30.00", currency: "CAD" },
      "UTC",
    );
    expect(row.providerName).toBe("Dr A");
    expect(row.duration).toBe("45 min");
    expect(row.price).toBe(formatPrice("30.00", "CAD"));
    expect(row.bookingType).toBe("Prepay");

    const free = toBookingRow({ ...base, provider_name: null, service_name: null, booking_type: "free", price: "0" }, "UTC");
    expect(free.providerName).toBe("—");
    expect(free.serviceName).toBe("—");
    expect(free.price).toBe("Free");
    expect(free.bookingType).toBe("Free Appointment Booking (Pay Later)");

    const none = toBookingRow({ ...base, service_name: "S", booking_type: null }, "UTC");
    expect(none.bookingType).toBe("");
  });

  it("renders a known instant in the tenant timezone", () => {
    const row = toBookingRow(
      {
        id: "1",
        service_name: "S",
        customer_name: "C",
        customer_email: "c@x.io",
        customer_phone: "1",
        start_datetime: "2025-03-10T13:30:00Z",
        status: "confirmed",
      },
      "America/New_York",
    );
    expect(row.startTime).toBe("Mar 10, 2025, 9:30 AM");
  });
});

describe("statusBadgeClass", () => {
  // Feature: admin-confirm-booking, Property 7: pending badge is amber
  it("uses amber (light and dark) for pending and distinct classes for other statuses", () => {
    const pending = statusBadgeClass("pending");
    expect(pending).toContain("bg-amber-100");
    expect(pending).toContain("dark:");
    const confirmed = statusBadgeClass("confirmed");
    const cancelled = statusBadgeClass("cancelled");
    expect(confirmed).not.toContain("amber");
    expect(cancelled).not.toContain("amber");
    expect(new Set([pending, confirmed, cancelled]).size).toBe(3);
  });
});
