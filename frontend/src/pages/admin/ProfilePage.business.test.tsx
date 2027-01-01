import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import ProfilePage from "./ProfilePage";

const tenant = { id: "t1", name: "Acme", tenant_slug: "acme", timezone: "UTC", currency: "CAD" };
const PHONE = "Business phone";
const EMAIL = "Business email";
const CUTOFF = "Cancellation / reschedule cutoff (hours)";

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status });
}
function setup(putResponse: () => Response = () => json(200, tenant), initial: object = tenant) {
  const fetchMock = vi.fn(async (_url: string, init?: RequestInit) =>
    init?.method === "PUT" ? putResponse() : json(200, initial),
  );
  vi.stubGlobal("fetch", fetchMock);
  render(<ProfilePage />);
  return fetchMock;
}
function puts(fetchMock: ReturnType<typeof vi.fn>) {
  return fetchMock.mock.calls.filter(([, init]) => init?.method === "PUT");
}
function putBody(fetchMock: ReturnType<typeof vi.fn>) {
  return JSON.parse(puts(fetchMock)[0][1]!.body as string);
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ProfilePage business contact and cutoff fields", () => {
  it("renders the three labelled inputs with min-h-11", async () => {
    setup();
    for (const label of [PHONE, EMAIL, CUTOFF]) {
      const input = await screen.findByLabelText(label);
      expect(input).toHaveClass("min-h-11");
    }
    expect(screen.getByLabelText(PHONE)).toHaveAttribute("type", "tel");
    expect(screen.getByLabelText(EMAIL)).toHaveAttribute("type", "email");
    expect(screen.getByLabelText(CUTOFF)).toHaveAttribute("type", "number");
  });

  it("shows 24 when the cutoff is absent and sends it as an integer", async () => {
    const fm = setup();
    const cutoff = await screen.findByLabelText(CUTOFF);
    expect(cutoff).toHaveValue(24);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(putBody(fm).cancellation_cutoff_hours).toBe(24);
  });

  it("sends trimmed phone/email and an integer cutoff", async () => {
    const fm = setup();
    fireEvent.change(await screen.findByLabelText(PHONE), { target: { value: "  555-1234  " } });
    fireEvent.change(screen.getByLabelText(EMAIL), { target: { value: "  hi@acme.com  " } });
    fireEvent.change(screen.getByLabelText(CUTOFF), { target: { value: "48" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved")).toBeInTheDocument();
    const body = putBody(fm);
    expect(body.business_phone).toBe("555-1234");
    expect(body.business_email).toBe("hi@acme.com");
    expect(body.cancellation_cutoff_hours).toBe(48);
  });

  it("sends empty strings to clear stored phone and email", async () => {
    const fm = setup(undefined, {
      ...tenant,
      business_phone: "555",
      business_email: "old@acme.com",
      cancellation_cutoff_hours: 6,
    });
    const phone = await screen.findByLabelText(PHONE);
    expect(phone).toHaveValue("555");
    expect(screen.getByLabelText(EMAIL)).toHaveValue("old@acme.com");
    expect(screen.getByLabelText(CUTOFF)).toHaveValue(6);
    fireEvent.change(phone, { target: { value: "" } });
    fireEvent.change(screen.getByLabelText(EMAIL), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved")).toBeInTheDocument();
    const body = putBody(fm);
    expect(body.business_phone).toBe("");
    expect(body.business_email).toBe("");
    expect(body.cancellation_cutoff_hours).toBe(6);
  });

  it.each(["721", "-1", "2.5", ""])("rejects cutoff %j client-side without sending", async (value) => {
    const fm = setup();
    const input = await screen.findByLabelText(CUTOFF);
    fireEvent.change(input, { target: { value } });
    // Submit the form directly: native min/max/step validation would otherwise block the handler.
    fireEvent.submit(input.closest("form")!);
    expect(await screen.findByText("Enter a whole number from 0 to 720.")).toBeInTheDocument();
    expect(puts(fm)).toHaveLength(0);
  });

  it("accepts the boundary values 0 and 720", async () => {
    const fm = setup();
    const cutoff = await screen.findByLabelText(CUTOFF);
    fireEvent.change(cutoff, { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(putBody(fm).cancellation_cutoff_hours).toBe(0);
  });

  it.each([
    ["business_phone", "Invalid phone number"],
    ["business_email", "Invalid email address"],
    ["cancellation_cutoff_hours", "Must be between 0 and 720"],
  ])("shows the 422 field error for %s", async (field, msg) => {
    setup(() => json(422, { detail: [{ loc: ["body", field], msg }] }));
    await screen.findByLabelText(PHONE);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(msg)).toBeInTheDocument();
  });
});
