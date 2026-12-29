import { apiRequest } from "./client";

export type DurationOption = 15 | 30 | 45 | 60;

export interface PublicTenant {
  name: string;
  timezone: string;
  tenant_slug?: string;
}

export interface PublicService {
  id: string;
  name: string;
  description: string;
  image_url?: string | null;
  durations: DurationOption[];
  price: number | string;
  booking_type?: "free" | "prepay";
  session_type: "in_person" | "online";
}

export interface SlotsResponse {
  timezone: string;
  date: string;
  duration: number;
  slots: string[];
}

export interface BookingRequest {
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
}

const base = (slug: string) => `/public/tenants/${encodeURIComponent(slug)}`;

export function getTenant(slug: string, signal?: AbortSignal): Promise<PublicTenant> {
  return apiRequest<PublicTenant>(base(slug), { signal });
}

export function listPublicServices(slug: string, signal?: AbortSignal): Promise<PublicService[]> {
  return apiRequest<PublicService[]>(`${base(slug)}/services`, { signal });
}

export function getPublicService(
  slug: string,
  serviceId: string,
  signal?: AbortSignal,
): Promise<PublicService> {
  return apiRequest<PublicService>(`${base(slug)}/services/${encodeURIComponent(serviceId)}`, {
    signal,
  });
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

/** Creates a booking; resolves with the 201 response body. */
export function createBooking(slug: string, input: BookingRequest): Promise<BookingResponse> {
  return apiRequest<BookingResponse>(`${base(slug)}/bookings`, { method: "POST", body: input });
}
