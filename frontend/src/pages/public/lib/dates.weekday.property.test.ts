import { describe, it, expect } from 'vitest';
import fc from 'fast-check';
import { weekdaySummary } from './dates';

const NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

// Dates between 2000-01-01 and 2100-12-31 as YYYY-MM-DD.
const dateArb = fc
  .integer({ min: Date.UTC(2000, 0, 1) / 86_400_000, max: Date.UTC(2100, 11, 31) / 86_400_000 })
  .map((days) => new Date(days * 86_400_000).toISOString().slice(0, 10));

describe('weekdaySummary', () => {
  // Feature: booking-date-availability, Property 7: Weekday summary matches dates
  // **Validates: Requirements 2.7**
  it('Feature: booking-date-availability, Property 7: Weekday summary matches dates', () => {
    fc.assert(
      fc.property(fc.array(dateArb, { maxLength: 40 }), (dates) => {
        const expectedIdx = new Set(
          dates.map((d) => {
            const [y, m, day] = d.split('-').map(Number);
            const dow = new Date(Date.UTC(y, m - 1, day)).getUTCDay();
            return (dow + 6) % 7;
          }),
        );
        const expected = [...expectedIdx].sort((a, b) => a - b).map((i) => NAMES[i]);
        expect(weekdaySummary(dates)).toEqual(expected);
      }),
      { numRuns: 200 },
    );
  });
});
