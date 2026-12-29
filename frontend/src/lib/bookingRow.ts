export interface BookingRowInput {
  id: string;
  service_name: string;
  customer_name: string;
  customer_email: string;
  customer_phone: string;
  start_datetime: string;
  status: string;
}

export interface BookingRow {
  id: string;
  serviceName: string;
  customerName: string;
  email: string;
  phone: string;
  startTime: string;
  status: string;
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
    serviceName: b.service_name,
    customerName: b.customer_name,
    email: b.customer_email,
    phone: b.customer_phone,
    startTime: formatBookingStart(b.start_datetime, tz),
    status: b.status,
  };
}
