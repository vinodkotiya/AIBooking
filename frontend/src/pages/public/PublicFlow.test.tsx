import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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
  booking_type: "prepay",
  session_type: "in_person",
};
const service2 = { ...service, id: "svc2", name: "Facial", description: "Glow" };
const SLOT = "2030-01-01T10:00:00+00:00";

type Handler = (req: { method: string; path: string }) => { status: number; body?: unknown };

function json(status: number, body?: unknown): Response {
  return new Response(body === undefined ? "" : JSON.stringify(body), { status });
}

function mockFetch(handler: Handler) {
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const r = handler({ method: init?.method ?? "GET", path: url.pathname });
    return json(r.status, r.body);
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

const slotCalls = (fn: ReturnType<typeof mockFetch>) =>
  fn.mock.calls.filter(([u]) => String(u).includes("/slots")).length;

/** Default fixture: one provider with a single service, so the flow skips the service step. */
function baseHandler(
  over: Handler,
  providers: unknown[] = [provider],
  services: unknown[] | "error" = [service],
  tenantDoc: object = tenant,
): Handler {
  return (req) => {
    const p = req.path;
    if (p.endsWith("/available-dates")) return { status: 200, body: { timezone: "UTC", dates: [todayInZone("UTC")] } };
    if (p.endsWith("/bookings") || p.endsWith("/slots")) return over(req);
    if (p.endsWith("/services"))
      return services === "error" ? { status: 500, body: { detail: "boom" } } : { status: 200, body: services };
    if (p.endsWith("/providers")) return { status: 200, body: providers };
    return { status: 200, body: tenantDoc };
  };
}

const renderFlow = () =>
  render(<ColorModeProvider><PublicBookingFlow slug="acme" /></ColorModeProvider>);

// The step indicator is also a list; the slot grid is the list that contains buttons.
const findSlotList = () =>
  waitFor(() => {
    const l = screen.getAllByRole("list").find((x) => x.querySelector("button"));
    if (!l) throw new Error("slot list not found");
    return l;
  });

async function goToForm() {
  // One provider with one service: the flow skips straight to the duration step.
  fireEvent.click(await screen.findByRole("button", { name: /30 min/ }));
  const list = await findSlotList();
  fireEvent.click(list.querySelector("button")!);
  await screen.findByLabelText("Name");
}

function submitForm() {
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Ann" } });
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "ann@example.com" } });
  fireEvent.change(screen.getByLabelText("Phone"), { target: { value: "12345" } });
  fireEvent.click(screen.getByRole("button", { name: "Book" }));
}

const slotsBody = (slots: string[]) => ({
  status: 200,
  body: { timezone: "UTC", date: "2030-01-01", duration: 30, slots },
});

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
  ...over,
});

