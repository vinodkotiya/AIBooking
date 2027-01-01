export type RouteKind = "admin" | "booking" | "manage" | "landing" | "other";

export function classifyLocation(loc: { pathname: string; search: string }): RouteKind {
  if (loc.pathname === "/admin" || loc.pathname.startsWith("/admin/")) return "admin";
  if (/^\/book\/[^/]+\/?$/.test(loc.pathname)) return "booking";
  if (/^\/manage\/[^/]+\/?$/.test(loc.pathname)) return "manage";
  if (loc.pathname === "/" || loc.pathname === "") {
    return new URLSearchParams(loc.search).has("t") ? "booking" : "landing";
  }
  return "other";
}
