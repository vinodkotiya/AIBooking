import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import fc from "fast-check";
import { apiRequest, ApiError, setAuthHandlers, UnauthorizedError } from "./client";

// Feature: self-service-signin, Property 12: Client retries a 401 exactly once, then signs out
// **Validates: Requirements 13.4**

const RUNS = { numRuns: 100 };

const prefix = fc.constantFrom("", "/api");
const authBase = fc.constantFrom(
  "/admin",
  "/admin/providers",
  "/admin/bookings/abc",
  "/admin/services/1/availability",
  "/me",
  "/me/tenants",
  "/onboarding",
  "/onboarding/tenant",
);
const authPath = fc.tuple(prefix, authBase).map(([p, b]) => `${p}${b}`);
const publicBase = fc.constantFrom("/health", "/public/acme/services", "/public/acme/bookings", "/administrator", "/menu");
const publicPath = fc.tuple(prefix, publicBase).map(([p, b]) => `${p}${b}`);

const okStatus = fc.constantFrom(200, 201);
const nonAuthErrorStatus = fc.constantFrom(404, 409, 422, 429, 500, 503);
const anyStatus = fc.oneof(okStatus, nonAuthErrorStatus, fc.constant(401));

function respond(status: number): Response {
  return new Response(JSON.stringify({ status }), { status, headers: { "Content-Type": "application/json" } });
}

describe("Property 12: Client retries a 401 exactly once, then signs out", () => {
  let fetchMock: ReturnType<typeof vi.fn>;
  let getToken: ReturnType<typeof vi.fn>;
  let onUnauthorized: ReturnType<typeof vi.fn>;

  function queue(statuses: number[]) {
    fetchMock.mockReset();
    for (const s of statuses) fetchMock.mockImplementationOnce(async () => respond(s));
  }

  beforeEach(() => {
    fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    getToken = vi.fn(async (force?: boolean) => (force ? "fresh-token" : "cached-token"));
    onUnauthorized = vi.fn();
    setAuthHandlers({ getToken, onUnauthorized });
  });

  afterEach(() => {
    setAuthHandlers(null);
    vi.unstubAllGlobals();
  });

  const authHeader = (call: number) => (fetchMock.mock.calls[call][1].headers as Record<string, string>).Authorization;

  it("authenticated 401 is retried once with forceRefresh; success on retry resolves without sign-out", async () => {
    await fc.assert(
      fc.asyncProperty(authPath, okStatus, async (path, second) => {
        getToken.mockClear();
        onUnauthorized.mockClear();
        queue([401, second]);
        await expect(apiRequest(path)).resolves.toEqual({ status: second });
        expect(fetchMock).toHaveBeenCalledTimes(2);
        expect(getToken.mock.calls.map((c) => !!c[0])).toEqual([false, true]);
        expect(authHeader(0)).toBe("Bearer cached-token");
        expect(authHeader(1)).toBe("Bearer fresh-token");
        expect(onUnauthorized).not.toHaveBeenCalled();
      }),
      RUNS,
    );
  });

  it("a second 401 calls onUnauthorized exactly once and throws UnauthorizedError", async () => {
    await fc.assert(
      fc.asyncProperty(authPath, async (path) => {
        getToken.mockClear();
        onUnauthorized.mockClear();
        queue([401, 401]);
        await expect(apiRequest(path)).rejects.toBeInstanceOf(UnauthorizedError);
        expect(fetchMock).toHaveBeenCalledTimes(2);
        expect(getToken).toHaveBeenCalledTimes(2);
        expect(onUnauthorized).toHaveBeenCalledTimes(1);
      }),
      RUNS,
    );
  });

  it("a non-401 error after the retry throws that error without sign-out", async () => {
    await fc.assert(
      fc.asyncProperty(authPath, nonAuthErrorStatus, async (path, second) => {
        onUnauthorized.mockClear();
        queue([401, second]);
        const err = await apiRequest(path).catch((e) => e);
        expect(err).toBeInstanceOf(ApiError);
        expect((err as ApiError).status).toBe(second);
        expect(fetchMock).toHaveBeenCalledTimes(2);
        expect(onUnauthorized).not.toHaveBeenCalled();
      }),
      RUNS,
    );
  });

  it("a non-401 first response is never retried and never signs out", async () => {
    await fc.assert(
      fc.asyncProperty(authPath, fc.oneof(okStatus, nonAuthErrorStatus), async (path, first) => {
        getToken.mockClear();
        onUnauthorized.mockClear();
        queue([first, 401]);
        await apiRequest(path).catch(() => undefined);
        expect(fetchMock).toHaveBeenCalledTimes(1);
        expect(getToken).toHaveBeenCalledTimes(1);
        expect(getToken).toHaveBeenCalledWith(false);
        expect(onUnauthorized).not.toHaveBeenCalled();
      }),
      RUNS,
    );
  });

  it("public paths never retry, never fetch a token and never attach Authorization", async () => {
    await fc.assert(
      fc.asyncProperty(publicPath, anyStatus, async (path, status) => {
        getToken.mockClear();
        onUnauthorized.mockClear();
        queue([status, 200]);
        await apiRequest(path).catch(() => undefined);
        expect(fetchMock).toHaveBeenCalledTimes(1);
        expect(getToken).not.toHaveBeenCalled();
        expect(onUnauthorized).not.toHaveBeenCalled();
        expect(authHeader(0)).toBeUndefined();
      }),
      RUNS,
    );
  });

  it("a caller-supplied token is used as-is and a 401 is never retried", async () => {
    await fc.assert(
      fc.asyncProperty(authPath, fc.string({ minLength: 1, maxLength: 20 }).filter((s) => s.trim().length > 0), async (path, token) => {
        getToken.mockClear();
        onUnauthorized.mockClear();
        queue([401, 200]);
        await expect(apiRequest(path, { token })).rejects.toBeInstanceOf(UnauthorizedError);
        expect(fetchMock).toHaveBeenCalledTimes(1);
        expect(getToken).not.toHaveBeenCalled();
        expect(onUnauthorized).not.toHaveBeenCalled();
        expect(authHeader(0)).toBe(`Bearer ${token}`);
      }),
      RUNS,
    );
  });

  it("for any status sequence, fetch calls and sign-outs follow the retry-once rule", async () => {
    await fc.assert(
      fc.asyncProperty(authPath, fc.array(anyStatus, { minLength: 2, maxLength: 4 }), async (path, seq) => {
        getToken.mockClear();
        onUnauthorized.mockClear();
        queue(seq);
        await apiRequest(path).catch(() => undefined);
        const expectedCalls = seq[0] === 401 ? 2 : 1;
        expect(fetchMock).toHaveBeenCalledTimes(expectedCalls);
        expect(onUnauthorized).toHaveBeenCalledTimes(seq[0] === 401 && seq[1] === 401 ? 1 : 0);
      }),
      RUNS,
    );
  });
});
