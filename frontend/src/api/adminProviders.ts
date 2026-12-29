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
  weekly_hours?: WeeklyWindow[];
}

export interface ProviderInput {
  name: string;
  image_url?: string | null;
}

export function listProviders(signal?: AbortSignal): Promise<Provider[]> {
  return apiRequest<Provider[]>("/admin/providers", { signal });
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

export function deleteProvider(id: string): Promise<void> {
  return apiRequest<void>(`/admin/providers/${encodeURIComponent(id)}`, { method: "DELETE" });
}
