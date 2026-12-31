import { describe, it, expect } from "vitest";
import fc from "fast-check";
import {
  applyEffectiveMode,
  resolveEffectiveMode,
  type ColorMode,
} from "./colorMode";

// Feature: shadcn-ui-redesign, Property 6: Effective mode resolution and class application
// **Validates: Requirements 3.3, 3.4, 3.5**
describe("Feature: shadcn-ui-redesign, Property 6: Effective mode resolution and class application", () => {
  const modeArb = fc.constantFrom<ColorMode>("light", "dark", "system");
  const classArb = fc.oneof(
    fc.constant("dark"),
    fc.stringMatching(/^[a-z][a-z0-9-]{0,8}$/),
  );

  it("resolves mode and applies the dark class iff effective mode is dark", () => {
    fc.assert(
      fc.property(
        modeArb,
        fc.boolean(),
        fc.array(classArb, { maxLength: 6 }),
        (mode, prefersDark, classes) => {
          const eff = resolveEffectiveMode(mode, prefersDark);
          if (mode === "light" || mode === "dark") expect(eff).toBe(mode);
          else expect(eff === "dark").toBe(prefersDark);

          const el = document.createElement("div");
          classes.forEach((c) => el.classList.add(c));
          const others = classes.filter((c) => c !== "dark").sort();

          applyEffectiveMode(el, eff);

          expect(el.classList.contains("dark")).toBe(eff === "dark");
          const remaining = Array.from(el.classList)
            .filter((c) => c !== "dark")
            .sort();
          expect([...new Set(remaining)]).toEqual([...new Set(others)]);
        },
      ),
      { numRuns: 100 },
    );
  });
});
