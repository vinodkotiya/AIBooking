import { describe, it, expect } from "vitest";
import fc from "fast-check";
import { resolveFlow } from "./flow";

// Feature: booking-cards-availability, Property 10: Flow resolution from counts
// **Validates: Requirements 5.1, 5.3, 5.4, 5.5, 5.6**
describe("Feature: booking-cards-availability, Property 10: Flow resolution from counts", () => {
  const providerCount = fc.integer({ min: 1, max: 50 });
  const serviceCount = fc.option(fc.integer({ min: 0, max: 50 }), { nil: null });

  it("includes provider iff count > 1, omits service iff exactly one, and picks the right Back target", () => {
    fc.assert(
      fc.property(providerCount, serviceCount, (pc, sc) => {
        const plan = resolveFlow({ providerCount: pc, serviceCount: sc });
        expect(plan.steps.includes("provider")).toBe(pc > 1);
        expect(plan.steps.includes("service")).toBe(sc !== 1);
        expect(plan.skipService).toBe(sc === 1);
        const showsService = plan.steps.includes("service");
        const expectedBack = showsService ? "service" : pc > 1 ? "provider" : null;
        expect(plan.backFromDuration).toBe(expectedBack);
        expect(plan.steps).toContain("duration");
        expect(plan.steps).toContain("slot");
        expect(plan.steps).toContain("details");
      }),
      { numRuns: 100 },
    );
  });

  it("keeps the service step while the service count is not loaded", () => {
    fc.assert(
      fc.property(providerCount, (pc) => {
        const plan = resolveFlow({ providerCount: pc, serviceCount: null });
        expect(plan.steps).toContain("service");
        expect(plan.skipService).toBe(false);
        expect(plan.backFromDuration).toBe("service");
      }),
      { numRuns: 100 },
    );
  });
});
