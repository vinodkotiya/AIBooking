import { apiRequest } from "./client";
import type { TenantTheme } from "@/theme";

export interface Tenant {
  id: string;
  name: string;
  tenant_slug: string;
  timezone: string;
  /** ISO 4217 code. The server defaults to "CAD" when absent. */
  currency: string;
  theme: TenantTheme;
  /** Singular provider noun; the server defaults to "Provider". */
  provider_label?: string;
  logo_url?: string | null;
  notification_email?: string | null;
}

export interface TenantInput {
  provider_label?: string;
  name?: string;
  timezone?: string;
  currency?: string;
  theme?: TenantTheme;
  notification_email?: string | null;
}

export function getTenant(signal?: AbortSignal): Promise<Tenant> {
  return apiRequest<Tenant>("/admin/tenant", { signal });
}

export function updateTenant(input: TenantInput): Promise<Tenant> {
  return apiRequest<Tenant>("/admin/tenant", { method: "PUT", body: input });
}
