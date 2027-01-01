import fc from "fast-check";
import { describe, expect, it } from "vitest";
import type { ManageDetails, ManageReason } from "@/api/manageApi";
import { actionOpens, contactLine, reasonText, viewModel } from "./manageView";

// Feature: manage-booking-emails, Property 25: Manage page view model
// **Validates: Requirements 16.3, 16.4, 16.9, 16.10**

const maybeText = fc.option(fc.stringMatching(/^[A-Za-z0-9+][A-Za-z0-9+@.() -]{0,19}$/), { nil: null });

const detailsArb = fc
  .record({
    status: fc.constantFrom("confirmed", "pending", "cancelled"),
    can_cancel: fc.boolean(),
    can_reschedule: fc.boolean(),
    reason: fc.option(fc.constantFrom<ManageReason>("cancelled", "past", "cutoff", "unavailable"), { nil: null }),
    cutoff_hours: fc.integer({ min: 0, max: 720 }),
    hasLinks: fc.boolean(),
    phone: maybeText,
    email: maybeText,
    name: fc.stringMatching(/^[A-Za-z]{1,12}$/),
  })
  .map(
    (r) =>
      ({
        status: r.status,
        can_cancel: r.can_cancel,
        can_reschedule: r.can_reschedule,
        reason: r.reason,
        cutoff_hours: r.cutoff_hours,
        calendar_links: r.hasLinks ? { google: "https://g", outlook: "https://o", ics: "https://i" } : null,
        tenant: { name: r.name, business_phone: r.phone, business_email: r.email },
      }) as unknown as ManageDetails,
  );

describe("Property 25: manage page view model", () => {
  it("flags follow status, links and can_* values", () => {
    fc.assert(
      fc.property(detailsArb, (d) => {
        const vm = viewModel(d);
        expect(vm.showCalendar).toBe(d.status !== "cancelled" && d.calendar_links !== null);
        expect(vm.showReschedule).toBe(d.can_reschedule);
        expect(vm.showCancel).toBe(d.can_cancel);
      }),
      { numRuns: 100 },
    );
  });

  it("reason and contact line appear only when both actions are unavailable", () => {
    fc.assert(
      fc.property(detailsArb, (d) => {
        const vm = viewModel(d);
        if (d.can_cancel || d.can_reschedule) {
          expect(vm.reasonText).toBeNull();
          expect(vm.contactLine).toBeNull();
        } else {
          expect(vm.reasonText).toBe(reasonText(d.reason, d.cutoff_hours));
          expect(vm.contactLine).toBe(contactLine(d.tenant));
          if (d.reason) expect(vm.reasonText).not.toBeNull();
        }
      }),
      { numRuns: 100 },
    );
  });

  it("contact line contains exactly the existing phone and email", () => {
    fc.assert(
      fc.property(maybeText, maybeText, (phone, email) => {
        const line = contactLine({ name: "Acme", business_phone: phone, business_email: email });
        if (!phone && !email) {
          expect(line).toBeNull();
          return;
        }
        expect(line).not.toBeNull();
        expect(line!.includes(phone ?? "\u0000")).toBe(!!phone);
        expect(line!.includes(email ?? "\u0000")).toBe(!!email);
      }),
      { numRuns: 100 },
    );
  });

  it("?action opens the matching view exactly when its flag is true", () => {
    fc.assert(
      fc.property(detailsArb, (d) => {
        expect(actionOpens("cancel", d)).toBe(d.can_cancel ? "cancel" : null);
        expect(actionOpens("reschedule", d)).toBe(d.can_reschedule ? "reschedule" : null);
        expect(actionOpens(null, d)).toBeNull();
        expect(actionOpens("other", d)).toBeNull();
      }),
      { numRuns: 100 },
    );
  });
});

