import { apiRequest } from "./client";

export type DurationOption = 15 | 30 | 45 | 60 | 90 | 120;
export const DURATION_OPTIONS: DurationOption[] = [15, 30, 45, 60, 90, 120];

/** Price is a decimal string (for example "30.00") to avoid float rounding. */
export interface DurationPrice {
  duration_minutes: DurationOption;
  price: string;
  /** Hide this price from public pages. Defaults to false. */
  hide_price?: boolean;
}

export type BookingType = "free" | "prepay";

export interface Service {
  id: string;
  provider_id: string;
  name: string;
  description: string;
  image_url?: string | null;
  session_type: "in_person" | "online";
  meeting_link?: string | null;
  location?: string | null;
  booking_type: BookingType;
  payment_url?: string | null;
  duration_prices: DurationPrice[];
  active: boolean;
}

export type ServiceInput = Omit<Service, "id" | "active">;

export function listServices(providerId?: string, signal?: AbortSignal): Promise<Service[]> {
  const qs = providerId ? `?provider_id=${encodeURIComponent(providerId)}` : "";
  return apiRequest<Service[]>(`/admin/services${qs}`, { signal });
}

export function createService(input: ServiceInput): Promise<Service> {
  return apiRequest<Service>("/admin/services", { method: "POST", body: input });
}

export function updateService(id: string, input: ServiceInput): Promise<Service> {
  return apiRequest<Service>(`/admin/services/${encodeURIComponent(id)}`, {
    method: "PUT",
    body: input,
  });
}

export function deactivateService(id: string): Promise<Service> {
  return apiRequest<Service>(`/admin/services/${encodeURIComponent(id)}/deactivate`, {
    method: "POST",
  });
}

export function activateService(id: string): Promise<Service> {
  return apiRequest<Service>(`/admin/services/${encodeURIComponent(id)}/activate`, {
    method: "POST",
  });
}
