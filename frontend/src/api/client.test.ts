import { afterEach, describe, expect, it, vi } from "vitest";
import fc from "fast-check";
import {
  apiRequest,
  setAuthHandlers,
  ConflictError,
  NotFoundError,
  RateLimitError,
  UnauthorizedError,
  ValidationError,
} from "./client";

function mockFetch(status: number, body: unknown, headers: Record<string, string> = {}) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(body), { status, headers })),
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  setAuthHandlers(null);
});

describe("admin auth", () => {
  it("attaches bearer token on admin paths only and re-logins on 401", async () => {
    const onUnauthorized = vi.fn();
    setAuthHandlers({ getToken: async () => "tok", onUnauthorized });
    mockFetch(200, {});
    await apiRequest("/admin/services");
    await apiRequest("/public/tenants/x");
    const calls = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls;
    expect(calls[0][1].headers.Authorization).toBe("Bearer tok");
    expect(calls[1][1].headers.Authorization).toBeUndefined();

    mockFetch(401, {});
    await expect(apiRequest("/admin/services")).rejects.toBeInstanceOf(UnauthorizedError);
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
    await expect(apiRequest("/public/x")).rejects.toBeInstanceOf(UnauthorizedError);
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });
});

describe("401 retry", () => {
  it("retries once with a forced refresh and succeeds", async () => {
    const getToken = vi.fn(async (force?: boolean) => (force ? "fresh" : "old"));
    const onUnauthorized = vi.fn();
    setAuthHandlers({ getToken, onUnauthorized });
    const f = vi
      .fn()
      .mockResolvedValueOnce(new Response("{}", { status: 401 }))
      .mockResolvedValueOnce(new Response("{\"ok\":1}", { status: 200 }));
    vi.stubGlobal("fetch", f);
    await expect(apiRequest("/me")).resolves.toEqual({ ok: 1 });
    expect(f).toHaveBeenCalledTimes(2);
    expect(f.mock.calls[1][1].headers.Authorization).toBe("Bearer fresh");
    expect(getToken).toHaveBeenLastCalledWith(true);
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it("signs out after a second 401 and skips retry for caller tokens", async () => {
    const onUnauthorized = vi.fn();
    setAuthHandlers({ getToken: async () => "t", onUnauthorized });
    mockFetch(401, {});
    await expect(apiRequest("/api/onboarding", { method: "POST" })).rejects.toBeInstanceOf(UnauthorizedError);
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(onUnauthorized).toHaveBeenCalledTimes(1);

    mockFetch(401, {});
    await expect(apiRequest("/me", { token: "x" })).rejects.toBeInstanceOf(UnauthorizedError);
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe("apiRequest", () => {
  it("returns parsed JSON on success", async () => {
    mockFetch(200, { ok: true });
    expect(await apiRequest("/x")).toEqual({ ok: true });
  });

  it.each([
    [401, UnauthorizedError],
    [404, NotFoundError],
    [409, ConflictError],
    [422, ValidationError],
    [429, RateLimitError],
  ])("maps %i to a typed error", async (status, cls) => {
    mockFetch(status, { detail: "x" });
    await expect(apiRequest("/x")).rejects.toBeInstanceOf(cls);
  });

  it("extracts 422 field errors and Retry-After", async () => {
    mockFetch(422, { detail: [{ loc: ["body", "email"], msg: "bad" }] });
    await expect(apiRequest("/x")).rejects.toMatchObject({ fieldErrors: { email: "bad" } });
    mockFetch(429, {}, { "Retry-After": "7" });
    await expect(apiRequest("/x")).rejects.toMatchObject({ retryAfterSeconds: 7 });
  });

  it("maps any 4xx status in the mapped set consistently", async () => {
    await fc.assert(
      fc.asyncProperty(fc.constantFrom(401, 404, 409, 422, 429), async (status) => {
        mockFetch(status, {});
        await expect(apiRequest("/x")).rejects.toMatchObject({ status });
      }),
      { numRuns: 20 },
    );
  });
});
