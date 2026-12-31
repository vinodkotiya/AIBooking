import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const listProviders = vi.fn();
vi.mock("../../api/adminProviders", () => ({
  listProviders: (...a: unknown[]) => listProviders(...a),
  createProvider: vi.fn(),
}));

import Providers from "./Providers";
import { resetProviderLabelCache } from "../../lib/useProviderLabel";

beforeEach(() => {
  resetProviderLabelCache();
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ name: "Acme", timezone: "UTC" }), { status: 200 })),
  );
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

describe("Providers booking count and order", () => {
  it("shows plural, singular and missing counts and keeps received order", async () => {
    listProviders.mockResolvedValue([
      { id: "p1", name: "Zed", active: true, booking_count: 5 },
      { id: "p2", name: "Amy", active: true, booking_count: 1 },
      { id: "p3", name: "Mid", active: true },
    ]);
    render(
      <MemoryRouter>
        <Providers />
      </MemoryRouter>,
    );
    expect(await screen.findByText("5 bookings")).toBeInTheDocument();
    expect(screen.getByText("1 booking")).toBeInTheDocument();
    expect(screen.getByText("0 bookings")).toBeInTheDocument();
    const names = screen.getAllByRole("listitem").map((li) => li.querySelector("p")?.textContent);
    expect(names).toEqual(["Zed", "Amy", "Mid"]);
  });
});
