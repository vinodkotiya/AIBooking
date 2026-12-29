import { apiRequest } from "./client";
import type { WeeklyWindow } from "./adminProviders";

export type { WeeklyWindow };

export type EntryType = "blocked" | "available";
export type ResourceKind = "service" | "provider";

export interface AvailabilityEntry {
  id: string;
  service_id?: string | null;
  provider_id?: string | null;
  date: string;
  start_time: string;
  end_time: string;
  type: EntryType;
}

export interface AvailabilityEntryInput {
  service_id?: string;
  provider_id?: string;
  date: string;
  start_time: string;
  end_time: string;
  type: EntryType;
}

export function saveWeeklyHours(
  kind: ResourceKind,
  id: string,
  weekly_hours: WeeklyWindow[],
): Promise<unknown> {
  const base = kind === "service" ? "services" : "providers";
  return apiRequest(`/admin/${base}/${encodeURIComponent(id)}/weekly-hours`, {
    method: "PUT",
    body: { weekly_hours },
  });
}

export function listAvailability(signal?: AbortSignal): Promise<AvailabilityEntry[]> {
  return apiRequest<AvailabilityEntry[]>("/admin/availability", { signal });
}

export function createAvailability(input: AvailabilityEntryInput): Promise<AvailabilityEntry> {
  return apiRequest<AvailabilityEntry>("/admin/availability", { method: "POST", body: input });
}

export function deleteAvailability(id: string): Promise<void> {
  return apiRequest<void>(`/admin/availability/${encodeURIComponent(id)}`, { method: "DELETE" });
}
