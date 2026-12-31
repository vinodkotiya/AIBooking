import { describe, expect, it } from "vitest";
import fc from "fast-check";
import { renderConfirmation } from "./confirmation";
import type { BookingResponse } from "../api/publicApi";

const base: BookingResponse = {
  id: "1",
  service_id: "s",
  service_name: "Massage",
  provider_id: "p",
  provider_name: "Dr Ann",
  price: "25.00",
  currency: "USD",
  duration_minutes: 30,
  start_datetime: "2025-03-03T10:30:00-05:00",
  end_datetime: "2025-03-03T11:00:00-05:00",
  timezone: "America/New_York",
  duration: 30,
  status: "confirmed",
  payment_url: null,
  session_type: "online",
  meeting_link: "https://meet.example.com/x",
  location: null,
};

describe("renderConfirmation", () => {
  it("renders local date/time in tenant timezone", () => {
    const v = renderConfirmation(base);
    expect(v.serviceName).toBe("Massage");
    expect(v.date).toContain("March 3, 2025");
    expect(v.time).toBe("10:30 AM");
    expect(v.durationLabel).toBe("30 min");
  });

  // Feature: multi-tenant-booking-mvp, Property 12: Confirmation content
  // **Validates: Requirements 7.5, 7.6, 7.7**
  it("Property 12: Confirmation content", () => {
    const timezones = [
      "UTC",
      "America/New_York",
      "Europe/London",
      "Asia/Kolkata",
      "Australia/Sydney",
      "Pacific/Auckland",
      "America/Los_Angeles",
    ];
    fc.assert(
      fc.property(
        fc.string({ minLength: 1, maxLength: 40 }),
        fc.date({ min: new Date("2020-01-01T00:00:00Z"), max: new Date("2035-12-31T00:00:00Z"), noInvalidDate: true }),
        fc.constantFrom(...timezones),
        fc.constantFrom(15, 30, 45, 60),
        fc.constantFrom<BookingResponse["status"]>("confirmed", "pending", "cancelled"),
        fc.constantFrom<BookingResponse["session_type"]>("online", "in_person"),
        fc.webUrl(),
        fc.string({ minLength: 1, maxLength: 40 }),
        (name, instant, timezone, duration, status, session_type, link, loc) => {
          const v = renderConfirmation({
            ...base,
            service_name: name,
            start_datetime: instant.toISOString(),
            end_datetime: new Date(instant.getTime() + duration * 60000).toISOString(),
            timezone,
            duration,
            status,
            session_type,
            meeting_link: link,
            location: loc,
          });

          // Independent expected local parts in the tenant timezone.
          const parts = Object.fromEntries(
            new Intl.DateTimeFormat("en-US", {
              timeZone: timezone,
              year: "numeric",
              month: "numeric",
              day: "numeric",
              hour: "2-digit",
              minute: "2-digit",
              hourCycle: "h23",
            })
              .formatToParts(instant)
              .map((p) => [p.type, p.value]),
          );
          const h24 = Number(parts.hour);
          const mm = Number(parts.minute);

          expect(v.serviceName).toBe(name);
          expect(v.timezone).toBe(timezone);
          expect(v.status).toBe(status);
          expect(v.durationLabel).toBe(`${duration} min`);
          expect(v.date).toContain(String(Number(parts.day)));
          expect(v.date).toContain(String(Number(parts.year)));

          const m = /^(\d{1,2}):(\d{2})\s(AM|PM)$/.exec(v.time.replace(/\u202f/g, " "));
          expect(m).not.toBeNull();
          const h12 = Number(m![1]);
          const hour = (h12 % 12) + (m![3] === "PM" ? 12 : 0);
          expect(hour).toBe(h24);
          expect(Number(m![2])).toBe(mm);

          if (session_type === "online" && status === "confirmed") {
            expect(v.meetingLink).toBe(link);
          } else {
            expect(v.meetingLink).toBeNull();
          }
          if (session_type === "in_person") {
            expect(v.location).toBe(loc);
          } else {
            expect(v.location).toBeNull();
          }
        },
      ),
      { numRuns: 200 },
    );
  });
});
