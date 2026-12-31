import { describe, it, expect } from "vitest";
import fc from "fast-check";
import {
  COLOR_MODE_KEY,
  loadColorMode,
  saveColorMode,
  type ColorMode,
} from "./colorMode";

function memoryStorage(initial: Record<string, string> = {}) {
  const data = new Map<string, string>(Object.entries(initial));
  return {
    getItem: (k: string) => (data.has(k) ? (data.get(k) as string) : null),
    setItem: (k: string, v: string) => void data.set(k, v),
  };
}

const throwingStorage = {
  getItem: (): string | null => {
    throw new Error("unavailable");
  },
  setItem: (): void => {
    throw new Error("unavailable");
  },
};

const modeArb = fc.constantFrom<ColorMode>("light", "dark", "system");

// Feature: shadcn-ui-redesign, Property 7: Color mode persistence round trip
describe("Feature: shadcn-ui-redesign, Property 7: Color mode persistence round trip", () => {
  it("load after save returns the saved mode", () => {
    // **Validates: Requirements 3.6, 3.7**
    fc.assert(
      fc.property(modeArb, (m) => {
        const s = memoryStorage();
        saveColorMode(s, m);
        expect(loadColorMode(s)).toBe(m);
      }),
      { numRuns: 100 },
    );
  });

  it("invalid stored strings load as system", () => {
    // **Validates: Requirements 3.6, 3.7**
    fc.assert(
      fc.property(
        fc.string().filter((v) => !["light", "dark", "system"].includes(v)),
        (v) => {
          const s = memoryStorage({ [COLOR_MODE_KEY]: v });
          expect(loadColorMode(s)).toBe("system");
        },
      ),
      { numRuns: 100 },
    );
  });

  it("throwing storage: load returns system and save does not throw", () => {
    // **Validates: Requirements 3.6, 3.7**
    fc.assert(
      fc.property(modeArb, (m) => {
        expect(() => saveColorMode(throwingStorage, m)).not.toThrow();
        expect(loadColorMode(throwingStorage)).toBe("system");
      }),
      { numRuns: 100 },
    );
  });
});
