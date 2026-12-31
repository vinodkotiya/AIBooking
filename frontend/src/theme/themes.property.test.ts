import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, it, expect } from "vitest";
import fc from "fast-check";
import { resolveTenantTheme, TENANT_THEMES } from "./themes";
import { TenantScope } from "./TenantScope";

// Feature: shadcn-ui-redesign, Property 5: Tenant theme resolution
// **Validates: Requirements 3.1, 3.2**

const nearMiss = fc.oneof(
  fc.constantFrom(...TENANT_THEMES).chain((t) =>
    fc.constantFrom(
      t.toUpperCase(),
      ` ${t}`,
      `${t} `,
      `${t}x`,
      t.slice(0, -1),
      `${t}\n`,
      "",
    ),
  ),
  fc.constantFrom("dark", "light", "default", "Neutral", "WARM", "Wellness"),
  fc.string(),
);

const anyValue = fc.oneof(
  fc.anything(),
  nearMiss,
  fc.constantFrom(...TENANT_THEMES),
  fc.constantFrom(null, undefined, 0, NaN, {}, [], ["warm"]),
);

const expected = (v: unknown) =>
  (TENANT_THEMES as readonly unknown[]).includes(v) ? v : "neutral";

describe("Feature: shadcn-ui-redesign, Property 5: Tenant theme resolution", () => {
  it("resolveTenantTheme returns a member, v when v is a theme, else neutral", () => {
    fc.assert(
      fc.property(anyValue, (v) => {
        const r = resolveTenantTheme(v);
        expect(TENANT_THEMES as readonly string[]).toContain(r);
        expect(r).toBe(expected(v));
      }),
      { numRuns: 200 },
    );
  });

  it("TenantScope renders data-theme equal to resolveTenantTheme(v)", () => {
    fc.assert(
      fc.property(anyValue, (v) => {
        const html = renderToStaticMarkup(
          createElement(TenantScope, { theme: v, children: "x" }),
        );
        expect(html).toContain(`data-theme="${resolveTenantTheme(v)}"`);
      }),
      { numRuns: 100 },
    );
  });
});
