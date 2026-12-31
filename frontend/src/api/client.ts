export const API_BASE_URL: string = import.meta.env.VITE_API_BASE_URL ?? "/api";

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly body?: unknown,
  ) {
    super(message);
    this.name = new.target.name;
  }
}

export class UnauthorizedError extends ApiError {
  constructor(body?: unknown) {
    super("Unauthorized", 401, body);
  }
}
export class NotFoundError extends ApiError {
  constructor(body?: unknown) {
    super("Not found", 404, body);
  }
}
export class ConflictError extends ApiError {
  /** Server-provided message from the response `detail` (string), if any. */
  public readonly detail: string | undefined;
  constructor(body?: unknown) {
    super("Conflict", 409, body);
    const d = (body as { detail?: unknown } | null | undefined)?.detail;
    this.detail = typeof d === "string" ? d : undefined;
  }
}
export class ValidationError extends ApiError {
  /** Field name -> message, derived from FastAPI's `detail` array when present. */
  public readonly fieldErrors: Record<string, string>;
  constructor(body?: unknown) {
    super("Validation failed", 422, body);
    this.fieldErrors = extractFieldErrors(body);
  }
}
export class RateLimitError extends ApiError {
  /** Server-provided message from the response `detail` (string), if any. */
  public readonly detail: string | undefined;
  constructor(
    public readonly retryAfterSeconds: number | null,
    body?: unknown,
  ) {
    super("Too many requests", 429, body);
    const d = (body as { detail?: unknown } | null | undefined)?.detail;
    this.detail = typeof d === "string" ? d : undefined;
  }
}

function extractFieldErrors(body: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (Array.isArray(detail)) {
    for (const item of detail) {
      const loc = (item as { loc?: unknown[] }).loc;
      const msg = (item as { msg?: string }).msg;
      if (Array.isArray(loc) && loc.length > 0 && typeof msg === "string") {
        out[String(loc[loc.length - 1])] = msg;
      }
    }
  }
  return out;
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  body?: unknown;
  query?: Record<string, string | number | undefined | null>;
  token?: string | null;
  signal?: AbortSignal;
}

export function buildUrl(path: string, query?: RequestOptions["query"], base = API_BASE_URL): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v !== undefined && v !== null) qs.set(k, String(v));
  }
  const s = qs.toString();
  return `${base.replace(/\/$/, "")}${path}${s ? `?${s}` : ""}`;
}

export interface AuthHandlers {
  /** Returns an access token, or null when sign-in is required. */
  getToken: (forceRefresh?: boolean) => Promise<string | null>;
  /** Called after a second consecutive 401 on an authenticated route; signs the user out. */
  onUnauthorized: () => void | Promise<void>;
}

let authHandlers: AuthHandlers | null = null;

export function setAuthHandlers(handlers: AuthHandlers | null): void {
  authHandlers = handlers;
}

/** True for admin API paths, with or without the /api prefix. */
export function isAdminPath(path: string): boolean {
  return /^(\/api)?\/admin(\/|$|\?)/.test(path);
}

/** True for paths that need a bearer token: admin, /me and /onboarding. */
export function requiresAuth(path: string): boolean {
  return isAdminPath(path) || /^(\/api)?\/(me|onboarding)(\/|$|\?)/.test(path);
}

export async function apiRequest<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const auth = requiresAuth(path);
  const send = async (forceRefresh: boolean): Promise<Response> => {
    let token = opts.token;
    if (auth && !token && authHandlers) token = await authHandlers.getToken(forceRefresh);
    const headers: Record<string, string> = { Accept: "application/json" };
    if (opts.body !== undefined) headers["Content-Type"] = "application/json";
    if (token) headers.Authorization = `Bearer ${token}`;
    return fetch(buildUrl(path, opts.query), {
      method: opts.method ?? "GET",
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      signal: opts.signal,
    });
  };

  let res = await send(false);
  if (res.status === 401 && auth && authHandlers && !opts.token) {
    res = await send(true);
    if (res.status === 401) void authHandlers.onUnauthorized();
  }

  let body: unknown = undefined;
  const text = await res.text();
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }

  if (res.ok) return body as T;

  switch (res.status) {
    case 401:
      throw new UnauthorizedError(body);
    case 404:
      throw new NotFoundError(body);
    case 409:
      throw new ConflictError(body);
    case 422:
      throw new ValidationError(body);
    case 429: {
      const ra = Number(res.headers.get("Retry-After"));
      throw new RateLimitError(Number.isFinite(ra) && ra > 0 ? ra : null, body);
    }
    default:
      throw new ApiError(`Request failed with status ${res.status}`, res.status, body);
  }
}
