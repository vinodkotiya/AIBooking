import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import ProviderDetail, { nextDuration, providerUpdateBody } from "./ProviderDetail";

const provider = {
  id: "p1",
  name: "Dr Ann",
  description: "",
  buffer_minutes: 5,
  weekly_hours: [{ weekday: 0, start: "09:00:00", end: "17:00:00" }],
  active: true,
};
const service = {
  id: "s1",
  provider_id: "p1",
  name: "Massage",
  description: "",
  session_type: "in_person",
  location: "Room 1",
  booking_type: "free",
  duration_prices: [
    { duration_minutes: 30, price: "40.00" },
    { duration_minutes: 60, price: "0" },
  ],
  active: true,
};

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status });
}

function setup(overrides: (url: string, init?: RequestInit) => Response | undefined = () => undefined) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const o = overrides(url, init);
    if (o) return o;
    const method = init?.method ?? "GET";
    if (method === "GET") {
      if (url.includes("/admin/providers/p1")) return json(200, provider);
      if (url.includes("/admin/services")) return json(200, [service]);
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

describe("ProviderDetail", () => {
  it("renders details, hours, services with duration-price rows and 44px controls", async () => {
    setup();
    expect(await screen.findByRole("heading", { name: "Dr Ann" })).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toHaveValue("Dr Ann");
    expect(screen.getByLabelText("Buffer (minutes)")).toHaveValue(5);
    expect(screen.getByLabelText("Start time")).toHaveValue("09:00");
    expect(screen.getByText("Massage")).toBeInTheDocument();
    expect(screen.getByText(/30 min · CA\$40\.00/)).toBeInTheDocument();
    expect(screen.getByText(/60 min · Free/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Deactivate provider" })).toHaveClass("min-h-[44px]");
    expect(screen.getByRole("button", { name: "Deactivate Massage" })).toBeInTheDocument();
  });

  it("labels booking type options from bookingTypeLabel", async () => {
    setup();
    const select = await screen.findByLabelText("Booking type");
    const labels = within(select).getAllByRole("option").map((o) => o.textContent);
    expect(labels).toEqual(["Free Appointment Booking (Pay Later)", "Prepay"]);
    const values = within(select).getAllByRole("option").map((o) => (o as HTMLOptionElement).value);
    expect(values).toEqual(["free", "prepay"]);
  });

  it("edits duration-price rows: add, change, remove", async () => {
    setup();
    await screen.findByLabelText("Duration 1");
    expect(screen.getAllByTestId("price-row")).toHaveLength(1);
    const options = within(screen.getByLabelText("Duration 1")).getAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual([
      "15 min", "30 min", "45 min", "60 min", "90 min", "120 min",
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Add duration" }));
    expect(screen.getAllByTestId("price-row")).toHaveLength(2);
    expect(screen.getByLabelText("Duration 2")).toHaveValue("15");
    fireEvent.change(screen.getByLabelText("Price 2"), { target: { value: "12.50" } });
    expect(screen.getByLabelText("Price 2")).toHaveValue(12.5);
    fireEvent.click(screen.getByRole("button", { name: "Remove row 1" }));
    expect(screen.getAllByTestId("price-row")).toHaveLength(1);
    expect(screen.getByLabelText("Price 1")).toHaveValue(12.5);
  });

  it("renders four tabs and activates Services on mousedown", async () => {
    setup();
    await screen.findByRole("heading", { name: "Dr Ann" });
    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual([
      "Details", "Weekly hours", "Blocked periods", "Services",
    ]);
    const services = screen.getByRole("tab", { name: "Services" });
    expect(screen.getByRole("tab", { name: "Details" })).toHaveAttribute("aria-selected", "true");
    expect(services).toHaveAttribute("aria-selected", "false");
    fireEvent.mouseDown(services);
    expect(services).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "Details" })).toHaveAttribute("aria-selected", "false");
  });

  it("nextDuration returns the first unused option or null", () => {
    expect(nextDuration([{ duration_minutes: 15, price: "0", hide_price: false }])).toBe(30);
    expect(
      nextDuration([15, 30, 45, 60, 90, 120].map((d) => ({ duration_minutes: d as 15, price: "0", hide_price: false }))),
    ).toBeNull();
  });

  it("shows an error and keeps the input when saving a service fails", async () => {
    const fetchMock = setup((url, init) =>
      init?.method === "POST" && url.endsWith("/admin/services")
        ? json(500, { detail: "boom" })
        : undefined,
    );
    fireEvent.change(await screen.findByLabelText("Service name"), { target: { value: "Keep me" } });
    fireEvent.change(screen.getByLabelText("Price 1"), { target: { value: "25" } });
    fireEvent.click(screen.getByRole("button", { name: "Add service" }));
    expect(await screen.findByText("Could not save service.")).toBeInTheDocument();
    expect(screen.getByLabelText("Service name")).toHaveValue("Keep me");
    expect(screen.getByLabelText("Price 1")).toHaveValue(25);
    const post = fetchMock.mock.calls.find(([, i]) => i?.method === "POST")!;
    const body = JSON.parse(post[1]!.body as string);
    expect(body.provider_id).toBe("p1");
    expect(body.duration_prices).toEqual([
      { duration_minutes: 30, price: "25", hide_price: false },
    ]);
  });

  it("saves weekly hours through PUT /admin/providers/{id}", async () => {
    const fetchMock = setup();
    await screen.findByLabelText("Start time");
    fireEvent.change(screen.getByLabelText("End time"), { target: { value: "18:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Save weekly hours" }));
    expect(await screen.findByText("Weekly hours saved.")).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([u, i]) => i?.method === "PUT" && u.includes("/admin/providers/p1"))!;
    expect(JSON.parse(put[1]!.body as string).weekly_hours).toEqual([
      { weekday: 0, start: "09:00", end: "18:00" },
    ]);
  });

  it("keeps edited hours and shows an error when saving hours fails", async () => {
    setup((url, init) => (init?.method === "PUT" ? json(500, {}) : undefined));
    await screen.findByLabelText("Start time");
    fireEvent.change(screen.getByLabelText("End time"), { target: { value: "18:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Save weekly hours" }));
    expect(await screen.findByText("Could not save weekly hours.")).toBeInTheDocument();
    expect(screen.getByLabelText("End time")).toHaveValue("18:00");
  });

  it("providerUpdateBody keeps contact fields and applies overrides", () => {
    const body = providerUpdateBody(
      { ...provider, contact_email: "a@b.co", contact_phone: "123" },
      { buffer_minutes: 9 },
    );
    expect(body).toMatchObject({ contact_email: "a@b.co", contact_phone: "123", buffer_minutes: 9 });
    expect(providerUpdateBody(provider).contact_email).toBeNull();
  });

  it("sends trimmed contact fields with Save details", async () => {
    const fetchMock = setup();
    fireEvent.change(await screen.findByLabelText("Contact email"), { target: { value: " a@b.co " } });
    fireEvent.change(screen.getByLabelText("Contact phone"), { target: { value: "  " } });
    fireEvent.click(screen.getByRole("button", { name: "Save details" }));
    expect(await screen.findByText("Details saved.")).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([u, i]) => i?.method === "PUT" && u.includes("/admin/providers/p1"))!;
    const body = JSON.parse(put[1]!.body as string);
    expect(body.contact_email).toBe("a@b.co");
    expect(body.contact_phone).toBeNull();
  });
});