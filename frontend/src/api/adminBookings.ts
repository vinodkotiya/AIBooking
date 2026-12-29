import { apiRequest } from "./client";

export type BookingStatus = "confirmed" | "pending" | "cancelled";

export interface AdminBooking {
  id: string;
  service_id: string;
  service_name: string;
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
): Promise<AdminBookingsResponse> {
  const qs = status ? `?status=${encodeURIComponent(status)}` : "";
  return apiRequest<AdminBookingsResponse>(`/admin/bookings${qs}`, { signal });
}

export function cancelBooking(id: string): Promise<unknown> {
  return apiRequest<unknown>(`/admin/bookings/${encodeURIComponent(id)}/cancel`, {
    method: "POST",
  });
}
