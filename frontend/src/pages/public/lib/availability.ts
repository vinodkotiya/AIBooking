import type { AvailabilityGroup } from "@/api/publicApi";

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const EN_DASH = "\u2013";

/** "HH:MM" (24-hour) to "11 AM" / "9:30 AM". Minutes are omitted when zero. */
export function formatTime(hhmm: string): string {
  const [h, m] = hhmm.split(":").map(Number);
  const suffix = h >= 12 ? "PM" : "AM";
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return m ? `${h12}:${String(m).padStart(2, "0")} ${suffix}` : `${h12} ${suffix}`;
}

/** Weekdays (0 = Monday) to "All week days", "Mon–Fri", "Mon–Wed, Fri" or "Mon, Tue". */
export function formatDays(days: number[]): string {
  const sorted = [...new Set(days)].filter((d) => d >= 0 && d <= 6).sort((a, b) => a - b);
  if (sorted.length === 7) return "All week days";
  const parts: string[] = [];
  let i = 0;
  while (i < sorted.length) {
    let j = i;
    while (j + 1 < sorted.length && sorted[j + 1] === sorted[j] + 1) j++;
    if (j - i >= 2) {
      parts.push(`${DAY_NAMES[sorted[i]]}${EN_DASH}${DAY_NAMES[sorted[j]]}`);
    } else {
      for (let k = i; k <= j; k++) parts.push(DAY_NAMES[sorted[k]]);
    }
    i = j + 1;
  }
  return parts.join(", ");
}

/** One display line per group, or ["No set hours"] when empty. */
export function formatAvailability(groups?: AvailabilityGroup[] | null): string[] {
  if (!groups || groups.length === 0) return ["No set hours"];
  return groups.map(
    (g) => `${formatDays(g.days)} ${formatTime(g.start)}${EN_DASH}${formatTime(g.end)}`,
  );
}
