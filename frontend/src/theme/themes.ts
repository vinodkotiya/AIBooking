export const TENANT_THEMES = ["neutral", "wellness", "warm"] as const;
export type TenantTheme = (typeof TENANT_THEMES)[number];

export function resolveTenantTheme(value: unknown): TenantTheme {
  return (TENANT_THEMES as readonly unknown[]).includes(value)
    ? (value as TenantTheme)
    : "neutral";
}
