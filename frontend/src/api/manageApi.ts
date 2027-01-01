import { API_BASE_URL, apiRequest, buildUrl } from "./client";
import type { TenantTheme } from "@/theme";
import type { AvailableDatesResponse, SlotsResponse } from "./publicApi";

export type ManageReason = "cancelled" | "past" | "cutoff" | "unavailable";

export interface CalendarLinks {
  google: string;
  outlook: string;
  ics: string;
}

export interface ManageDetails {
  booking_ref: string;
  status: "confirmed" | "pending" | "cancelled";
  /** Tenant-timezone ISO with offset. */
  start_datetime: string;
  end_datetime: string;
  timezone: string;
  timezone_abbr: string;
  duration_minutes: number;
  service_name: string;
  provider_name: string;
  session_type: "in_person" | "online";
  location: string | null;
  map_url: string | null;
  meeting_link: string | null;
  price: string | null;
  hide_price: boolean;
  currency: string;
  payment_url: string | null;
  customer_name: string;
  customer_email_masked: string;
  tenant: {
    name: string;
    slug: string;
    logo_url: string | null;
    theme: TenantTheme;
    business_phone: string | null;
    business_email: string | null;
    provider_label: string;
  };
  cutoff_hours: number;
  can_cancel: boolean;
  can_reschedule: boolean;
  reason: ManageReason | null;
  reschedule_count: number;
  /** Null for cancelled bookings. */
  calendar_links: CalendarLinks | null;
  book_again_path: string;
}

export interface ManageLinksResponse {
  message: string;
  email?: string;
}

const base = (token: string) => `/public/manage/${encodeURIComponent(token)}`;

export function getManage(token: string, signal?: AbortSignal): Promise<ManageDetails> {
  return apiRequest<ManageDetails>(base(token), { signal });
}

export function cancelManage(token: string): Promise<ManageDetails> {
  return apiRequest<ManageDetails>(`${base(token)}/cancel`, { method: "POST" });
}

export function getManageDates(
  token: string,
  from?: string,
  days?: number,
  signal?: AbortSignal,
): Promise<AvailableDatesResponse> {
  const query: Record<string, string | number> = {};
  if (from !== undefined) query.from = from;
  if (days !== undefined) query.days = days;
  return apiRequest<AvailableDatesResponse>(`${base(token)}/available-dates`, { query, signal });
}

export function getManageSlots(
  token: string,
  date: string,
  signal?: AbortSignal,
): Promise<SlotsResponse> {
  return apiRequest<SlotsResponse>(`${base(token)}/slots`, { query: { date }, signal });
}

export function rescheduleManage(token: string, startIso: string): Promise<ManageDetails> {
  return apiRequest<ManageDetails>(`${base(token)}/reschedule`, {
    method: "POST",
    body: { start_datetime: startIso },
  });
}

/** Absolute-or-relative URL (same base as apiRequest) that downloads the .ics file. */
export function icsDownloadUrl(token: string): string {
  return buildUrl(`${base(token)}/calendar.ics`, undefined, API_BASE_URL);
}

export function requestManageLinks(slug: string, email: string): Promise<ManageLinksResponse> {
  return apiRequest<ManageLinksResponse>(
    `/public/tenants/${encodeURIComponent(slug)}/manage-links`,
    { method: "POST", body: { email } },
  );
}
