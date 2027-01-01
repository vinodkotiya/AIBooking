import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import ProfilePage from "./ProfilePage";

const tenant = { id: "t1", name: "Acme", tenant_slug: "acme", timezone: "UTC", currency: "CAD" };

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
    const [link, chat] = await screen.findAllByRole("link");
    expect(link).toHaveTextContent("https://booking.onekarma.ai/book/acme");
    expect(link).toHaveAttribute("href", "https://booking.onekarma.ai/book/acme");
    expect(chat).toHaveAttribute("href", "https://booking.onekarma.ai/chat/acme");
    expect(screen.getByRole("button", { name: "Copy chat link" })).toBeTruthy();
  });

  it("saves name and timezone and shows Saved", async () => {
    const fetchMock = setup(() => json(200, { ...tenant, name: "New Co", timezone: "Europe/Paris" }));
    fireEvent.change(await screen.findByLabelText("Business name"), { target: { value: "New Co" } });
    fireEvent.change(screen.getByLabelText("Time zone"), { target: { value: "Europe/Paris" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved")).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT")!;
    expect(JSON.parse(put[1]!.body as string)).toEqual({ name: "New Co", timezone: "Europe/Paris", currency: "CAD", theme: "neutral", provider_label: "Provider", logo_url: "", notification_email: "", business_phone: "", business_email: "", cancellation_cutoff_hours: 24 });
  });

  it("saves the selected Wellness theme and previews it", async () => {
    const fetchMock = setup(() => json(200, { ...tenant, theme: "wellness" }));
    fireEvent.click(await screen.findByRole("radio", { name: "Wellness" }));
    expect(screen.getByRole("radio", { name: "Wellness" })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByText("Preview").closest("[data-theme]")).toHaveAttribute("data-theme", "wellness");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved")).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT")!;
    expect(JSON.parse(put[1]!.body as string).theme).toBe("wellness");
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

  it("defaults to CAD when currency is absent, lists common codes first, and saves the selection", async () => {
    const { currency: _c, ...noCurrency } = tenant;
    const fetchMock = vi.fn(async (_u: string, init?: RequestInit) =>
      init?.method === "PUT" ? json(200, { ...noCurrency, currency: "EUR" }) : json(200, noCurrency),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<ProfilePage />);
    const select = (await screen.findByLabelText("Currency")) as HTMLSelectElement;
    expect(select).toHaveValue("CAD");
    expect(select.className).toContain("min-h-[44px]");
    expect(Array.from(select.options).slice(0, 6).map((o) => o.value)).toEqual([
      "CAD", "USD", "EUR", "GBP", "INR", "AUD",
    ]);
    fireEvent.change(select, { target: { value: "EUR" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved")).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT")!;
    expect(JSON.parse(put[1]!.body as string).currency).toBe("EUR");
  });

  it("keeps the selected currency and shows an error when saving fails", async () => {
    setup(() => json(500, { detail: "boom" }));
    fireEvent.change(await screen.findByLabelText("Currency"), { target: { value: "GBP" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/Could not save/)).toBeInTheDocument();
    expect(screen.getByLabelText("Currency")).toHaveValue("GBP");
  });

  it("updates the preview as the label is typed and saves it", async () => {
    const fetchMock = setup(() => json(200, { ...tenant, provider_label: "Consultant" }));
    fireEvent.change(await screen.findByLabelText("Provider label"), { target: { value: "Consultant" } });
    const preview = screen.getByTestId("provider-label-preview");
    expect(preview).toHaveTextContent("Choose a consultant");
    expect(preview).toHaveTextContent("Consultants");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved")).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT")!;
    expect(JSON.parse(put[1]!.body as string).provider_label).toBe("Consultant");
  });

  it("fills the label from an example chip", async () => {
    setup(() => json(200, tenant));
    fireEvent.click(await screen.findByRole("button", { name: "Consultant" }));
    expect(screen.getByLabelText("Provider label")).toHaveValue("Consultant");
    expect(screen.getByTestId("provider-label-preview")).toHaveTextContent("Choose a consultant");
  });

  it("shows a 422 provider_label field error", async () => {
    setup(() => json(422, { detail: [{ loc: ["body", "provider_label"], msg: "Label too long" }] }));
    fireEvent.change(await screen.findByLabelText("Provider label"), { target: { value: "X" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Label too long")).toBeInTheDocument();
  });

  it("sends a trimmed logo_url and shows a fallback when the image fails", async () => {
    const fetchMock = setup(() => json(200, tenant));
    const input = await screen.findByLabelText("Business logo URL");
    fireEvent.change(input, { target: { value: " https://x.test/a.png " } });
    const img = screen.getByAltText("Logo preview");
    fireEvent.error(img);
    expect(screen.getByText("Logo could not be loaded")).toBeInTheDocument();
    fireEvent.change(input, { target: { value: "https://x.test/b.png" } });
    expect(screen.queryByText("Logo could not be loaded")).not.toBeInTheDocument();
    fireEvent.change(input, { target: { value: " https://x.test/a.png " } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved")).toBeInTheDocument();
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT")!;
    expect(JSON.parse(put[1]!.body as string).logo_url).toBe("https://x.test/a.png");
  });

  it("shows a 422 logo_url field error", async () => {
    setup(() => json(422, { detail: [{ loc: ["body", "logo_url"], msg: "Bad logo URL" }] }));
    fireEvent.change(await screen.findByLabelText("Business logo URL"), { target: { value: "https://x.test/a.png" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Bad logo URL")).toBeInTheDocument();
  });
});

