import { describe, it, expect } from "vitest";
import fc from "fast-check";
import { formatDays, formatTime, formatAvailability } from "./availability";

const NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const EN_DASH = "\u2013";
const RUNS = { numRuns: 100 };

/** Independent parser: returns the list of tokens as [first, last] day index pairs. */
function parseTokens(s: string): [number, number][] {
  return s.split(", ").map((tok) => {
    const parts = tok.split(EN_DASH);
    const idx = parts.map((p) => NAMES.indexOf(p));
    if (idx.some((i) => i < 0) || parts.length > 2) throw new Error(`bad token ${tok}`);
    return [idx[0], idx[idx.length - 1]] as [number, number];
  });
}

const daySubset = fc.uniqueArray(fc.integer({ min: 0, max: 6 }), { minLength: 1, maxLength: 7 });

describe("availability properties", () => {
  it("Feature: booking-cards-availability, Property 6: Day formatting is lossless and canonical", () => {
    // Validates: Requirements 2.1, 2.2, 2.3, 2.4
    fc.assert(
      fc.property(daySubset, (days) => {
        const out = formatDays(days);
        const expected = [...days].sort((a, b) => a - b);

        if (days.length === 7) {
          expect(out).toBe("All week days");
          return;
        }
        expect(out).not.toBe("All week days");

        const tokens = parseTokens(out);
        const expanded: number[] = [];
        for (const [a, b] of tokens) {
          expect(b).toBeGreaterThanOrEqual(a);
          // ranges only for runs of 3+; otherwise a single day
          if (b !== a) expect(b - a).toBeGreaterThanOrEqual(2);
          for (let d = a; d <= b; d++) expanded.push(d);
        }
        // lossless and ascending
        expect(expanded).toEqual(expected);
        // canonical: contiguous tokens only occur as a run of exactly two singles
        for (let i = 1; i < tokens.length; i++) {
          if (tokens[i][0] === tokens[i - 1][1] + 1) {
            expect(tokens[i][0]).toBe(tokens[i][1]);
            expect(tokens[i - 1][0]).toBe(tokens[i - 1][1]);
          }
        }
        // a run of 3+ in the input must be shown as a range
        for (const [a, b] of tokens) {
          if (a === b) {
            const inRun3 =
              (expected.includes(a - 1) && expected.includes(a - 2)) ||
              (expected.includes(a + 1) && expected.includes(a + 2)) ||
              (expected.includes(a - 1) && expected.includes(a + 1));
            expect(inRun3).toBe(false);
          }
        }
      }),
      RUNS,
    );
  });

  it("Feature: booking-cards-availability, Property 7: Time formatting round trip", () => {
    // Validates: Requirements 2.5
    fc.assert(
      fc.property(fc.integer({ min: 0, max: 1439 }), (minutes) => {
        const h = Math.floor(minutes / 60);
        const m = minutes % 60;
        const hhmm = `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
        const out = formatTime(hhmm);

        const match = /^(\d{1,2})(?::(\d{2}))? (AM|PM)$/.exec(out);
        expect(match).not.toBeNull();
        const [, hs, ms, suffix] = match!;
        const h12 = Number(hs);
        expect(h12).toBeGreaterThanOrEqual(1);
        expect(h12).toBeLessThanOrEqual(12);
        const parsedH = (h12 % 12) + (suffix === "PM" ? 12 : 0);
        const parsedM = ms ? Number(ms) : 0;
        expect(parsedH).toBe(h);
        expect(parsedM).toBe(m);
        expect(out.includes(":")).toBe(m !== 0);
      }),
      RUNS,
    );
  });

  it("Feature: booking-cards-availability, Property 8: One availability line per group", () => {
    // Validates: Requirements 2.6, 2.7
    const hhmm = fc
      .integer({ min: 0, max: 1439 })
      .map((t) => `${String(Math.floor(t / 60)).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`);
    const group = fc.record({ days: daySubset, start: hhmm, end: hhmm });
    fc.assert(
      fc.property(fc.array(group, { maxLength: 8 }), (groups) => {
        const lines = formatAvailability(groups);
        if (groups.length === 0) {
          expect(lines).toEqual(["No set hours"]);
        } else {
          expect(lines).toHaveLength(groups.length);
        }
      }),
      RUNS,
    );
  });
});
