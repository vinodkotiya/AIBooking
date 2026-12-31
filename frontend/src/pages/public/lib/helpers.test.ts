import { describe, expect, it } from "vitest";
import { formatAvailability, formatDays, formatTime } from "./availability";
import { resolveFlow } from "./flow";
import { priceSummary } from "./pricing";

describe("availability", () => {
  it("formats times", () => {
    expect(formatTime("11:00")).toBe("11 AM");
    expect(formatTime("09:30")).toBe("9:30 AM");
    expect(formatTime("00:00")).toBe("12 AM");
    expect(formatTime("12:15")).toBe("12:15 PM");
    expect(formatTime("17:00")).toBe("5 PM");
  });
  it("formats days", () => {
    expect(formatDays([0, 1, 2, 3, 4, 5, 6])).toBe("All week days");
    expect(formatDays([0, 1, 2, 3, 4])).toBe("Mon\u2013Fri");
    expect(formatDays([0, 1])).toBe("Mon, Tue");
    expect(formatDays([0, 1, 2, 4])).toBe("Mon\u2013Wed, Fri");
  });
  it("formats lines", () => {
    expect(formatAvailability([])).toEqual(["No set hours"]);
    expect(formatAvailability([{ days: [0, 1], start: "11:00", end: "17:00" }])).toEqual([
      "Mon, Tue 11 AM\u20135 PM",
    ]);
  });
});

describe("priceSummary", () => {
  it("chip for one option, from for several", () => {
    expect(priceSummary([{ duration_minutes: 30, price: "20.00" }], "CAD")).toMatchObject({
      kind: "chip",
      durationMinutes: 30,
    });
    expect(
      priceSummary(
        [
          { duration_minutes: 30, price: "20.00" },
          { duration_minutes: 60, price: "35.00" },
        ],
        "CAD",
      ),
    ).toEqual({ kind: "from", price: "CA$20.00" });
  });
});

describe("priceSummary hidden options", () => {
  it("ignores hidden options and reports on request when all are hidden", () => {
    expect(
      priceSummary([{ duration_minutes: 30, price: null, hide_price: true }], "CAD"),
    ).toEqual({ kind: "onRequest" });
    expect(
      priceSummary(
        [
          { duration_minutes: 30, price: "10.00", hide_price: true },
          { duration_minutes: 60, price: null, hide_price: true },
        ],
        "CAD",
      ),
    ).toEqual({ kind: "onRequest" });
    expect(
      priceSummary(
        [
          { duration_minutes: 30, price: "5.00", hide_price: true },
          { duration_minutes: 60, price: "35.00" },
          { duration_minutes: 90, price: "50.00" },
        ],
        "CAD",
      ),
    ).toEqual({ kind: "from", price: "CA$35.00" });
  });
});

describe("resolveFlow", () => {
  it("handles counts", () => {
    expect(resolveFlow({ providerCount: 2, serviceCount: null }).steps[0]).toBe("provider");
    expect(resolveFlow({ providerCount: 2, serviceCount: 1 })).toMatchObject({
      skipService: true,
      backFromDuration: "provider",
    });
    expect(resolveFlow({ providerCount: 1, serviceCount: 1 }).backFromDuration).toBeNull();
    expect(resolveFlow({ providerCount: 1, serviceCount: 3 })).toMatchObject({
      backFromDuration: "service",
    });
  });
});

