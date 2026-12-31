/** Returns the earliest YYYY-MM-DD date in the list, or null if empty. */
export function firstAvailable(available: string[]): string | null {
  if (available.length === 0) return null;
  // YYYY-MM-DD strings sort chronologically as plain strings.
  return available.reduce((min, d) => (d < min ? d : min));
}
