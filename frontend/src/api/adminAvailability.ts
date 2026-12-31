import { apiRequest } from "./client";
import type { WeeklyWindow } from "./adminProviders";

export type { WeeklyWindow };

export type EntryType = "blocked" | "available";

export interface AvailabilityEntry {
  id: string;
  provider_id: string;
  date: string;
  start_time: string;
  end_time: string;
  type: EntryType;
}

export interface AvailabilityEntryInput {
  provider_id: string;
  date: string;
  start_time: string;
  end_time: string;
  type: EntryType;
}

export function listAvailability(
  providerId: string,
  signal?: AbortSignal,
): Promise<AvailabilityEntry[]> {
  return apiRequest<AvailabilityEntry[]>(
    `/admin/availability?provider_id=${encodeURIComponent(providerId)}`,
    { signal },
  );
}

export function createAvailability(input: AvailabilityEntryInput): Promise<AvailabilityEntry> {
  return apiRequest<AvailabilityEntry>("/admin/availability", { method: "POST", body: input });
}

export function deleteAvailability(id: string): Promise<void> {
  return apiRequest<void>(`/admin/availability/${encodeURIComponent(id)}`, { method: "DELETE" });
}
