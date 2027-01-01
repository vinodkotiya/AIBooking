import { apiRequest } from "./client";
import type { TenantTheme } from "@/theme";

import type { DurationOption } from "./adminServices";

export type { DurationOption };

/** Public duration price; price is null when the provider hides it. */
export interface DurationPrice {
  duration_minutes: DurationOption;
  price: string | null;
  hide_price?: boolean;
}

export interface PublicTenant {
  name: string;
  timezone: string;
  tenant_slug?: string;
  currency: string;
  theme: TenantTheme;
  /** Singular provider noun; absent on older API responses (use "Provider"). */
  provider_label?: string;
  logo_url?: string | null;
}

export interface AvailabilityGroup {
  /** Ascending weekday numbers, 0 = Monday. */
  days: number[];
  start: string;
  end: string;
}

export interface PublicProvider {
  id: string;
  name: string;
  image_url?: string | null;
  description: string;
  /** Absent on older API responses (treated as empty). */
  availability?: AvailabilityGroup[];
  booking_count?: number;
}

export interface PublicService {
  id: string;
  name: string;
  description: string;
  image_url?: string | null;
  duration_prices: DurationPrice[];
  booking_type?: "free" | "prepay";
  session_type: "in_person" | "online";
}

export interface SlotsResponse {
  timezone: string;
  date: string;
  duration: number;
  slots: string[];
}

export interface AvailableDatesResponse {
  timezone: string;
  /** Ascending YYYY-MM-DD calendar dates that have at least one slot. */
  dates: string[];
}

export interface BookingRequest {
  provider_id: string;
  service_id: string;
  start_datetime: string;
  duration: number;
  customer_name: string;
  customer_email: string;
  customer_phone: string;
}

export interface BookingResponse {
  id: string;
  service_id: string;
  service_name: string;
  provider_id: string;
  provider_name: string;
  price: string | null;
  hide_price?: boolean;
  /** Link for paying later (free-type bookings with a price). */
  pay_later_url?: string | null;
  currency: string;
  duration_minutes: DurationOption;
  /** Tenant-timezone ISO with offset. */
  start_datetime: string;
  end_datetime: string;
  timezone: string;
  duration: number;
  status: "confirmed" | "pending" | "cancelled";
  payment_url: string | null;
  session_type: "in_person" | "online";
  /** Present only for confirmed online bookings. */
  meeting_link?: string | null;
  /** Present for in-person bookings. */
  location?: string | null;
  /** Manage-link data; null when the token could not be issued. */
  manage_token?: string | null;
  manage_url?: string | null;
  calendar_links?: { google: string; outlook: string; ics: string } | null;
  booking_ref?: string;
  customer_email?: string;
}

const base = (slug: string) => `/public/tenants/${encodeURIComponent(slug)}`;

export function getTenant(slug: string, signal?: AbortSignal): Promise<PublicTenant> {
  return apiRequest<PublicTenant>(base(slug), { signal });
}

export function listPublicProviders(slug: string, signal?: AbortSignal): Promise<PublicProvider[]> {
  return apiRequest<PublicProvider[]>(`${base(slug)}/providers`, { signal });
}

export function listProviderServices(
  slug: string,
  providerId: string,
  signal?: AbortSignal,
): Promise<PublicService[]> {
  return apiRequest<PublicService[]>(
    `${base(slug)}/providers/${encodeURIComponent(providerId)}/services`,
    { signal },
  );
}

export function getSlots(
  slug: string,
  serviceId: string,
  date: string,
  duration: number,
  signal?: AbortSignal,
): Promise<SlotsResponse> {
  return apiRequest<SlotsResponse>(
    `${base(slug)}/services/${encodeURIComponent(serviceId)}/slots`,
    { query: { date, duration }, signal },
  );
}

export function getAvailableDates(
  slug: string,
  serviceId: string,
  duration: number,
  from?: string,
  days?: number,
  signal?: AbortSignal,
): Promise<AvailableDatesResponse> {
  const query: Record<string, string | number> = { duration };
  if (from !== undefined) query.from = from;
  if (days !== undefined) query.days = days;
  return apiRequest<AvailableDatesResponse>(
    `${base(slug)}/services/${encodeURIComponent(serviceId)}/available-dates`,
    { query, signal },
  );
}

/** Creates a booking; resolves with the 201 response body. */
export function createBooking(slug: string, input: BookingRequest): Promise<BookingResponse> {
  return apiRequest<BookingResponse>(`${base(slug)}/bookings`, { method: "POST", body: input });
}
