/** "Thursday, 22 January 2026, 10:00 AM – 10:30 AM (PST)"-style helpers in a fixed timezone. */
function parts(iso: string, tz: string, opts: Intl.DateTimeFormatOptions): string {
  return new Intl.DateTimeFormat("en-US", { timeZone: tz, ...opts }).format(new Date(iso));
}

export function formatDate(iso: string, tz: string): string {
  return parts(iso, tz, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
}

export function formatClock(iso: string, tz: string): string {
  return parts(iso, tz, { hour: "numeric", minute: "2-digit" });
}

export function formatWhen(iso: string, tz: string, abbr: string): string {
  return `${formatDate(iso, tz)}, ${formatClock(iso, tz)} (${abbr})`;
}
