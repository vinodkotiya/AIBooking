import { describe, it } from "vitest";
import fc from "fast-check";
import { resolveTenantSlug } from "./tenantSlug";

// Feature: multi-tenant-booking-mvp, Property 1: Tenant slug resolution equivalence
// **Validates: Requirements 1.1, 1.2**

const segment = fc.stringMatching(/^[a-z0-9]{1,12}$/);
const slugArb = fc
  .array(segment, { minLength: 1, maxLength: 4 })
  .map((parts) => parts.join("-"));

describe("resolveTenantSlug", () => {
  it("Property 1: /book/{slug} and /?t={slug} both yield the slug", () => {
    fc.assert(
      fc.property(slugArb, (slug) => {
        const fromPath = resolveTenantSlug({ pathname: `/book/${slug}`, search: "" });
        const fromQuery = resolveTenantSlug({
          pathname: "/",
          search: `?t=${encodeURIComponent(slug)}`,
        });
        return fromPath === slug && fromQuery === slug;
      }),
      { numRuns: 100 },
    );
  });
});
