import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ColorModeProvider } from "@/theme";
import { PublicBookingFlow } from "./PublicBookingFlow";
import { todayInZone } from "./lib/dates";

const tenant = {
  name: "Acme Spa",
  timezone: "UTC",
  tenant_slug: "acme",
  currency: "USD",
  provider_label: "Provider",
};
const AVAILABILITY = [{ days: [0, 1, 2, 3, 4], start: "09:00", end: "17:00" }];
const provider = { id: "p1", name: "Dr Ann", description: "", image_url: null, availability: AVAILABILITY };
const provider2 = { id: "p2", name: "Dr Bob", description: "", image_url: null, availability: AVAILABILITY };
const service = {
  id: "svc1",
  name: "Massage",
  description: "Relaxing",
  image_url: null,
  duration_prices: [{ duration_minutes: 30, price: "25.00" }],
  booking_type: "free",
  session_type: "in_person",
};
const service2 = { ...service, id: "svc2", name: "Facial", description: "Glow" };
const SLOT = "2030-01-01T10:00:00+00:00";

type Handler = (req: { method: string; path: string }) => { status: number; body?: unknown };

function mockFetch(handler: Handler) {
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const r = handler({ method: init?.method ?? "GET", path: url.pathname });
    return new Response(r.body === undefined ? "" : JSON.stringify(r.body), { status: r.status });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

const slotsBody = {
  status: 200,
  body: { timezone: "UTC", date: "2030-01-01", duration: 30, slots: [SLOT] },
};

const bookingBody = (over: object) => ({
  id: "b1",
  service_id: "svc1",
  service_name: "Massage",
  provider_id: "p1",
  provider_name: "Dr Ann",
  price: "25.00",
  currency: "USD",
  duration_minutes: 30,
  start_datetime: SLOT,
  end_datetime: "2030-01-01T10:30:00+00:00",
  timezone: "UTC",
  duration: 30,
  status: "confirmed",
  payment_url: null,
  session_type: "in_person",
  location: "Main St",
  manage_token: "tok123",
  manage_url: "http://localhost/manage/tok123",
  calendar_links: { google: "https://g.example/cal", outlook: "https://o.example/cal", ics: "/x.ics" },
  customer_email: "ann@example.com",
  ...over,
});

function handlerFor(
  bookingResp: unknown,
  providers: unknown[] = [provider],
  services: unknown[] = [service],
): Handler {
  return (req) => {
    const p = req.path;
    if (p.endsWith("/available-dates")) return { status: 200, body: { timezone: "UTC", dates: [todayInZone("UTC")] } };
    if (p.endsWith("/slots")) return slotsBody;
    if (p.endsWith("/bookings")) return { status: 201, body: bookingResp };
    if (p.endsWith("/services")) return { status: 200, body: services };
    if (p.endsWith("/providers")) return { status: 200, body: providers };
    return { status: 200, body: tenant };
  };
}

const renderFlow = () =>
  render(
    <MemoryRouter>
      <ColorModeProvider>
        <PublicBookingFlow slug="acme" />
      </ColorModeProvider>
    </MemoryRouter>,
  );

async function goToForm() {
  fireEvent.click(await screen.findByRole("button", { name: /30 min/ }));
  const list = await waitFor(() => {
    const l = screen.getAllByRole("list").find((x) => x.querySelector("button"));
    if (!l) throw new Error("slot list not found");
    return l;
  });
  fireEvent.click(list.querySelector("button")!);
  await screen.findByLabelText("Name");
}

function submitForm() {
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Ann" } });
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "ann@example.com" } });
  fireEvent.change(screen.getByLabelText("Phone"), { target: { value: "12345" } });
  fireEvent.click(screen.getByRole("button", { name: "Book" }));
}

const LOOKUP = "Already have a booking?";

describe("public booking flow: manage data and lookup", () => {
  beforeEach(() => vi.unstubAllGlobals());
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("redirects a prepay booking to payment_url and does not render the confirmation", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    mockFetch(
      handlerFor(
        bookingBody({ status: "pending", payment_url: "https://pay.example.com/x" }),
        [provider],
        [{ ...service, booking_type: "prepay" }],
      ),
    );
    renderFlow();
    await goToForm();
    submitForm();
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://pay.example.com/x"));
    expect(screen.queryByText("Booking confirmed")).toBeNull();
    expect(screen.queryByText("Booking received")).toBeNull();
    expect(screen.queryByRole("link", { name: "Cancel or reschedule" })).toBeNull();
  });

  it("shows manage data on the confirmation for a free booking", async () => {
    mockFetch(handlerFor(bookingBody({})));
    renderFlow();
    await goToForm();
    submitForm();
    expect(await screen.findByText("Booking confirmed")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Google Calendar" })).toHaveAttribute("href", "https://g.example/cal");
    expect(screen.getByRole("link", { name: "Outlook" })).toHaveAttribute("href", "https://o.example/cal");
    expect(screen.getByRole("link", { name: "Apple / ICS" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Cancel or reschedule" })).toHaveAttribute("href", "/manage/tok123");
    expect(screen.getByText(/A confirmation email has been sent to ann@example\.com/)).toBeInTheDocument();
  });

  it("'Book another appointment' returns to the first step with the selection cleared", async () => {
    mockFetch(handlerFor(bookingBody({}), [provider, provider2], [service, service2]));
    renderFlow();
    fireEvent.click(await screen.findByRole("button", { name: "Select Dr Ann" }));
    fireEvent.click(await screen.findByRole("button", { name: "Select Massage" }));
    await goToForm();
    submitForm();
    fireEvent.click(await screen.findByRole("button", { name: "Book another appointment" }));
    expect(await screen.findByRole("heading", { name: "Choose a provider" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Select Dr Bob" })).toBeInTheDocument();
    expect(screen.queryByText("Booking confirmed")).toBeNull();
    expect(screen.queryByTestId("provider-header")).toBeNull();
  });

  it("shows the lookup box on provider and service steps but not on details or confirmation", async () => {
    mockFetch(handlerFor(bookingBody({}), [provider, provider2], [service, service2]));
    renderFlow();
    fireEvent.click(await screen.findByRole("button", { name: "Select Dr Ann" }));
    expect(screen.getByText(LOOKUP)).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Choose a service" })).toBeInTheDocument();
    expect(screen.getByText(LOOKUP)).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: "Select Massage" }));
    await goToForm();
    expect(screen.queryByText(LOOKUP)).toBeNull();
    submitForm();
    expect(await screen.findByText("Booking confirmed")).toBeInTheDocument();
    expect(screen.queryByText(LOOKUP)).toBeNull();
  });

  it("shows the lookup box on the provider step", async () => {
    mockFetch(handlerFor(bookingBody({}), [provider, provider2], [service, service2]));
    renderFlow();
    await screen.findByRole("button", { name: "Select Dr Bob" });
    expect(screen.getByText(LOOKUP)).toBeInTheDocument();
  });
});
