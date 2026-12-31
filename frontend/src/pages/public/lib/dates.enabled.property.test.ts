import { describe, it, expect } from 'vitest';
import fc from 'fast-check';
import { rangeDates, isEnabled } from './dates';

const DAY_MS = 86_400_000;
const dateArb = fc
  .date({ min: new Date('2000-01-01T00:00:00Z'), max: new Date('2100-12-31T00:00:00Z'), noInvalidDate: true })
  .map((d) => d.toISOString().slice(0, 10));

describe('Feature: booking-date-availability, Property 5: Enabled iff available', () => {
  /** **Validates: Requirements 2.1, 2.2, 2.3** */
  it('isEnabled is true exactly when date is in the available set; rangeDates is consecutive', () => {
    fc.assert(
      fc.property(
        dateArb,
        fc.integer({ min: 0, max: 60 }),
        fc.array(dateArb, { maxLength: 20 }),
        (from, count, extra) => {
          const range = rangeDates(from, count);
          expect(range).toHaveLength(count);
          range.forEach((d, i) => {
            expect(Date.parse(d)).toBe(Date.parse(from) + i * DAY_MS);
          });
          const available = [...extra, ...range.filter((_, i) => i % 3 === 0)];
          const set = new Set(available);
          for (const d of [...range, ...extra]) {
            expect(isEnabled(d, available)).toBe(set.has(d));
          }
        },
      ),
      { numRuns: 100 },
    );
  });
});
