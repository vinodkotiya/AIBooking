const SLUG_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;

export interface LocationLike {
  pathname: string;
  search: string;
}

/** Resolve the tenant slug from `/book/{slug}` or the `?t={slug}` query parameter. */
export function resolveTenantSlug(location: LocationLike): string | null {
  const match = /^\/book\/([^/]+)\/?$/.exec(location.pathname);
  if (match) {
    let slug: string;
    try {
      slug = decodeURIComponent(match[1]);
    } catch {
      return null;
    }
    return SLUG_RE.test(slug) ? slug : null;
  }
  if (location.pathname === "/" || location.pathname === "") {
    const t = new URLSearchParams(location.search).get("t");
    if (t !== null && SLUG_RE.test(t)) return t;
  }
  return null;
}
