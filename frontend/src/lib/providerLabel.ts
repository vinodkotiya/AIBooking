export const DEFAULT_PROVIDER_LABEL = "Provider";

/** Lowercase form used inside sentences. Falls back to the default label. */
export function lower(label?: string | null): string {
  const l = (label ?? "").trim();
  return (l || DEFAULT_PROVIDER_LABEL).toLowerCase();
}

/** "a consultant" / "an advisor". Vowels are A, E, I, O, U. */
export function withArticle(label?: string | null): string {
  const l = lower(label);
  return `${/^[aeiou]/.test(l) ? "an" : "a"} ${l}`;
}

/** Adds "s" unless the label already ends in "s" or "S". Irregular plurals are not handled. */
export function pluralize(label?: string | null): string {
  const l = (label ?? "").trim() || DEFAULT_PROVIDER_LABEL;
  return /s$/i.test(l) ? l : `${l}s`;
}
