import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ConflictError, NotFoundError } from "@/api/client";
import type { ManageDetails } from "@/api/manageApi";

vi.mock("@/api/manageApi", () => ({
  getManage: vi.fn(),
  cancelManage: vi.fn(),
  getManageDates: vi.fn(),
  getManageSlots: vi.fn(),
  rescheduleManage: vi.fn(),
  icsDownloadUrl: (t: string) => `/api/public/manage/${t}/calendar.ics`,
}));

import * as api from "@/api/manageApi";
import { ColorModeProvider } from "@/theme/ColorModeProvider";
import ManagePage from "./ManagePage";

const m = vi.mocked(api);

function details(over: Partial<ManageDetails> = {}): ManageDetails {
  return {
    booking_ref: "A1B2C3D4",
    status: "confirmed",
    start_datetime: "2099-01-10T10:00:00+00:00",
    end_datetime: "2099-01-10T10:30:00+00:00",
    timezone: "UTC",
    timezone_abbr: "UTC",
    duration_minutes: 30,
    service_name: "Haircut",
    provider_name: "Pat",
    session_type: "in_person",
    location: "1 Main St",
    map_url: null,
    meeting_link: null,
    price: "45.00",
    hide_price: false,
    currency: "CAD",
    payment_url: null,
    customer_name: "Jane Doe",
    customer_email_masked: "j***@gmail.com",
    tenant: {
      name: "Acme",
      slug: "acme",
      logo_url: null,
      theme: "neutral",
      business_phone: "604-555-0100",
      business_email: "hi@acme.ca",
      provider_label: "Provider",
    },
    cutoff_hours: 24,
    can_cancel: true,
    can_reschedule: true,
    reason: null,
    reschedule_count: 0,
    calendar_links: { google: "https://g.test", outlook: "https://o.test", ics: "https://i.test" },
    book_again_path: "/book/acme",
    ...over,
  };
}

function renderPage(search = "") {
  return render(
    <ColorModeProvider>
    <MemoryRouter initialEntries={[`/manage/tok123${search}`]}>
      <Routes>
        <Route path="/manage/:token" element={<ManagePage />} />
        <Route path="/book/:slug" element={<div>BOOK PAGE</div>} />
      </Routes>
    </MemoryRouter>
    </ColorModeProvider>,
  );
}

const noindex = () => document.head.querySelector('meta[name="robots"][content="noindex"]');

beforeEach(() => {
  vi.resetAllMocks();
});
afterEach(() => cleanup());

