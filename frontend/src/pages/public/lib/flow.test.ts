import { describe, expect, it } from "vitest";
import { initialStep, nextStep, type Step } from "./flow";

describe("flow", () => {
  it("initialStep depends on provider count", () => {
    expect(initialStep([])).toBe("empty");
    expect(initialStep([{ id: "a" }])).toBe("service");
    expect(initialStep([{ id: "a" }, { id: "b" }])).toBe("provider");
  });

  it("nextStep follows the fixed order", () => {
    const order: Step[] = ["provider", "service", "duration", "slot", "details", "confirmation"];
    for (let i = 0; i < order.length - 1; i++) {
      expect(nextStep(order[i])).toBe(order[i + 1]);
    }
    expect(nextStep("confirmation")).toBe("confirmation");
    expect(nextStep("empty")).toBe("empty");
  });
});
