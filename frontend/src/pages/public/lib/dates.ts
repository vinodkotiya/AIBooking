// Pure date helpers. Dates are YYYY-MM-DD calendar strings; all math is UTC-based
// so the browser's local timezone never shifts a day.

const DAY_MS = 86_400_000;
const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

function parse(date: string): number {
  const [y, m, d] = date.split('-').map(Number);
  return Date.UTC(y, m - 1, d);
}

function format(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10);
}

/** `count` consecutive dates starting at `from` (inclusive). */
export function rangeDates(from: string, count: number): string[] {
  const start = parse(from);
  const out: string[] = [];
  for (let i = 0; i < count; i++) out.push(format(start + i * DAY_MS));
  return out;
}

export function isEnabled(date: string, available: string[]): boolean {
  return available.includes(date);
}

/** Distinct weekday abbreviations of the dates, Monday first. */
export function weekdaySummary(available: string[]): string[] {
  const present = new Set<number>();
  for (const d of available) {
    const dow = new Date(parse(d)).getUTCDay(); // 0 = Sunday
    present.add((dow + 6) % 7);
  }
  return WEEKDAYS.filter((_, i) => present.has(i));
}

/** Up to 2 uppercase letters from the starts of the first words; "?" if empty. */
export function initials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  const letters = words
    .map((w) => Array.from(w)[0])
    .filter((c) => /\p{L}/u.test(c))
    .slice(0, 2)
    .join('');
  return letters ? letters.toUpperCase() : '?';
}

/** Today's calendar date (YYYY-MM-DD) in the given IANA timezone. */
export function todayInZone(timezone: string, now: Date = new Date()): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: timezone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(now);
  const get = (t: string) => parts.find((p) => p.type === t)!.value;
  return `${get('year')}-${get('month')}-${get('day')}`;
}
