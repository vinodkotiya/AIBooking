import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const listProviders = vi.fn();
const createProvider = vi.fn();
vi.mock("../../api/adminProviders", () => ({
  listProviders: (...a: unknown[]) => listProviders(...a),
  createProvider: (...a: unknown[]) => createProvider(...a),
}));

import Providers from "./Providers";
import { resetProviderLabelCache } from "../../lib/useProviderLabel";

function stubTenant(provider_label?: string) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ name: "Acme", timezone: "UTC", provider_label }), { status: 200 })),
  );
}

beforeEach(() => {
  resetProviderLabelCache();
  stubTenant();
});

function setup() {
  render(
    <MemoryRouter>
      <Providers />
    </MemoryRouter>,
  );
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

describe("Providers", () => {
  it("lists providers with badge, service count and detail link", async () => {
    listProviders.mockResolvedValue([
      { id: "p1", name: "Ann", active: true, service_count: 2, image_url: null },
      { id: "p2", name: "Bob", active: false, service_count: 1, image_url: null },
    ]);
    setup();
    expect(await screen.findByText("Ann")).toBeInTheDocument();
    expect(screen.getByText("Active")).toBeInTheDocument();
    expect(screen.getByText("Inactive")).toBeInTheDocument();
    expect(screen.getByText("2 services")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Ann" })).toHaveAttribute("href", "/admin/providers/p1");
  });

  it("keeps input and shows an error when save fails", async () => {
    listProviders.mockResolvedValue([]);
    createProvider.mockRejectedValue(new Error("boom"));
    setup();
    await screen.findByText("No providers yet.");
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Cy" } });
    fireEvent.click(screen.getByRole("button", { name: "Add provider" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not save provider.");
    await waitFor(() => expect(screen.getByLabelText("Name")).toHaveValue("Cy"));
  });

  it("uses the tenant provider label for title, button and empty state", async () => {
    stubTenant("Psychic reader");
    listProviders.mockResolvedValue([]);
    setup();
    expect(await screen.findByRole("heading", { name: "Psychic readers" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add psychic reader" })).toBeInTheDocument();
    expect(screen.getByText("No psychic readers yet.")).toBeInTheDocument();
  });

  it("keeps Providers / Add provider with the default label", async () => {
    listProviders.mockResolvedValue([]);
    setup();
    expect(await screen.findByRole("heading", { name: "Providers" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add provider" })).toBeInTheDocument();
  });
});

