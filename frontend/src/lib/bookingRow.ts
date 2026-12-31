import { bookingTypeLabel, formatPrice } from "./format";

export const MISSING = "—";

export interface BookingRowInput {
  id: string;
  provider_name?: string | null;
  service_name: string | null;
  booking_type?: "free" | "prepay" | null;
  duration_minutes?: number;
  price?: string | number;
  currency?: string;
  customer_name: string;
  customer_email: string;
  customer_phone: string;
  start_datetime: string;
  status: string;
}

export interface BookingRow {
  id: string;
  providerName: string;
  serviceName: string;
  duration: string;
  price: string;
  /** Empty string when the booking has no type (no label shown). */
  bookingType: string;
  customerName: string;
  email: string;
  phone: string;
  startTime: string;
  status: string;
}

/** Badge color classes (light + dark) for a booking status. */
export function statusBadgeClass(status: string): string {
  switch (status) {
    case "pending":
      return "bg-amber-100 text-amber-900 border-amber-300 dark:bg-amber-900/30 dark:text-amber-200 dark:border-amber-700";
    case "confirmed":
      return "bg-green-100 text-green-900 border-green-300 dark:bg-green-900/30 dark:text-green-200 dark:border-green-700";
    case "cancelled":
      return "bg-muted text-muted-foreground border-border";
    default:
      return "";
  }
}

/** Start time as local date and time in the tenant timezone, e.g. "Mar 10, 2025, 9:30 AM". */
export function formatBookingStart(iso: string, tz: string): string {
  return new Intl.DateTimeFormat("en-US", {
    timeZone: tz,
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(iso));
}

/** Pure view model for one admin bookings table row. */
export function toBookingRow(b: BookingRowInput, tz: string): BookingRow {
  return {
    id: b.id,
    providerName: b.provider_name || MISSING,
    serviceName: b.service_name || MISSING,
    duration: b.duration_minutes == null ? MISSING : `${b.duration_minutes} min`,
    price: b.price == null ? MISSING : formatPrice(b.price, b.currency),
    bookingType: b.booking_type ? bookingTypeLabel(b.booking_type) : "",
    customerName: b.customer_name,
    email: b.customer_email,
    phone: b.customer_phone,
    startTime: formatBookingStart(b.start_datetime, tz),
    status: b.status,
  };
}
