import { describe, expect, it } from "vitest";
import fc from "fast-check";
import { providerUpdateBody } from "./ProviderDetail";
import type { Provider } from "../../api/adminProviders";

const hoursArb = fc.array(
  fc.record({ weekday: fc.integer({ min: 0, max: 6 }), start: fc.constant("09:00"), end: fc.constant("17:00") }),
  { maxLength: 5 },
);

describe("Feature: booking-email-order-counter, Property 22: Client body preserves counter and order", () => {
  /** **Validates: Requirements 9.11, 8.8, 9.10** */
  it("includes booking_count/display_order only when present in overrides", () => {
    fc.assert(
      fc.property(
        fc.option(fc.integer({ min: 0, max: 9999 }), { nil: undefined }),
        fc.option(fc.integer({ min: 0, max: 100000 }), { nil: undefined }),
        fc.option(fc.integer({ min: 0, max: 9999 }), { nil: undefined }),
        fc.option(fc.integer({ min: 0, max: 100000 }), { nil: undefined }),
        hoursArb,
        fc.string({ minLength: 1, maxLength: 20 }),
        (provOrder, provCount, ovOrder, ovCount, hours, name) => {
          const provider = {
            id: "p1", name, description: "", buffer_minutes: 0, weekly_hours: [], active: true,
            display_order: provOrder, booking_count: provCount,
          } as unknown as Provider;
          const overrides: Record<string, unknown> = { weekly_hours: hours };
          if (ovOrder !== undefined) overrides.display_order = ovOrder;
          if (ovCount !== undefined) overrides.booking_count = ovCount;
          const body = providerUpdateBody(provider, overrides) as unknown as Record<string, unknown>;
          expect("display_order" in body).toBe(ovOrder !== undefined);
          expect("booking_count" in body).toBe(ovCount !== undefined);
          if (ovOrder !== undefined) expect(body.display_order).toBe(ovOrder);
          if (ovCount !== undefined) expect(body.booking_count).toBe(ovCount);
        },
      ),
      { numRuns: 100 },
    );
  });

  it("a weekly-hours-only override sends neither field", () => {
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 9999 }), fc.nat(), hoursArb, (o, c, hours) => {
        const provider = {
          id: "p1", name: "x", description: "", buffer_minutes: 0, weekly_hours: [], active: true,
          display_order: o, booking_count: c,
        } as unknown as Provider;
        const body = providerUpdateBody(provider, { weekly_hours: hours });
        expect(body).not.toHaveProperty("display_order");
        expect(body).not.toHaveProperty("booking_count");
      }),
      { numRuns: 100 },
    );
  });
});
