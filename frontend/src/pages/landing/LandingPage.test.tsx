import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../../App";
import { loginRequest } from "../../auth/msalConfig";
import { ColorModeProvider } from "../../theme";
import LandingPage from "./LandingPage";

// Landing header renders ModeToggle, which needs ColorModeProvider.
const renderWithMode = (ui: React.ReactElement) =>
  render(ui, { wrapper: ({ children }) => <ColorModeProvider>{children}</ColorModeProvider> });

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
    if (path.endsWith("/providers")) return new Response("[]", { status: 200 });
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
    renderWithMode(<LandingPage />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toMatch(/AI Booking for Local Businesses/);
    expect(screen.getByText(/Share one link\. Customers book in seconds/)).toBeTruthy();
  });

  it("shows the call-to-action buttons", () => {
    renderWithMode(<LandingPage />);
    expect(screen.getByRole("button", { name: "Get started free" })).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Sign in" }).length).toBe(1);
    expect(screen.queryByText(/coming soon/i)).toBeNull();
  });

  it("shows the Color mode toggle in the header", () => {
    renderWithMode(<LandingPage />);
    expect(screen.getByRole("button", { name: "Color mode" })).toBeTruthy();
  });

  it("starts loginRedirect from every sign-in button without network calls", () => {
    renderWithMode(<LandingPage />);
    const buttons = [
      screen.getByRole("button", { name: "Get started free" }),
      ...screen.getAllByRole("button", { name: "Sign in" }),
      screen.getByRole("button", { name: "Enable AI Booking (Free)" }),
      screen.getByRole("button", { name: "Create your free booking page" }),
    ];
    for (const b of buttons) fireEvent.click(b);
    expect(loginRedirect).toHaveBeenCalledTimes(4);
    expect(loginRedirect).toHaveBeenCalledWith(loginRequest);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows an error and keeps buttons enabled when loginRedirect rejects", async () => {
    loginRedirect.mockRejectedValue({ errorCode: "user_cancelled" });
    renderWithMode(<LandingPage />);
    fireEvent.click(screen.getByRole("button", { name: "Get started free" }));
    expect((await screen.findAllByRole("alert")).length).toBeGreaterThanOrEqual(1);
    for (const b of screen.getAllByRole("button")) expect((b as HTMLButtonElement).disabled).toBe(false);
  });

  it("redirects authenticated visitors to /admin", () => {
    isAuthenticated = true;
    renderWithMode(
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
    renderWithMode(<LandingPage />);
    expect(screen.getAllByText(/free/i).length).toBeGreaterThan(0);
  });

  it("contains no pricing text", () => {
    const { container } = renderWithMode(<LandingPage />);
    expect(container.textContent ?? "").not.toMatch(/pricing|price|\$|plan|payment|subscription/i);
  });
});

describe("App routing", () => {
  it("shows the landing page at /", () => {
    renderWithMode(
      <MemoryRouter initialEntries={["/"]}>
        <App />
      </MemoryRouter>,
    );
    expect(screen.getByRole("heading", { level: 1 }).textContent).toMatch(/AI Booking for Local Businesses/);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows the booking flow, not the landing page, at /?t=acme", async () => {
    renderWithMode(
      <MemoryRouter initialEntries={["/?t=acme"]}>
        <App />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/Acme Spa/)).toBeTruthy();
    expect(screen.queryByText(/AI Booking for Local Businesses/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Get started free" })).toBeNull();
    expect(fetchMock).toHaveBeenCalled();
  });
});
