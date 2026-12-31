import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import ProviderDetail from "./ProviderDetail";

const provider = {
  id: "p1",
  name: "Dr Ann",
  description: "",
  buffer_minutes: 5,
  weekly_hours: [{ weekday: 0, start: "09:00:00", end: "17:00:00" }],
  active: true,
};

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status });
}

function setup() {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    if ((init?.method ?? "GET") === "GET") {
      if (url.includes("/admin/providers/p1")) return json(200, provider);
      if (url.includes("/admin/services")) return json(200, []);
      if (url.includes("/admin/availability")) return json(200, []);
      if (url.includes("/admin/tenant")) return json(200, { currency: "CAD", timezone: "UTC" });
    }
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

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ProviderDetail service form: hide price and payment link", () => {
  it("has a Hide price checkbox in every duration row and sends hide_price in the POST body", async () => {
    const fetchMock = setup();
    await screen.findByLabelText("Hide price 1");
    fireEvent.click(screen.getByRole("button", { name: "Add duration" }));
    const first = screen.getByLabelText("Hide price 1") as HTMLInputElement;
    const second = screen.getByLabelText("Hide price 2") as HTMLInputElement;
    expect(first.type).toBe("checkbox");
    expect(second.type).toBe("checkbox");
    expect(first.checked).toBe(false);

    fireEvent.click(second);
    expect(second.checked).toBe(true);
    fireEvent.change(screen.getByLabelText("Service name"), { target: { value: "Cut" } });
    fireEvent.click(screen.getByRole("button", { name: "Add service" }));

    await vi.waitFor(() => {
      expect(fetchMock.mock.calls.some(([, i]) => i?.method === "POST")).toBe(true);
    });
    const post = fetchMock.mock.calls.find(([, i]) => i?.method === "POST")!;
    const body = JSON.parse(post[1]!.body as string);
    expect(body.duration_prices).toEqual([
      expect.objectContaining({ duration_minutes: 15, hide_price: true }),
      expect.objectContaining({ duration_minutes: 30, hide_price: false }),
    ]);
  });

  it("shows the payment redirect link for free (pay later) bookings and sends it as payment_url", async () => {
    const fetchMock = setup();
    const select = (await screen.findByLabelText("Booking type")) as HTMLSelectElement;
    expect(select.value).toBe("free");
    const field = screen.getByLabelText("Payment redirect link (optional)");
    expect(field).toBeVisible();

    fireEvent.change(screen.getByLabelText("Service name"), { target: { value: "Cut" } });
    fireEvent.change(field, { target: { value: "https://pay.example.com/x" } });
    fireEvent.click(screen.getByRole("button", { name: "Add service" }));

    await vi.waitFor(() => {
      expect(fetchMock.mock.calls.some(([, i]) => i?.method === "POST")).toBe(true);
    });
    const post = fetchMock.mock.calls.find(([, i]) => i?.method === "POST")!;
    const body = JSON.parse(post[1]!.body as string);
    expect(body.booking_type).toBe("free");
    expect(body.payment_url).toBe("https://pay.example.com/x");
  });
});
