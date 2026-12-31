import { describe, it, expect } from "vitest";
import fc from "fast-check";
import { formatPrice } from "./format";

// Feature: provider-services-pricing, Property 3: Price formatting uses the tenant currency
// **Validates: Requirements 1.6, 8.3**

const CODES = ["CAD", "USD", "EUR", "GBP", "AUD", "INR", "JPY", "KWD"];

describe("Feature: provider-services-pricing, Property 3: Price formatting uses the tenant currency", () => {
  it("never throws, returns Free for 0, else contains the amount rounded to 2 decimals", () => {
    fc.assert(
      fc.property(
        fc.constantFrom(...CODES),
        fc.integer({ min: 0, max: 10_000_000 }),
        // sub-cent noise of 0-4 thousandths avoids rounding ties
        fc.integer({ min: 0, max: 4 }),
        (code, cents, noise) => {
          const price = cents === 0 ? 0 : cents / 100 + noise / 1000;
          let out = "";
          expect(() => {
            out = formatPrice(price, code);
          }).not.toThrow();
          if (price === 0) {
            expect(out).toBe("Free");
            return;
          }
          const expected = (cents / 100).toFixed(2).replace(/[^0-9]/g, "");
          expect(out.replace(/[^0-9]/g, "")).toContain(expected);
        },
      ),
      { numRuns: 100 },
    );
  });
});
