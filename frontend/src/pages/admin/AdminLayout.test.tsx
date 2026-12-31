import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const logoutRedirect = vi.fn();
vi.mock("@azure/msal-react", () => ({
  useMsal: () => ({ instance: { logoutRedirect } }),
  useIsAuthenticated: () => true,
}));

import AdminLayout from "./AdminLayout";
import { MeProvider } from "../../auth/AdminBootstrap";
import { ColorModeProvider } from "@/theme";

if (!window.matchMedia) {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    }),
  });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  logoutRedirect.mockReset();
});

function setup() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ name: "Acme", timezone: "UTC" }), { status: 200 })),
  );
  render(
    <ColorModeProvider>
      <MemoryRouter initialEntries={["/admin"]}>
        <AdminLayout />
      </MemoryRouter>
    </ColorModeProvider>,
  );
}

describe("AdminLayout", () => {
  it("shows a Profile nav link to /admin/profile", () => {
    setup();
    expect(screen.getByRole("link", { name: "Profile" })).toHaveAttribute("href", "/admin/profile");
  });

  it("shows only Providers, Bookings and Profile nav links", () => {
    setup();
    const nav = screen.getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href")]);
    expect(nav).toEqual([
      ["Providers", "/admin/providers"],
      ["Bookings", "/admin/bookings"],
      ["Profile", "/admin/profile"],
    ]);
    expect(screen.queryByRole("link", { name: "Services" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Availability" })).toBeNull();
  });

  it("renders the mobile Admin menu dropdown trigger", () => {
    setup();
    expect(screen.getByRole("button", { name: "Admin menu" })).toBeInTheDocument();
  });

  it("Sign out calls logoutRedirect with the origin as postLogoutRedirectUri", () => {
    setup();
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(logoutRedirect).toHaveBeenCalledWith({ postLogoutRedirectUri: window.location.origin });
  });

  it("pluralizes the tenant provider_label in the nav link", () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 200 })));
    const me = {
      email: "a@b.c",
      user: null,
      tenant: { id: "t1", name: "Acme", tenant_slug: "acme", timezone: "UTC", theme: "neutral" as const, provider_label: "Consultant" },
    };
    render(
      <ColorModeProvider>
        <MemoryRouter initialEntries={["/admin"]}>
          <MeProvider me={me}>
            <AdminLayout />
          </MeProvider>
        </MemoryRouter>
      </ColorModeProvider>,
    );
    expect(screen.getByRole("link", { name: "Consultants" })).toHaveAttribute("href", "/admin/providers");
    expect(screen.queryByRole("link", { name: "Providers" })).toBeNull();
  });
});

