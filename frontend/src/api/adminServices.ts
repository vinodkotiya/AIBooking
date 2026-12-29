import { apiRequest } from "./client";

export type DurationOption = 15 | 30 | 45 | 60;
export const DURATION_OPTIONS: DurationOption[] = [15, 30, 45, 60];

export interface Service {
  id: string;
  name: string;
  description: string;
  image_url?: string | null;
  durations: DurationOption[];
  buffer_minutes: number;
  price: number | string;
  booking_type: "free" | "prepay";
  session_type: "in_person" | "online";
  meeting_link?: string | null;
  location?: string | null;
  payment_url?: string | null;
  provider_id?: string | null;
  active: boolean;
}

export type ServiceInput = Omit<Service, "id" | "active">;

export function listServices(signal?: AbortSignal): Promise<Service[]> {
  return apiRequest<Service[]>("/admin/services", { signal });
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
