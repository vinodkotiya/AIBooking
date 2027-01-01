import { describe, expect, it } from "vitest";
import { bookingCountLabel } from "./bookingCount";
import { resolveFlow, showLookup } from "./flow";
import { priceRows } from "@/lib/confirmation";

describe("bookingCountLabel", () => {
  it("formats counts", () => {
    expect(bookingCountLabel(1)).toBe("1 booking");
    expect(bookingCountLabel(120)).toBe("120 bookings");
    expect(bookingCountLabel(0)).toBeNull();
    expect(bookingCountLabel(undefined)).toBeNull();
  });
});

describe("showLookup", () => {
  it("shows on provider/service and on a first duration step only", () => {
    const multi = resolveFlow({ providerCount: 2, serviceCount: 2 }).steps;
    expect(showLookup("provider", multi)).toBe(true);
    expect(showLookup("service", multi)).toBe(true);
    expect(showLookup("duration", multi)).toBe(false);
    expect(showLookup("slot", multi)).toBe(false);
    const single = resolveFlow({ providerCount: 1, serviceCount: 1 }).steps;
    expect(showLookup("duration", single)).toBe(true);
  });
});

describe("priceRows", () => {
  it("hides rows for hidden or null price", () => {
    expect(priceRows({ price: "10.00", currency: "CAD", hide_price: true })).toEqual([]);
    expect(priceRows({ price: null, currency: "CAD" })).toEqual([]);
    expect(priceRows({ price: "10.00", currency: "CAD", hide_price: false })).toHaveLength(2);
  });
});
