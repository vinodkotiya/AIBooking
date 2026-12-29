import type { BookingResponse } from "../api/publicApi";

export interface ConfirmationView {
  serviceName: string;
  /** Local date in the tenant timezone, e.g. "Monday, March 3, 2025". */
  date: string;
  /** Local time in the tenant timezone, e.g. "10:30 AM". */
  time: string;
  timezone: string;
  durationLabel: string;
  status: BookingResponse["status"];
  /** Only for online sessions that are confirmed. */
  meetingLink: string | null;
  /** Only for in-person sessions. */
  location: string | null;
}

/** Pure view model for the confirmation screen. */
export function renderConfirmation(b: BookingResponse): ConfirmationView {
  const instant = new Date(b.start_datetime);
  const date = new Intl.DateTimeFormat("en-US", {
    timeZone: b.timezone,
    weekday: "long",
    year: "numeric",
    month: "long",
    day: "numeric",
  }).format(instant);
  const time = new Intl.DateTimeFormat("en-US", {
    timeZone: b.timezone,
    hour: "numeric",
    minute: "2-digit",
  }).format(instant);
  return {
    serviceName: b.service_name,
    date,
    time,
    timezone: b.timezone,
    durationLabel: `${b.duration} min`,
    status: b.status,
    meetingLink:
      b.session_type === "online" && b.status === "confirmed" ? (b.meeting_link ?? null) : null,
    location: b.session_type === "in_person" ? (b.location ?? null) : null,
  };
}
