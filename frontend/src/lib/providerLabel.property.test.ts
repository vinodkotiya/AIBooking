import { describe, it, expect } from "vitest";
import fc from "fast-check";
import { withArticle, pluralize } from "./providerLabel";

const LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ".split("");
const letter = fc.constantFrom(...LETTERS);
const filler = fc.constantFrom(...LETTERS, " ", "-", "'", "’");

/** Valid label: trimmed, 1-30 chars, starts and ends with a letter, only letters/space/hyphen/apostrophe. */
const validLabel = fc
  .tuple(letter, fc.array(filler, { maxLength: 27 }), letter)
  .map(([a, mid, b]) => `${a}${mid.join("")}${b}`)
  .filter((s) => s.length <= 30);
const anyValidLabel = fc.oneof(validLabel, letter);

// Feature: booking-cards-availability, Property 11: Article and plural helpers
// **Validates: Requirements 7.1, 7.5**
describe("Feature: booking-cards-availability, Property 11: Article and plural helpers", () => {
  it("withArticle uses 'an' for a leading vowel (any case) and 'a' otherwise, then the lowercase label", () => {
    fc.assert(
      fc.property(anyValidLabel, (label) => {
        const article = /^[aeiou]/i.test(label) ? "an" : "a";
        expect(withArticle(label)).toBe(`${article} ${label.toLowerCase()}`);
      }),
      { numRuns: 100 },
    );
  });

  it("pluralize leaves labels ending in s/S unchanged and appends 's' otherwise", () => {
    fc.assert(
      fc.property(anyValidLabel, (label) => {
        const expected = /[sS]$/.test(label) ? label : `${label}s`;
        expect(pluralize(label)).toBe(expected);
      }),
      { numRuns: 100 },
    );
  });
});
