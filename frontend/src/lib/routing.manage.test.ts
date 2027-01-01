import { describe, it } from "vitest";
import fc from "fast-check";
import { classifyLocation } from "./routing";

// Feature: manage-booking-emails, Property 28: Route classification
describe("Property 28: route classification", () => {
  const chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-".split("");
  const token = fc.array(fc.constantFrom(...chars), { minLength: 1, maxLength: 64 }).map((a) => a.join(""));

  it("classifies /manage/{token} as manage and keeps other kinds", () => {
    // **Validates: Requirements 19.3**
    fc.assert(
      fc.property(token, fc.boolean(), (t, slash) => {
        const s = slash ? "/" : "";
        return (
          classifyLocation({ pathname: `/manage/${t}${s}`, search: "" }) === "manage" &&
          classifyLocation({ pathname: `/book/${t}${s}`, search: "" }) === "booking" &&
          classifyLocation({ pathname: `/admin/${t}`, search: "" }) === "admin" &&
          classifyLocation({ pathname: "/", search: "" }) === "landing" &&
          classifyLocation({ pathname: "/", search: `?t=${t}` }) === "booking"
        );
      }),
      { numRuns: 100 },
    );
  });
});
