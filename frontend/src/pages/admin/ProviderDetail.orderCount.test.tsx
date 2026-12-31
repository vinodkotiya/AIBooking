import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import ProviderDetail from "./ProviderDetail";

const provider = {
  id: "p1", name: "Dr Ann", description: "", buffer_minutes: 5,
  weekly_hours: [{ weekday: 0, start: "09:00:00", end: "17:00:00" }],
  active: true, display_order: 20, booking_count: 7,
};

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status });
}

function setup() {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    if (method === "PUT") return json(200, JSON.parse(String(init?.body)));
    if (url.includes("/admin/providers/p1")) return json(200, provider);
    if (url.includes("/admin/services")) return json(200, []);
    if (url.includes("/admin/availability")) return json(200, []);
    if (url.includes("/admin/tenant")) return json(200, { currency: "CAD", timezone: "UTC" });
    return json(200, {});
  });
  vi.stubGlobal("fetch", fetchMock);
  render(
    <MemoryRouter initialEntries={["/admin/providers/p1"]}>
      <Routes>
        <Route path="/admin/providers/:providerId" element={<ProviderDetail />} />
      </Routes>
    </MemoryRouter>,
  );
  return fetchMock;
}

function puts(m: ReturnType<typeof setup>) {
  return m.mock.calls
    .filter(([, init]) => (init as RequestInit | undefined)?.method === "PUT")
    .map(([, init]) => JSON.parse(String((init as RequestInit).body)) as Record<string, unknown>);
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ProviderDetail display order and booking count", () => {
  it("renders both inputs and the helper text", async () => {
    setup();
    const order = await screen.findByLabelText("Display order");
    const count = screen.getByLabelText("Booking count");
    expect(order).toHaveAttribute("type", "number");
    expect(order).toHaveValue(20);
    expect(count).toHaveAttribute("type", "number");
    expect(count).toHaveAttribute("min", "0");
    expect(count).toHaveAttribute("step", "1");
    expect(count).toHaveValue(7);
    expect(screen.getByText("Lower numbers appear first on the booking page")).toBeInTheDocument();
  });

  it("Save details omits both fields when unchanged", async () => {
    const m = setup();
    await screen.findByLabelText("Display order");
    fireEvent.click(screen.getByRole("button", { name: "Save details" }));
    await waitFor(() => expect(puts(m)).toHaveLength(1));
    const body = puts(m)[0];
    expect(body).not.toHaveProperty("display_order");
    expect(body).not.toHaveProperty("booking_count");
  });

  it("Save details sends only the changed field", async () => {
    const m = setup();
    fireEvent.change(await screen.findByLabelText("Display order"), { target: { value: "30" } });
    fireEvent.click(screen.getByRole("button", { name: "Save details" }));
    await waitFor(() => expect(puts(m)).toHaveLength(1));
    expect(puts(m)[0].display_order).toBe(30);
    expect(puts(m)[0]).not.toHaveProperty("booking_count");

    fireEvent.change(screen.getByLabelText("Booking count"), { target: { value: "9" } });
    fireEvent.click(screen.getByRole("button", { name: "Save details" }));
    await waitFor(() => expect(puts(m)).toHaveLength(2));
    expect(puts(m)[1].booking_count).toBe(9);
    expect(puts(m)[1]).not.toHaveProperty("display_order");
  });

  it("weekly-hours save sends neither field", async () => {
    const m = setup();
    await screen.findByLabelText("Display order");
    fireEvent.click(screen.getByRole("button", { name: "Save weekly hours" }));
    await waitFor(() => expect(puts(m)).toHaveLength(1));
    expect(puts(m)[0]).not.toHaveProperty("display_order");
    expect(puts(m)[0]).not.toHaveProperty("booking_count");
    expect(puts(m)[0]).toHaveProperty("weekly_hours");
  });

  it.each([
    ["Display order", "-1"],
    ["Display order", "1.5"],
    ["Display order", "10000"],
    ["Booking count", "-3"],
    ["Booking count", "2.5"],
  ])("invalid %s %s sends nothing", async (label, value) => {
    const m = setup();
    fireEvent.change(await screen.findByLabelText(label), { target: { value } });
    fireEvent.click(screen.getByRole("button", { name: "Save details" }));
    expect(await screen.findByText(/must be a whole number/)).toBeInTheDocument();
    expect(puts(m)).toHaveLength(0);
  });
});
