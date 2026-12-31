import { describe, it, expect } from 'vitest';
import fc from 'fast-check';
import { firstAvailable } from './selection';

const dateArb = fc
  .date({ min: new Date('2020-01-01T00:00:00Z'), max: new Date('2040-12-31T00:00:00Z'), noInvalidDate: true })
  .map((d) => d.toISOString().slice(0, 10));

describe('firstAvailable', () => {
  // Feature: booking-date-availability, Property 6: First available date is selected
  // **Validates: Requirements 2.5**
  it('Feature: booking-date-availability, Property 6: First available date is selected', () => {
    fc.assert(
      fc.property(fc.array(dateArb, { minLength: 1, maxLength: 60 }), (dates) => {
        const result = firstAvailable(dates);
        const min = [...dates].sort()[0];
        expect(result).toBe(min);
        expect(dates).toContain(result);
      }),
      { numRuns: 200 },
    );
  });

  it('returns null for an empty list', () => {
    expect(firstAvailable([])).toBeNull();
  });
});
