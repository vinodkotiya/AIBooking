import { cleanup, render } from "@testing-library/react";
import fc from "fast-check";
import { afterEach, describe, expect, it } from "vitest";
import type { BookingResponse, DurationOption, PublicService } from "../../../api/publicApi";
import { bookingTypeLabel, formatPrice, PAY_LATER_NOTE } from "../../../lib/format";
import { toBookingRow } from "../../../lib/bookingRow";
import { Confirmation } from "./Confirmation";
import { DurationPicker } from "./DurationPicker";
import { ServiceList } from "./ServiceList";

afterEach(cleanup);

const FREE_LABEL = "Free Appointment Booking (Pay Later)";
const DURATIONS = [15, 30, 45, 60, 90, 120] as const;
const CURRENCIES = ["USD", "CAD", "EUR", "GBP", "JPY", "INR", "AUD"];

const positivePrice = fc.integer({ min: 1, max: 10_000_000 }).map((c) => (c / 100).toFixed(2));
const currencyArb = fc.constantFrom(...CURRENCIES);
const typeArb = fc.constantFrom<"free" | "prepay">("free", "prepay");

function booking(price: string, currency: string, duration: number): BookingResponse {
  return {
    id: "b1",
    service_id: "s1",
    service_name: "Massage",
    provider_id: "p1",
    provider_name: "Ann",
    price,
    currency,
    duration_minutes: duration as DurationOption,
    start_datetime: "2025-03-03T10:30:00-05:00",
    end_datetime: "2025-03-03T11:15:00-05:00",
    timezone: "America/Toronto",
    duration,
    status: "confirmed",
    payment_url: null,
    session_type: "in_person",
    location: "Main St",
  };
}

// Feature: provider-services-pricing, Property 25: Free-type labels and pay-later display
// **Validates: Requirements 8.9, 8.10, 8.11, 8.12, 11.6, 12.10, 13.5**
describe("Feature: provider-services-pricing, Property 25: Free-type labels and pay-later display", () => {
  it("bookingTypeLabel returns the exact strings", () => {
    expect(bookingTypeLabel("free")).toBe(FREE_LABEL);
    expect(bookingTypeLabel("prepay")).toBe("Prepay");
  });

  it("free-type duration rows show formatted price and Pay later; prepay shows no note", () => {
    fc.assert(
      fc.property(
        fc.array(fc.tuple(fc.constantFrom(...DURATIONS), positivePrice), { minLength: 1, maxLength: 6 }),
        currencyArb,
        (pairs, currency) => {
          const dps = [...new Map(pairs).entries()].map(([d, p]) => ({ duration_minutes: d, price: p }));
          const free = render(
            <DurationPicker durationPrices={dps} currency={currency} bookingType="free" onSelect={() => {}} />,
          );
          const rows = Array.from(free.container.querySelectorAll("button"));
          expect(rows).toHaveLength(dps.length);
          dps.forEach((dp, i) => {
            const text = rows[i].textContent ?? "";
            expect(text).toContain(formatPrice(dp.price, currency));
            expect(text).toContain(PAY_LATER_NOTE);
          });
          cleanup();
          const prepay = render(
            <DurationPicker durationPrices={dps} currency={currency} bookingType="prepay" onSelect={() => {}} />,
          );
          expect(prepay.container.textContent).not.toContain(PAY_LATER_NOTE);
          cleanup();
        },
      ),
      { numRuns: 100 },
    );
  });

  it("free-type price 0 shows Free without the note", () => {
    fc.assert(
      fc.property(fc.constantFrom(...DURATIONS), currencyArb, fc.constantFrom("0", "0.00", "0.0"), (d, currency, zero) => {
        const { container } = render(
          <DurationPicker
            durationPrices={[{ duration_minutes: d, price: zero }]}
            currency={currency}
            bookingType="free"
            onSelect={() => {}}
          />,
        );
        const text = container.textContent ?? "";
        expect(text).toContain("Free");
        expect(text).not.toContain(PAY_LATER_NOTE);
        cleanup();
      }),
      { numRuns: 100 },
    );
  });

  it("Confirmation shows formatted price and Pay later for free type; none for prepay; Free for 0", () => {
    fc.assert(
      fc.property(positivePrice, currencyArb, fc.constantFrom(...DURATIONS), (price, currency, d) => {
        const free = render(<Confirmation booking={booking(price, currency, d)} bookingType="free" />);
        expect(free.container.textContent).toContain(formatPrice(price, currency));
        expect(free.container.textContent).toContain(PAY_LATER_NOTE);
        cleanup();

        const prepay = render(<Confirmation booking={booking(price, currency, d)} bookingType="prepay" />);
        expect(prepay.container.textContent).toContain(formatPrice(price, currency));
        expect(prepay.container.textContent).not.toContain(PAY_LATER_NOTE);
        cleanup();

        const zero = render(<Confirmation booking={booking("0.00", currency, d)} bookingType="free" />);
        expect(zero.container.textContent).toContain("Free");
        expect(zero.container.textContent).not.toContain(PAY_LATER_NOTE);
        cleanup();
      }),
      { numRuns: 100 },
    );
  });

  it("ServiceList and admin booking row render the bookingTypeLabel string", () => {
    fc.assert(
      fc.property(typeArb, fc.string({ minLength: 1, maxLength: 20 }), (type, name) => {
        const svc: PublicService = {
          id: "s1",
          name,
          description: "",
          duration_prices: [],
          booking_type: type,
          session_type: "in_person",
        };
        const { container } = render(<ServiceList services={[svc]} onSelect={() => {}} />);
        expect(container.textContent).toContain(bookingTypeLabel(type));
        cleanup();

        const row = toBookingRow(
          {
            id: "1",
            provider_name: "P",
            service_name: name,
            booking_type: type,
            customer_name: "C",
            customer_email: "c@x.io",
            customer_phone: "1",
            start_datetime: "2025-03-10T13:30:00Z",
            status: "confirmed",
          },
          "UTC",
        );
        expect(row.bookingType).toBe(bookingTypeLabel(type));
        expect(row.bookingType).toBe(type === "free" ? FREE_LABEL : "Prepay");
      }),
      { numRuns: 100 },
    );
  });
});