describe("public booking flow", () => {
  beforeEach(() => vi.unstubAllGlobals());
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("shows 'Tenant not found' when the slug is unknown (404)", async () => {
    mockFetch(() => ({ status: 404, body: { detail: "Not found" } }));
    render(<ColorModeProvider><PublicBookingFlow slug="nope" /></ColorModeProvider>);
    expect(await screen.findByText("Tenant not found")).toBeInTheDocument();
  });

  it("shows the empty-state message when there are no providers", async () => {
    mockFetch(baseHandler(() => slotsBody([]), []));
    renderFlow();
    expect(await screen.findByText("No bookings are currently available.")).toBeInTheDocument();
  });

  it("starts at the provider step when there are several providers", async () => {
    mockFetch(baseHandler(() => slotsBody([]), [provider, provider2], [service, service2]));
    renderFlow();
    expect(await screen.findByRole("button", { name: "Select Dr Bob" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Select Dr Ann" }));
    expect(await screen.findByRole("button", { name: "Massage" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Back/ }));
    expect(await screen.findByRole("button", { name: "Select Dr Bob" })).toBeInTheDocument();
  });

  it("skips the provider step for a single provider and goes back through steps", async () => {
    mockFetch(baseHandler(() => slotsBody([SLOT]), [provider], [service, service2]));
    renderFlow();
    fireEvent.click(await screen.findByRole("button", { name: "Select Massage" }));
    expect(await screen.findByRole("button", { name: /30 min/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Back/ }));
    expect(await screen.findByRole("button", { name: "Select Massage" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Back/ })).toBeNull();
  });

  it("shows the provider header on service, duration and slot steps for a single provider", async () => {
    mockFetch(baseHandler(() => slotsBody([SLOT]), [provider], [service, service2]));
    renderFlow();
    fireEvent.click(await screen.findByRole("button", { name: "Select Massage" }));
    expect(screen.getByTestId("provider-header").textContent).toContain("Dr Ann");
    fireEvent.click(await screen.findByRole("button", { name: /30 min/ }));
    await findSlotList();
    expect(screen.getByTestId("provider-header").textContent).toContain("Dr Ann");
  });

  it("shows a message when no slots are available", async () => {
    mockFetch(baseHandler(() => slotsBody([])));
    renderFlow();
    fireEvent.click(await screen.findByRole("button", { name: /30 min/ }));
    expect(await screen.findByText("No times are available for this date.")).toBeInTheDocument();
  });

  it("skips the service step for a single-service provider and shows the service card above the durations", async () => {
    mockFetch(baseHandler(() => slotsBody([SLOT]), [provider, provider2], [service]));
    renderFlow();
    fireEvent.click(await screen.findByRole("button", { name: "Select Dr Ann" }));
    const duration = await screen.findByRole("button", { name: /30 min/ });
    expect(screen.queryByRole("heading", { name: "Choose a service" })).toBeNull();
    // Read-only service card: name is visible but not a select button.
    const name = screen.getByText("Massage");
    expect(screen.queryByRole("button", { name: "Select Massage" })).toBeNull();
    expect(name.compareDocumentPosition(duration) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Choose a duration" })).toBeInTheDocument();
  });

  it("goes back from a skipped-service duration step to the provider step", async () => {
    mockFetch(baseHandler(() => slotsBody([SLOT]), [provider, provider2], [service]));
    renderFlow();
    fireEvent.click(await screen.findByRole("button", { name: "Select Dr Ann" }));
    await screen.findByRole("button", { name: /30 min/ });
    fireEvent.click(screen.getByRole("button", { name: /Back/ }));
    expect(await screen.findByRole("heading", { name: "Choose a provider" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Select Dr Bob" })).toBeInTheDocument();
  });

  it("shows no Back button on duration for a single provider with a single service", async () => {
    mockFetch(baseHandler(() => slotsBody([SLOT])));
    renderFlow();
    await screen.findByRole("button", { name: /30 min/ });
    expect(screen.queryByRole("button", { name: /Back/ })).toBeNull();
  });

  it("uses the tenant provider_label in the provider step heading", async () => {
    mockFetch(
      baseHandler(() => slotsBody([]), [provider, provider2], [service], {
        ...tenant,
        provider_label: "Consultant",
      }),
    );
    renderFlow();
    expect(await screen.findByRole("heading", { name: "Choose a consultant" })).toBeInTheDocument();
  });

  it("stays on the service step with an error message when services fail to load", async () => {
    mockFetch(baseHandler(() => slotsBody([]), [provider, provider2], "error"));
    renderFlow();
    fireEvent.click(await screen.findByRole("button", { name: "Select Dr Ann" }));
    expect(await screen.findByText("Something went wrong. Please try again.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Choose a service" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /30 min/ })).toBeNull();
  });

  it("redirects to payment_url when a pending booking is created", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    const fn = mockFetch(
      baseHandler((req) =>
        req.path.endsWith("/slots")
          ? slotsBody([SLOT])
          : { status: 201, body: bookingBody({ status: "pending", payment_url: "https://pay.example.com/x" }) },
      ),
    );
    renderFlow();
    await goToForm();
    submitForm();
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://pay.example.com/x"));
    const post = fn.mock.calls.find(([, init]) => init?.method === "POST");
    expect(JSON.parse(String(post![1]!.body))).toMatchObject({
      provider_id: "p1",
      service_id: "svc1",
      duration: 30,
    });
  });

  it("shows the confirmation without redirect when payment_url is null", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    mockFetch(
      baseHandler((req) =>
        req.path.endsWith("/slots") ? slotsBody([SLOT]) : { status: 201, body: bookingBody({}) },
      ),
    );
    renderFlow();
    await goToForm();
    submitForm();
    expect(await screen.findByText("Booking confirmed")).toBeInTheDocument();
    expect(assign).not.toHaveBeenCalled();
  });

  it("returns to the slot picker with a notice and refetches slots on 409", async () => {
    const fn = mockFetch(
      baseHandler((req) =>
        req.path.endsWith("/slots") ? slotsBody([SLOT]) : { status: 409, body: { detail: "taken" } },
      ),
    );
    renderFlow();
    await goToForm();
    expect(slotCalls(fn)).toBe(1);
    submitForm();
    expect(await screen.findByText(/That time was just taken/)).toBeInTheDocument();
    await waitFor(() => expect(slotCalls(fn)).toBe(2));
    expect(await findSlotList()).toBeInTheDocument();
  });
});
