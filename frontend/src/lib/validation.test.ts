import { describe, it, expect } from "vitest";
import fc from "fast-check";
import { validateBookingForm } from "./validation";

// Feature: multi-tenant-booking-mvp, Property 8: Booking form validation
// **Validates: Requirements 5.2, 5.3**

// Text with ordinary whitespace only (JS trim() and Python strip() disagree on
// exotic whitespace such as \x1c-\x1f, \x85 and \ufeff, so those are excluded).
const textChar = fc.constantFrom(
  ..."abcXYZ019 \t\n+-().,é".split(""),
);
const text = fc.array(textChar, { maxLength: 12 }).map((c) => c.join(""));
const blank = fc.array(fc.constantFrom(" ", "\t", "\n"), { maxLength: 4 }).map((c) => c.join(""));

const label = fc.stringMatching(/^[a-z][a-z0-9]{0,8}$/);
const validEmail = fc
  .tuple(
    fc.stringMatching(/^[a-z0-9]{1,10}$/),
    fc.array(label, { minLength: 1, maxLength: 2 }),
    fc.constantFrom("com", "org", "net", "io"),
  )
  .map(([l, d, t]) => `${l}@${d.join(".")}.${t}`);

const invalidEmail = fc.oneof(
  fc.constant(""),
  fc.constantFrom("plain", "a@b", "@b.com", "a@", "a b@c.com", "a@@b.com", "a@b..com", "a@.com"),
  fc.stringMatching(/^[a-z0-9]{1,10}$/), // no "@"
);

const emailArb = fc.oneof(
  validEmail.map((e) => ({ e, ok: true })),
  invalidEmail.map((e) => ({ e, ok: false })),
);

describe("validateBookingForm", () => {
  it("Property 8: valid iff name non-empty, email valid, phone non-empty; one error per failing field", () => {
    fc.assert(
      fc.property(
        fc.oneof(text, blank),
        emailArb,
        fc.oneof(text, blank),
        (name, email, phone) => {
          const errors = validateBookingForm({ name, email: email.e, phone });
          const nameOk = name.trim() !== "";
          const phoneOk = phone.trim() !== "";
          expect("name" in errors).toBe(!nameOk);
          expect("email" in errors).toBe(!email.ok);
          expect("phone" in errors).toBe(!phoneOk);
          const accepted = nameOk && email.ok && phoneOk;
          expect(Object.keys(errors).length === 0).toBe(accepted);
        },
      ),
      { numRuns: 200 },
    );
  });
});
