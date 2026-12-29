import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PublicBookingFlow } from "./PublicBookingFlow";

const tenant = { name: "Acme Spa", timezone: "UTC", tenant_slug: "acme" };
const service = {
  id: "svc1",
  name: "Massage",
  description: "Relaxing",
  image_url: null,
  durations: [30],
  price: 0,
  booking_type: "free",
  session_type: "in_person",
};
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

function baseHandler(over: Handler): Handler {
  return (req) => {
    const p = req.path;
    if (p.endsWith("/bookings")) return over(req);
    if (p.endsWith("/slots")) return over(req);
    if (p.endsWith("/services/svc1")) return { status: 200, body: service };
    if (p.endsWith("/services")) return { status: 200, body: [service] };
    return { status: 200, body: tenant };
  };
}

async function goToForm() {
  fireEvent.click(await screen.findByRole("button", { name: "View times" }));
  const list = await screen.findByRole("list");
  fireEvent.click(list.querySelector("button")!);
  await screen.findByLabelText("Name");
}

function submitForm() {
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Ann" } });
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "ann@example.com" } });
  fireEvent.change(screen.getByLabelText("Phone"), { target: { value: "12345" } });
  fireEvent.click(screen.getByRole("button", { name: "Book" }));
}

const bookingBody = (over: object) => ({
  id: "b1",
  service_id: "svc1",
  service_name: "Massage",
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
  afterEach(() => vi.unstubAllGlobals());

  it("shows 'Tenant not found' when the slug is unknown (404)", async () => {
    mockFetch(() => ({ status: 404, body: { detail: "Not found" } }));
    render(<PublicBookingFlow slug="nope" />);
    expect(await screen.findByText("Tenant not found")).toBeInTheDocument();
  });

  it("shows a message when no slots are available", async () => {
    mockFetch(
      baseHandler(() => ({ status: 200, body: { timezone: "UTC", date: "2030-01-01", duration: 30, slots: [] } })),
    );
    render(<PublicBookingFlow slug="acme" />);
    fireEvent.click(await screen.findByRole("button", { name: "View times" }));
    expect(await screen.findByText("No times are available for this date.")).toBeInTheDocument();
  });

  it("redirects to payment_url when a pending booking is created", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    mockFetch(
      baseHandler((req) =>
        req.path.endsWith("/slots")
          ? { status: 200, body: { timezone: "UTC", date: "2030-01-01", duration: 30, slots: [SLOT] } }
          : {
              status: 201,
              body: bookingBody({ status: "pending", payment_url: "https://pay.example.com/x" }),
            },
      ),
    );
    render(<PublicBookingFlow slug="acme" />);
    await goToForm();
    submitForm();
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://pay.example.com/x"));
  });

  it("returns to the slot picker with a notice and refetches slots on 409", async () => {
    const fn = mockFetch(
      baseHandler((req) =>
        req.path.endsWith("/slots")
          ? { status: 200, body: { timezone: "UTC", date: "2030-01-01", duration: 30, slots: [SLOT] } }
          : { status: 409, body: { detail: "taken" } },
      ),
    );
    render(<PublicBookingFlow slug="acme" />);
    await goToForm();
    expect(slotCalls(fn)).toBe(1);
    submitForm();
    expect(await screen.findByText(/That time was just taken/)).toBeInTheDocument();
    await waitFor(() => expect(slotCalls(fn)).toBe(2));
    expect(await screen.findByRole("list")).toBeInTheDocument();
  });
});
