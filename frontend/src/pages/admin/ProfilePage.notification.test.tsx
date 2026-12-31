import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import ProfilePage from "./ProfilePage";

const tenant = { id: "t1", name: "Acme", tenant_slug: "acme", timezone: "UTC", currency: "CAD" };
function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status });
}
function setup(putResponse: () => Response, initial: object = tenant) {
  const fetchMock = vi.fn(async (_url: string, init?: RequestInit) =>
    init?.method === "PUT" ? putResponse() : json(200, initial),
  );
  vi.stubGlobal("fetch", fetchMock);
  render(<ProfilePage />);
  return fetchMock;
}
function putBody(fetchMock: ReturnType<typeof vi.fn>) {
  const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT")!;
  return JSON.parse(put[1]!.body as string);
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ProfilePage notification email", () => {
  it("shows an email input with the helper text", async () => {
    setup(() => json(200, tenant));
    const input = await screen.findByLabelText("Notification email (optional)");
    expect(input).toHaveAttribute("type", "email");
    expect(
      screen.getByText("Booking emails go to this address. If empty, they go to all admins."),
    ).toBeInTheDocument();
  });

  it("sends the trimmed value", async () => {
    const fm = setup(() => json(200, tenant));
    fireEvent.change(await screen.findByLabelText("Notification email (optional)"), {
      target: { value: "  boss@acme.com  " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(putBody(fm).notification_email).toBe("boss@acme.com");
  });

  it("sends an empty string to clear a stored value", async () => {
    const fm = setup(() => json(200, tenant), { ...tenant, notification_email: "old@acme.com" });
    const input = await screen.findByLabelText("Notification email (optional)");
    expect(input).toHaveValue("old@acme.com");
    fireEvent.change(input, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(putBody(fm).notification_email).toBe("");
  });

  it("shows the 422 field error for notification_email", async () => {
    setup(() =>
      json(422, { detail: [{ loc: ["body", "notification_email"], msg: "Invalid email address" }] }),
    );
    fireEvent.change(await screen.findByLabelText("Notification email (optional)"), {
      target: { value: "bad@x" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Invalid email address")).toBeInTheDocument();
  });
});
