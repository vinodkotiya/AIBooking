import { describe, it, expect } from "vitest";
import fc from "fast-check";
import { priceSummary } from "./pricing";
import { formatPrice } from "@/lib/format";
import type { DurationPrice } from "@/api/adminServices";

const durations = [15, 30, 45, 60, 90, 120] as unknown as DurationPrice["duration_minutes"][];

const durationPrice = fc
  .record({
    duration_minutes: fc.constantFrom(...durations),
    cents: fc.integer({ min: 0, max: 1_000_000 }),
  })
  .map(({ duration_minutes, cents }): DurationPrice => ({
    duration_minutes,
    price: (cents / 100).toFixed(2),
  }));

// Feature: booking-cards-availability, Property 9: Price summary matches the duration options
// **Validates: Requirements 4.2, 4.3**
describe("Feature: booking-cards-availability, Property 9: Price summary matches the duration options", () => {
  it("one option gives a chip with that option's duration and price", () => {
    fc.assert(
      fc.property(durationPrice, fc.constantFrom("CAD", "USD", "EUR"), (d, currency) => {
        const s = priceSummary([d], currency);
        expect(s).toEqual({
          kind: "chip",
          durationMinutes: d.duration_minutes,
          price: formatPrice(d.price, currency),
        });
      }),
      { numRuns: 100 },
    );
  });

  it("several options give a 'from' summary equal to the minimum price", () => {
    fc.assert(
      fc.property(
        fc.array(durationPrice, { minLength: 2, maxLength: 6 }),
        fc.constantFrom("CAD", "USD", "EUR"),
        (list, currency) => {
          const min = Math.min(...list.map((d) => Number(d.price)));
          const s = priceSummary(list, currency);
          expect(s).toEqual({ kind: "from", price: formatPrice(min, currency) });
        },
      ),
      { numRuns: 100 },
    );
  });

});

// Feature: logo-hideprice-paylink, Property 7: Price summary uses visible prices only
// **Validates: Requirements 3.10, 3.11**
describe("Feature: logo-hideprice-paylink, Property 7: Price summary uses visible prices only", () => {
  const option = fc
    .tuple(durationPrice, fc.boolean())
    .map(([d, hidden]) => (hidden ? { ...d, price: null, hide_price: true } : { ...d, hide_price: false }));

  it("on request when all hidden, else derived from the visible options only", () => {
    fc.assert(
      fc.property(
        fc.array(option, { minLength: 1, maxLength: 6 }),
        fc.constantFrom("CAD", "USD", "EUR"),
        (list, currency) => {
          const visible = list.filter((d) => !d.hide_price);
          const s = priceSummary(list, currency);
          if (visible.length === 0) {
            expect(s).toEqual({ kind: "onRequest" });
          } else if (list.length === 1) {
            expect(s).toEqual({
              kind: "chip",
              durationMinutes: visible[0].duration_minutes,
              price: formatPrice(visible[0].price, currency),
            });
          } else {
            const min = Math.min(...visible.map((d) => Number(d.price)));
            expect(s).toEqual({ kind: "from", price: formatPrice(min, currency) });
          }
        },
      ),
      { numRuns: 100 },
    );
  });

  it("hidden options never influence the result, even when they carry a lower price", () => {
    fc.assert(
      fc.property(
        fc.array(durationPrice, { minLength: 1, maxLength: 4 }),
        fc.array(durationPrice, { minLength: 1, maxLength: 4 }),
        fc.constantFrom("CAD", "USD", "EUR"),
        (visibleOpts, hiddenOpts, currency) => {
          const visible = visibleOpts.map((d) => ({ ...d, hide_price: false }));
          const hidden = hiddenOpts.map((d) => ({ ...d, hide_price: true }));
          const withHidden = priceSummary([...visible, ...hidden], currency);
          const min = Math.min(...visible.map((d) => Number(d.price)));
          expect(withHidden).toEqual({ kind: "from", price: formatPrice(min, currency) });
          // Result is identical to the one computed with every hidden price replaced by null.
          const nulled = hidden.map((d) => ({ ...d, price: null }));
          expect(priceSummary([...visible, ...nulled], currency)).toEqual(withHidden);
        },
      ),
      { numRuns: 100 },
    );
  });
});
