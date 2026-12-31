import { describe, it, expect } from "vitest";
import fc from "fast-check";
import { initialStep, nextStep, type Step } from "./flow";

// Feature: provider-services-pricing, Property 22: Initial flow step
// **Validates: Requirements 8.1, 8.2, 8.8**
describe("Feature: provider-services-pricing, Property 22: Initial flow step", () => {
  const providers = fc.array(fc.record({ id: fc.uuid() }), { maxLength: 20 });

  it("initialStep is empty/service/provider for 0/1/many providers", () => {
    fc.assert(
      fc.property(providers, (list) => {
        const expected: Step = list.length === 0 ? "empty" : list.length === 1 ? "service" : "provider";
        expect(initialStep(list)).toBe(expected);
      }),
      { numRuns: 100 },
    );
  });

  it("nextStep follows the fixed order and terminal steps stay put", () => {
    const order: Step[] = ["provider", "service", "duration", "slot", "details", "confirmation"];
    fc.assert(
      fc.property(fc.constantFrom<Step>(...order, "empty"), (s) => {
        const i = order.indexOf(s);
        const expected: Step = i < 0 || i === order.length - 1 ? s : order[i + 1];
        expect(nextStep(s)).toBe(expected);
      }),
      { numRuns: 100 },
    );
  });
});
