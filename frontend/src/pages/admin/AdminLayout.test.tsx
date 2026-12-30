import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const logoutRedirect = vi.fn();
vi.mock("@azure/msal-react", () => ({
  useMsal: () => ({ instance: { logoutRedirect } }),
  useIsAuthenticated: () => true,
}));

import AdminLayout from "./AdminLayout";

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
    <MemoryRouter initialEntries={["/admin"]}>
      <AdminLayout />
    </MemoryRouter>,
  );
}

describe("AdminLayout", () => {
  it("shows a Profile nav link to /admin/profile", () => {
    setup();
    expect(screen.getByRole("link", { name: "Profile" })).toHaveAttribute("href", "/admin/profile");
  });

  it("Sign out calls logoutRedirect with the origin as postLogoutRedirectUri", () => {
    setup();
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(logoutRedirect).toHaveBeenCalledWith({ postLogoutRedirectUri: window.location.origin });
  });
});