describe("ManagePage", () => {
  it("shows loading, then details with masked email and no phone of the customer", async () => {
    let resolve!: (d: ManageDetails) => void;
    m.getManage.mockReturnValue(new Promise((r) => (resolve = r)));
    renderPage();
    expect(screen.getByText("Loading your booking…")).toBeInTheDocument();
    resolve(details());
    expect(await screen.findByText("Haircut")).toBeInTheDocument();
    expect(screen.getByText("j***@gmail.com")).toBeInTheDocument();
    expect(screen.getByText("A1B2C3D4")).toBeInTheDocument();
    expect(screen.queryByText(/phone/i)).toBeNull();
    expect(screen.getByRole("button", { name: "Reschedule" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cancel booking" })).toBeInTheDocument();
    expect(screen.getByTestId("calendar-buttons")).toBeInTheDocument();
  });

  it("shows the not-found message on 404", async () => {
    m.getManage.mockRejectedValue(new NotFoundError());
    renderPage();
    expect(await screen.findByText("This booking link is not valid or has expired.")).toBeInTheDocument();
  });

  it("shows an error with retry that reloads", async () => {
    m.getManage.mockRejectedValueOnce(new Error("boom")).mockResolvedValueOnce(details());
    renderPage();
    expect(await screen.findByText("Something went wrong. Please try again.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Haircut")).toBeInTheDocument();
    expect(m.getManage).toHaveBeenCalledTimes(2);
  });

  it("asks for confirmation before cancelling, then shows the cancelled screen", async () => {
    m.getManage.mockResolvedValue(details());
    m.cancelManage.mockResolvedValue(details({ status: "cancelled", can_cancel: false, can_reschedule: false, reason: "cancelled", calendar_links: null }));
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Cancel booking" }));
    expect(await screen.findByText("Cancel this booking?")).toBeInTheDocument();
    expect(m.cancelManage).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Yes, cancel booking" }));
    expect(await screen.findByText("Your booking was cancelled")).toBeInTheDocument();
    expect(m.cancelManage).toHaveBeenCalledWith("tok123");
    const link = screen.getByRole("link", { name: "Book again" });
    expect(link.getAttribute("href")).toBe("/book/acme");
  });

  it("?action=cancel opens the dialog", async () => {
    m.getManage.mockResolvedValue(details());
    renderPage("?action=cancel");
    expect(await screen.findByText("Cancel this booking?")).toBeInTheDocument();
    expect(m.cancelManage).not.toHaveBeenCalled();
  });

  it("?action=reschedule opens the picker", async () => {
    m.getManage.mockResolvedValue(details());
    m.getManageDates.mockResolvedValue({ timezone: "UTC", dates: [] });
    renderPage("?action=reschedule");
    expect(await screen.findByText("Choose a new time")).toBeInTheDocument();
    await waitFor(() => expect(m.getManageDates).toHaveBeenCalled());
  });

  it("reschedules through the picker to the success screen", async () => {
    const slot = "2099-01-12T17:00:00Z";
    m.getManage.mockResolvedValue(details());
    m.getManageDates.mockResolvedValue({ timezone: "UTC", dates: ["2099-01-12"] });
    m.getManageSlots.mockResolvedValue({ timezone: "UTC", date: "2099-01-12", duration: 30, slots: [slot] });
    m.rescheduleManage.mockResolvedValue(
      details({ start_datetime: "2099-01-12T17:00:00+00:00", end_datetime: "2099-01-12T17:30:00+00:00" }),
    );
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Reschedule" }));
    fireEvent.click(await screen.findByRole("button", { name: /5:00\s?PM/ }));
    expect(await screen.findByText("Confirm new time")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Confirm reschedule" }));
    expect(await screen.findByText("Your booking was rescheduled")).toBeInTheDocument();
    expect(m.rescheduleManage).toHaveBeenCalledWith("tok123", slot);
  });

  it("shows the taken message on 409 and reloads the slots", async () => {
    const slot = "2099-01-12T17:00:00Z";
    m.getManage.mockResolvedValue(details());
    m.getManageDates.mockResolvedValue({ timezone: "UTC", dates: ["2099-01-12"] });
    m.getManageSlots.mockResolvedValue({ timezone: "UTC", date: "2099-01-12", duration: 30, slots: [slot] });
    m.rescheduleManage.mockRejectedValue(new ConflictError({ detail: "That time was just taken" }));
    renderPage("?action=reschedule");
    fireEvent.click(await screen.findByRole("button", { name: /5:00\s?PM/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Confirm reschedule" }));
    expect(await screen.findByText("That time was just taken. Please choose another time.")).toBeInTheDocument();
    await waitFor(() => expect(m.getManageDates).toHaveBeenCalledTimes(2));
    expect(await screen.findByText("Choose a new time")).toBeInTheDocument();
  });

  it("hides calendar buttons for a cancelled booking", async () => {
    m.getManage.mockResolvedValue(
      details({ status: "cancelled", can_cancel: false, can_reschedule: false, reason: "cancelled", calendar_links: null }),
    );
    renderPage();
    expect(await screen.findByText("This booking was cancelled.")).toBeInTheDocument();
    expect(screen.queryByTestId("calendar-buttons")).toBeNull();
    expect(screen.getByText(/Contact Acme at 604-555-0100 \/ hi@acme.ca/)).toBeInTheDocument();
  });

  it("adds a noindex meta while mounted and removes it after unmount", async () => {
    m.getManage.mockResolvedValue(details());
    const { unmount } = renderPage();
    expect(noindex()).not.toBeNull();
    await screen.findByText("Haircut");
    unmount();
    expect(noindex()).toBeNull();
  });
});

