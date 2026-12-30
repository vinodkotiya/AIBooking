import { StrictMode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { setAuthHandlers } from "../api/client";
import { AdminBootstrap, useMe } from "./AdminBootstrap";

const tenant = { id: "t1", name: "Acme", tenant_slug: "acme", timezone: "UTC" };
const user = { id: "u1", email: "a@b.com", name: "A", role: "admin" };

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status });
}

function Child() {
  const me = useMe();
  return <div>hello {me?.tenant?.name}</div>;
}

function setup() {
  return render(
    <StrictMode>
      <AdminBootstrap>
        <Child />
      </AdminBootstrap>
    </StrictMode>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("AdminBootstrap", () => {
  it("onboards an unprovisioned user with the Intl timezone and renders children", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url).endsWith("/me")) return json(200, { email: "a@b.com", user: null, tenant: null });
      return json(201, { user, tenant });
    });
    vi.stubGlobal("fetch", fetchMock);
    setup();
    expect(screen.getByRole("status")).toBeInTheDocument();
    expect(await screen.findByText("hello Acme")).toBeInTheDocument();
    const posts = fetchMock.mock.calls.filter(([, init]) => init?.method === "POST");
    expect(posts).toHaveLength(1);
    expect(JSON.parse(posts[0][1]!.body as string)).toEqual({
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    });
  });

  it("attaches the bearer token on /me and /onboarding requests", async () => {
    setAuthHandlers({ getToken: async () => "tok", onUnauthorized: () => {} });
    const fetchMock = vi.fn(async (url: string, _init?: RequestInit) =>
      String(url).endsWith("/me")
        ? json(200, { email: "a@b.com", user: null, tenant: null })
        : json(201, { user, tenant }),
    );
    vi.stubGlobal("fetch", fetchMock);
    setup();
    expect(await screen.findByText("hello Acme")).toBeInTheDocument();
    expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(2);
    for (const [, init] of fetchMock.mock.calls) {
      expect((init!.headers as Record<string, string>).Authorization).toBe("Bearer tok");
    }
    setAuthHandlers(null);
  });

  it("does not post when the user is already provisioned", async () => {
    const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) =>
      json(200, { email: "a@b.com", user, tenant }),
    );
    vi.stubGlobal("fetch", fetchMock);
    setup();
    expect(await screen.findByText("hello Acme")).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
  });

  it("shows an error and re-runs from GET /me on Retry", async () => {
    let fail = true;
    const fetchMock = vi.fn(async () =>
      fail ? json(500, { detail: "x" }) : json(200, { email: "a@b.com", user, tenant }),
    );
    vi.stubGlobal("fetch", fetchMock);
    setup();
    const retry = await screen.findByRole("button", { name: "Retry" });
    fail = false;
    fireEvent.click(retry);
    expect(await screen.findByText("hello Acme")).toBeInTheDocument();
  });
});
