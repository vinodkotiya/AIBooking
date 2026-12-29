import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../../App";
import LandingPage from "./LandingPage";

let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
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

  it("shows Sign up and Sign in buttons", () => {
    render(<LandingPage />);
    expect(screen.getByRole("button", { name: "Sign up" })).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Sign in" }).length).toBeGreaterThanOrEqual(1);
  });

  it("shows a placeholder for Sign up without any network call", () => {
    render(<LandingPage />);
    expect(screen.queryByRole("status")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Sign up" }));
    expect(screen.getByRole("status").textContent).toMatch(/Sign up is coming soon/);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows a placeholder for each Sign in button without any network call", () => {
    render(<LandingPage />);
    const buttons = screen.getAllByRole("button", { name: "Sign in" });
    expect(buttons.length).toBe(2);
    for (const b of buttons) fireEvent.click(b);
    const notices = screen.getAllByRole("status");
    expect(notices.length).toBeGreaterThanOrEqual(1);
    for (const n of notices) expect(n.textContent).toMatch(/Sign in is coming soon/);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("states the service is free", () => {
    render(<LandingPage />);
    expect(screen.getByText(/free/i)).toBeTruthy();
  });

  it("contains no pricing text", () => {
    const { container } = render(<LandingPage />);
    fireEvent.click(screen.getByRole("button", { name: "Sign up" }));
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
    expect(screen.queryByRole("button", { name: "Sign up" })).toBeNull();
    expect(fetchMock).toHaveBeenCalled();
  });
});
