import { describe, expect, it } from 'vitest';
import { initials, isEnabled, rangeDates, todayInZone, weekdaySummary } from './dates';

describe('dates helpers', () => {
  it('rangeDates crosses month and year boundaries', () => {
    expect(rangeDates('2024-12-30', 4)).toEqual(['2024-12-30', '2024-12-31', '2025-01-01', '2025-01-02']);
    expect(rangeDates('2024-02-28', 3)).toEqual(['2024-02-28', '2024-02-29', '2024-03-01']);
    expect(rangeDates('2025-01-01', 0)).toEqual([]);
  });

  it('isEnabled checks membership', () => {
    expect(isEnabled('2025-01-06', ['2025-01-06'])).toBe(true);
    expect(isEnabled('2025-01-07', ['2025-01-06'])).toBe(false);
  });

  it('weekdaySummary is distinct and Monday-first', () => {
    // 2025-01-05 Sun, 01-06 Mon, 01-08 Wed, 01-13 Mon
    expect(weekdaySummary(['2025-01-05', '2025-01-13', '2025-01-08', '2025-01-06'])).toEqual(['Mon', 'Wed', 'Sun']);
    expect(weekdaySummary([])).toEqual([]);
  });

  it('initials handles names and empty input', () => {
    expect(initials('Jane Doe')).toBe('JD');
    expect(initials('  madonna ')).toBe('M');
    expect(initials('a b c')).toBe('AB');
    expect(initials('   ')).toBe('?');
  });

  it('todayInZone uses the zone calendar date', () => {
    const now = new Date('2025-01-06T02:00:00Z');
    expect(todayInZone('America/Toronto', now)).toBe('2025-01-05');
    expect(todayInZone('Asia/Tokyo', now)).toBe('2025-01-06');
  });
});
