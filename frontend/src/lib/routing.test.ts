import { describe, it } from "vitest";
import fc from "fast-check";
import { classifyLocation } from "./routing";

// Feature: deploy-and-onboarding, Property 11: Landing and booking routing
// **Validates: Requirements 4.1, 4.6, 4.7, 4.8**

const RUNS = { numRuns: 150 };

const segment = fc.stringMatching(/^[A-Za-z0-9_.~-]{1,16}$/);
const tValue = fc.string({ maxLength: 20 }).map((v) => encodeURIComponent(v));
const otherKey = fc.stringMatching(/^[a-su-z][a-z0-9]{0,7}$/); // never "t"
const otherParams = fc
  .array(fc.tuple(otherKey, tValue), { maxLength: 4 })
  .map((pairs) => pairs.map(([k, v]) => `${k}=${v}`));

describe("classifyLocation", () => {
  it("Property 11: '/' without t is landing, regardless of unrelated params", () => {
    fc.assert(
      fc.property(otherParams, (params) => {
        const search = params.length ? `?${params.join("&")}` : "";
        return classifyLocation({ pathname: "/", search }) === "landing";
      }),
      RUNS,
    );
  });

  it("Property 11: '/' with any t value (even empty) is booking", () => {
    fc.assert(
      fc.property(
        tValue,
        otherParams,
        fc.nat({ max: 4 }),
        (t, params, pos) => {
          const parts = [...params];
          parts.splice(Math.min(pos, parts.length), 0, `t=${t}`);
          return classifyLocation({ pathname: "/", search: `?${parts.join("&")}` }) === "booking";
        },
      ),
      RUNS,
    );
  });

  it("Property 11: /book/<segment> is booking", () => {
    fc.assert(
      fc.property(segment, fc.boolean(), (slug, trailing) => {
        const pathname = `/book/${slug}${trailing ? "/" : ""}`;
        return classifyLocation({ pathname, search: "" }) === "booking";
      }),
      RUNS,
    );
  });

  it("Property 11: /admin and /admin/* are admin", () => {
    fc.assert(
      fc.property(fc.array(segment, { maxLength: 3 }), (segs) => {
        const pathname = segs.length ? `/admin/${segs.join("/")}` : "/admin";
        return classifyLocation({ pathname, search: "" }) === "admin";
      }),
      RUNS,
    );
  });

  it("/manage/:token is manage", () => {
    fc.assert(
      fc.property(segment, fc.boolean(), (token, trailing) => {
        const pathname = `/manage/${token}${trailing ? "/" : ""}`;
        return classifyLocation({ pathname, search: "" }) === "manage";
      }),
      RUNS,
    );
  });

  it("Property 11: other paths are other, never landing", () => {
    const otherPath = fc
      .array(segment, { minLength: 1, maxLength: 3 })
      .map((s) => `/${s.join("/")}`)
      .filter(
        (p) =>
          p !== "/admin" &&
          !p.startsWith("/admin/") &&
          !/^\/book\/[^/]+\/?$/.test(p) &&
          !/^\/manage\/[^/]+\/?$/.test(p) &&
          !/^\/chat\/[^/]+\/?$/.test(p),
      );
    fc.assert(
      fc.property(otherPath, otherParams, (pathname, params) => {
        const search = params.length ? `?${params.join("&")}` : "";
        return classifyLocation({ pathname, search }) === "other";
      }),
      RUNS,
    );
  });
});
