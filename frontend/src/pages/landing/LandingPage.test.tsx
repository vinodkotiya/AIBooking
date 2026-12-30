import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../../App";
import { loginRequest } from "../../auth/msalConfig";
import LandingPage from "./LandingPage";

let isAuthenticated = false;
const loginRedirect = vi.fn();
vi.mock("@azure/msal-react", async (orig) => ({
  ...(await orig<typeof import("@azure/msal-react")>()),
  useMsal: () => ({ instance: { loginRedirect }, accounts: [], inProgress: "none" }),
  useIsAuthenticated: () => isAuthenticated,
}));

let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
  isAuthenticated = false;
  loginRedirect.mockReset();
  loginRedirect.mockResolvedValue(undefined);
  fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const path = new URL(String(input), "http://localhost").pathname;
    if (path.endsWith("/services")) return new Response("[]", { status: 200 });
    return new Response(
      JSON.stringify({ name: "Acme Spa", timezone: "UTC", tenant_slug: "acme" }),
      { status: 200 },
    );
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("LandingPage", () => {
  it("shows the headline and description", () => {
    render(<LandingPage />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toMatch(/Easy scheduling/);
    expect(screen.getByText(/Share one link and let customers book/)).toBeTruthy();
  });

  it("shows Get started and Sign in buttons", () => {
    render(<LandingPage />);
    expect(screen.getByRole("button", { name: "Get started" })).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Sign in" }).length).toBe(2);
    expect(screen.queryByText(/coming soon/i)).toBeNull();
  });

  it("starts loginRedirect from every sign-in button without network calls", () => {
    render(<LandingPage />);
    const buttons = [
      screen.getByRole("button", { name: "Get started" }),
      ...screen.getAllByRole("button", { name: "Sign in" }),
    ];
    for (const b of buttons) fireEvent.click(b);
    expect(loginRedirect).toHaveBeenCalledTimes(3);
    expect(loginRedirect).toHaveBeenCalledWith(loginRequest);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows an error and keeps buttons enabled when loginRedirect rejects", async () => {
    loginRedirect.mockRejectedValue({ errorCode: "user_cancelled" });
    render(<LandingPage />);
    fireEvent.click(screen.getByRole("button", { name: "Get started" }));
    expect((await screen.findAllByRole("alert")).length).toBeGreaterThanOrEqual(1);
    for (const b of screen.getAllByRole("button")) expect((b as HTMLButtonElement).disabled).toBe(false);
  });

  it("redirects authenticated visitors to /admin", () => {
    isAuthenticated = true;
    render(
      <MemoryRouter initialEntries={["/"]}>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/admin" element={<div>admin area</div>} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByText("admin area")).toBeTruthy();
  });
  it("states the service is free", () => {
    render(<LandingPage />);
    expect(screen.getByText(/free/i)).toBeTruthy();
  });

  it("contains no pricing text", () => {
    const { container } = render(<LandingPage />);
    expect(container.textContent ?? "").not.toMatch(/pricing|price|\$|plan|payment|subscription/i);
  });
});

describe("App routing", () => {
  it("shows the landing page at /", () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <App />
      </MemoryRouter>,
    );
    expect(screen.getByRole("heading", { level: 1 }).textContent).toMatch(/Easy scheduling/);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows the booking flow, not the landing page, at /?t=acme", async () => {
    render(
      <MemoryRouter initialEntries={["/?t=acme"]}>
        <App />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/Acme Spa/)).toBeTruthy();
    expect(screen.queryByText(/Easy scheduling/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Get started" })).toBeNull();
    expect(fetchMock).toHaveBeenCalled();
  });
});
