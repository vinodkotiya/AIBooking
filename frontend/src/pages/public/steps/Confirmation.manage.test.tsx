// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import fc from "fast-check";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { BookingResponse } from "../../../api/publicApi";
import { Confirmation } from "./Confirmation";

afterEach(cleanup);

const booking: BookingResponse = {
  id: "b1",
  service_id: "s1",
  service_name: "Massage",
  provider_id: "p1",
  provider_name: "Ann",
  price: "30.00",
  currency: "USD",
  duration_minutes: 45,
  start_datetime: "2025-03-03T10:30:00-05:00",
  end_datetime: "2025-03-03T11:15:00-05:00",
  timezone: "America/Toronto",
  duration: 45,
  status: "confirmed",
  payment_url: null,
  session_type: "in_person",
  location: "Main St",
};

const links = {
  google: "https://calendar.google.com/x",
  outlook: "https://outlook.live.com/x",
  ics: "https://booking.test/manage/abc?action=ics",
};

function renderIt(props: Partial<React.ComponentProps<typeof Confirmation>>) {
  return render(
    <MemoryRouter>
      <Confirmation booking={booking} {...props} />
    </MemoryRouter>,
  );
}

const tokenArb = fc.stringMatching(/^[A-Za-z0-9_-]{43}$/);
const emailArb = fc
  .tuple(fc.stringMatching(/^[a-z0-9]{1,10}$/), fc.stringMatching(/^[a-z0-9]{1,10}$/))
  .map(([a, b]) => `${a}@${b}.com`);

describe("Confirmation manage data", () => {
  // Feature: manage-booking-emails, Property 26: Confirmation screen content
  // **Validates: Requirements 17.1, 17.2, 17.5, 17.6**
  it(
    "Property 26: manage parts appear exactly when token/links exist",
    () => {
      fc.assert(
        fc.property(
          fc.option(tokenArb, { nil: null }),
          fc.boolean(),
          emailArb,
          (token, withLinks, email) => {
            const { container, unmount } = renderIt({
              manageToken: token,
              calendarLinks: withLinks ? links : null,
              customerEmail: email,
              onBookAnother: () => {},
            });
            expect(container.textContent).toContain(`A confirmation email has been sent to ${email}`);
            expect(container.textContent).toContain("Massage");
            const calendar = container.querySelector('[data-testid="calendar-buttons"]');
            expect(calendar !== null).toBe(token !== null && withLinks);
            const manage = screen.queryByText("Cancel or reschedule")?.closest("a");
            if (token) {
              expect(manage?.getAttribute("href")).toBe(`/manage/${token}`);
            } else {
              expect(manage ?? null).toBeNull();
            }
            const controls = container.querySelectorAll("a, button");
            expect(controls.length).toBeGreaterThan(0);
            controls.forEach((el) => {
              const own = el.className.includes("min-h-11");
              const parentAsChild = el.parentElement?.className.includes("min-h-11");
              expect(own || parentAsChild).toBe(true);
            });
            unmount();
          },
        ),
        { numRuns: 50 },
      );
    },
    60_000,
  );

  it("Book another appointment calls onBookAnother", () => {
    const onBookAnother = vi.fn();
    renderIt({ onBookAnother });
    fireEvent.click(screen.getByText("Book another appointment"));
    expect(onBookAnother).toHaveBeenCalledTimes(1);
  });

  it("null manage data hides manage parts but keeps the summary", () => {
    const { container } = renderIt({ manageToken: null, calendarLinks: null, customerEmail: null });
    expect(container.querySelector('[data-testid="calendar-buttons"]')).toBeNull();
    expect(screen.queryByText("Cancel or reschedule")).toBeNull();
    expect(screen.queryByText(/confirmation email has been sent/)).toBeNull();
    expect(container.textContent).toContain("Massage");
    expect(container.textContent).toContain("Ann");
  });
});
