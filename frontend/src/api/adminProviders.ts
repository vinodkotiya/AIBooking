import { apiRequest } from "./client";

export interface WeeklyWindow {
  weekday: number;
  start: string;
  end: string;
}

export interface Provider {
  id: string;
  name: string;
  image_url?: string | null;
  description?: string;
  buffer_minutes?: number;
  weekly_hours?: WeeklyWindow[];
  contact_email?: string | null;
  contact_phone?: string | null;
  active: boolean;
  service_count?: number;
  display_order?: number;
  booking_count?: number;
}

export interface ProviderInput {
  name: string;
  image_url?: string | null;
  description?: string;
  buffer_minutes?: number;
  weekly_hours?: WeeklyWindow[];
  contact_email?: string | null;
  contact_phone?: string | null;
  display_order?: number;
  booking_count?: number;
}

export function listProviders(signal?: AbortSignal): Promise<Provider[]> {
  return apiRequest<Provider[]>("/admin/providers", { signal });
}

export function getProvider(id: string, signal?: AbortSignal): Promise<Provider> {
  return apiRequest<Provider>(`/admin/providers/${encodeURIComponent(id)}`, { signal });
}

export function createProvider(input: ProviderInput): Promise<Provider> {
  return apiRequest<Provider>("/admin/providers", { method: "POST", body: input });
}

export function updateProvider(id: string, input: ProviderInput): Promise<Provider> {
  return apiRequest<Provider>(`/admin/providers/${encodeURIComponent(id)}`, {
    method: "PUT",
    body: input,
  });
}

export function deactivateProvider(id: string): Promise<Provider> {
  return apiRequest<Provider>(`/admin/providers/${encodeURIComponent(id)}/deactivate`, {
    method: "POST",
  });
}

export function activateProvider(id: string): Promise<Provider> {
  return apiRequest<Provider>(`/admin/providers/${encodeURIComponent(id)}/activate`, {
    method: "POST",
  });
}
