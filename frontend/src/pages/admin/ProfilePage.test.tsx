import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import ProfilePage from "./ProfilePage";

const tenant = { id: "t1", name: "Acme", tenant_slug: "acme", timezone: "UTC" };

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status });
}

function setup(putResponse: () => Response) {
  const fetchMock = vi.fn(async (_url: string, init?: RequestInit) =>
    init?.method === "PUT" ? putResponse() : json(200, tenant),
  );
  vi.stubGlobal("fetch", fetchMock);
  render(<ProfilePage />);
  return fetchMock;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ProfilePage", () => {
  it("shows the public booking link using the production origin on localhost", async () => {
    setup(() => json(200, tenant));
    const link = await screen.findByRole("link");
    expect(link).toHaveTextContent("https://booking.onekarma.ai/book/acme");
    expect(link).toHaveAttribute("href", "https://booking.onekarma.ai/book/acme");
  });

  it("saves name and timezone and shows Saved", async () => {
    const fetchMock = setup(() => json(200, { ...tenant, name: "New Co", timezone: "Europe/Paris" }));
    fireEvent.change(await screen.findByLabelText("Business name"), { target: { value: "New Co" } });
    fireEvent.change(screen.getByLabelText("Time zone"), { target: { value: "Europe/Paris" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved")).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT")!;
    expect(JSON.parse(put[1]!.body as string)).toEqual({ name: "New Co", timezone: "Europe/Paris" });
  });

  it("shows an error and keeps entered values when saving fails", async () => {
    setup(() => json(500, { detail: "boom" }));
    fireEvent.change(await screen.findByLabelText("Business name"), { target: { value: "Keep Me" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/Could not save/)).toBeInTheDocument();
    expect(screen.getByLabelText("Business name")).toHaveValue("Keep Me");
    expect(screen.queryByText("Saved")).not.toBeInTheDocument();
  });

  it("shows 422 field errors", async () => {
    setup(() =>
      json(422, { detail: [{ loc: ["body", "timezone"], msg: "Invalid timezone" }] }),
    );
    fireEvent.change(await screen.findByLabelText("Time zone"), { target: { value: "Nope/Zone" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Invalid timezone")).toBeInTheDocument();
    expect(screen.getByLabelText("Time zone")).toHaveValue("Nope/Zone");
  });
});
