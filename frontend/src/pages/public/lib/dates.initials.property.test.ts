import { describe, it, expect } from 'vitest';
import fc from 'fast-check';
import { initials } from './dates';

const letter = fc.constantFrom(...'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'.split(''));
// A word that starts with a letter, followed by any non-whitespace characters.
const wordArb = fc
  .tuple(letter, fc.stringMatching(/^[A-Za-z0-9'.-]{0,8}$/))
  .map(([first, rest]) => first + rest);
const nameArb = fc
  .tuple(
    fc.array(wordArb, { minLength: 1, maxLength: 5 }),
    fc.constantFrom(' ', '  ', '\t', ' \n '),
    fc.constantFrom('', ' ', '  '),
  )
  .map(([words, sep, pad]) => pad + words.join(sep) + pad);

describe('initials', () => {
  // Feature: booking-date-availability, Property 8: Initials fallback
  // **Validates: Requirements 3.3**
  it('Feature: booking-date-availability, Property 8: Initials fallback', () => {
    fc.assert(
      fc.property(nameArb, (name) => {
        const result = initials(name);
        expect(result).toMatch(/^[A-Z]{1,2}$/);
        const words = name.trim().split(/\s+/);
        const expected = words
          .slice(0, 2)
          .map((w) => w[0].toUpperCase())
          .join('');
        expect(result).toBe(expected);
      }),
      { numRuns: 200 },
    );
  });
});
