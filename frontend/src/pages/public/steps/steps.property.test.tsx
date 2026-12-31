import { cleanup, render } from "@testing-library/react";
import fc from "fast-check";
import { afterEach, describe, expect, it } from "vitest";
import type { BookingResponse, DurationPrice } from "../../../api/publicApi";
import { formatPrice } from "../../../lib/format";
import { Confirmation } from "./Confirmation";
import { DurationPicker } from "./DurationPicker";

afterEach(cleanup);

const CURRENCIES = ["USD", "CAD", "EUR", "GBP", "JPY", "AUD", "CHF", "INR"];
const ZONES = ["America/Toronto", "Europe/London", "Australia/Lord_Howe", "Asia/Tokyo", "UTC"];
const DURATIONS = [15, 30, 45, 60, 90, 120] as const;

const priceArb = fc
  .integer({ min: 0, max: 1_000_000 })
  .map((cents) => `${Math.floor(cents / 100)}.${String(cents % 100).padStart(2, "0")}`);

const durationPricesArb = fc
  .subarray([...DURATIONS], { minLength: 1 })
  .chain((ds) =>
    fc.tuple(...ds.map(() => priceArb)).map((prices) =>
      ds.map((d, i): DurationPrice => ({ duration_minutes: d, price: prices[i] })),
    ),
  );

const wordArb = fc.stringMatching(/^[A-Za-z]{3,12}$/);

describe("Feature: provider-services-pricing, Property 23: Duration rows and confirmation content", () => {
  it("DurationPicker renders one row per option with minutes and formatted price", () => {
    fc.assert(
      fc.property(
        durationPricesArb,
        fc.constantFrom(...CURRENCIES),
        fc.constantFrom("free" as const, "prepay" as const),
        (dps, currency, bookingType) => {
          const { container } = render(
            <DurationPicker
              durationPrices={dps}
              currency={currency}
              bookingType={bookingType}
              onSelect={() => {}}
            />,
          );
          const rows = Array.from(container.querySelectorAll("li"));
          expect(rows.length).toBe(dps.length);
          dps.forEach((dp, i) => {
            const text = rows[i].textContent ?? "";
            expect(text).toContain(`${dp.duration_minutes} min`);
            expect(text).toContain(formatPrice(dp.price!, currency));
          });
          cleanup();
        },
      ),
      { numRuns: 100 },
    );
  });

  it("Confirmation shows provider, service, duration, price, currency and tenant-timezone start", () => {
    fc.assert(
      fc.property(
        wordArb,
        wordArb,
        fc.constantFrom(...DURATIONS),
        priceArb,
        fc.constantFrom(...CURRENCIES),
        fc.constantFrom(...ZONES),
        fc.date({ min: new Date("2024-01-01T00:00:00Z"), max: new Date("2030-12-31T00:00:00Z"), noInvalidDate: true }),
        (providerName, serviceName, duration, price, currency, timezone, start) => {
          const booking: BookingResponse = {
            id: "b1",
            service_id: "s1",
            service_name: serviceName,
            provider_id: "p1",
            provider_name: providerName,
            price,
            currency,
            duration_minutes: duration,
            start_datetime: start.toISOString(),
            end_datetime: new Date(start.getTime() + duration * 60000).toISOString(),
            timezone,
            duration,
            status: "confirmed",
            payment_url: null,
            session_type: "in_person",
            location: "Main",
          };
          const { container } = render(<Confirmation booking={booking} />);
          const text = container.textContent ?? "";
          const time = new Intl.DateTimeFormat("en-US", {
            timeZone: timezone,
            hour: "numeric",
            minute: "2-digit",
          }).format(start);
          expect(text).toContain(providerName);
          expect(text).toContain(serviceName);
          expect(text).toContain(`${duration} min`);
          expect(text).toContain(formatPrice(price, currency));
          expect(text).toContain(currency);
          expect(text).toContain(time);
          expect(text).toContain(timezone);
          cleanup();
        },
      ),
      { numRuns: 100 },
    );
  });
});
