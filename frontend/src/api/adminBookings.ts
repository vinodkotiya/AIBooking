import { apiRequest } from "./client";

export type BookingStatus = "confirmed" | "pending" | "cancelled";

export interface AdminBooking {
  id: string;
  provider_id?: string | null;
  provider_name?: string | null;
  service_id: string;
  service_name: string | null;
  booking_type?: "free" | "prepay" | null;
  duration_minutes?: number;
  price?: string | number;
  currency?: string;
  customer_name: string;
  customer_email: string;
  customer_phone: string;
  start_datetime: string;
  end_datetime: string;
  status: BookingStatus;
}

export interface AdminBookingsResponse {
  timezone: string;
  bookings: AdminBooking[];
}

export function listBookings(
  status?: BookingStatus,
  signal?: AbortSignal,
  providerId?: string,
): Promise<AdminBookingsResponse> {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (providerId) params.set("provider_id", providerId);
  const q = params.toString();
  return apiRequest<AdminBookingsResponse>(`/admin/bookings${q ? `?${q}` : ""}`, { signal });
}

export function confirmBooking(id: string): Promise<AdminBooking> {
  return apiRequest<AdminBooking>(`/admin/bookings/${encodeURIComponent(id)}/confirm`, {
    method: "POST",
  });
}

export interface RemindResponse {
  sent: boolean;
  last_reminded_at: string;
}

export function remindBooking(id: string): Promise<RemindResponse> {
  return apiRequest<RemindResponse>(`/admin/bookings/${encodeURIComponent(id)}/remind`, {
    method: "POST",
  });
}

export function cancelBooking(id: string): Promise<unknown> {
  return apiRequest<unknown>(`/admin/bookings/${encodeURIComponent(id)}/cancel`, {
    method: "POST",
  });
}
