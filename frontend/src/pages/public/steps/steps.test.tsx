import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { BookingResponse, PublicProvider, PublicService } from "../../../api/publicApi";
import { Confirmation } from "./Confirmation";
import { DurationPicker } from "./DurationPicker";
import { ProviderList } from "./ProviderList";
import { ServiceList } from "./ServiceList";

const provider: PublicProvider = { id: "p1", name: "Ann", description: "Therapist", image_url: "http://x/a.png" };
const service = (booking_type: "free" | "prepay"): PublicService => ({
  id: "s1",
  name: "Massage",
  description: "Relaxing",
  duration_prices: [],
  booking_type,
  session_type: "in_person",
});

describe("ProviderList", () => {
  it("shows name, collapsed description and selects via name target", () => {
    const onSelect = vi.fn();
    render(<ProviderList providers={[provider]} onSelect={onSelect} />);
    expect(screen.getByText("Ann")).toBeTruthy();
    expect(screen.getByRole("button", { name: "More" }).getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(screen.getByRole("button", { name: "Ann" }));
    expect(onSelect).toHaveBeenCalledWith(provider);
  });
});

describe("ServiceList", () => {
  it("shows booking type labels", () => {
    render(<ServiceList services={[service("free"), { ...service("prepay"), id: "s2" }]} onSelect={() => {}} />);
    expect(screen.getByText("Free Appointment Booking (Pay Later)")).toBeTruthy();
    expect(screen.getByText("Prepay")).toBeTruthy();
  });
});

describe("DurationPicker", () => {
  const dps = [
    { duration_minutes: 45 as const, price: "30.00" },
    { duration_minutes: 30 as const, price: "0.00" },
  ];
  it("formats rows and appends pay later for free type with price > 0", () => {
    render(<DurationPicker durationPrices={dps} currency="USD" bookingType="free" onSelect={() => {}} />);
    expect(screen.getByText("45 min · $30.00 · Pay later")).toBeTruthy();
    expect(screen.getByText("30 min · Free")).toBeTruthy();
  });
  it("shows no note for prepay", () => {
    const onSelect = vi.fn();
    render(<DurationPicker durationPrices={dps} currency="USD" bookingType="prepay" onSelect={onSelect} />);
    fireEvent.click(screen.getByText("45 min · $30.00"));
    expect(onSelect).toHaveBeenCalledWith(dps[0]);
  });
});

describe("Confirmation", () => {
  const booking: BookingResponse = {
    id: "b1",
    service_id: "s1",
    service_name: "Massage",
    provider_id: "p1",
    provider_name: "Ann",
    price: "30.00",
    currency: "USD",
    duration_minutes: 45,
    start_datetime: "2025-03-03T10:30:00-05:00",
    end_datetime: "2025-03-03T11:15:00-05:00",
    timezone: "America/Toronto",
    duration: 45,
    status: "confirmed",
    payment_url: null,
    session_type: "in_person",
    location: "Main St",
  };
  it("shows details and pay later note for free type", () => {
    render(<Confirmation booking={booking} bookingType="free" />);
    expect(screen.getByText("Ann")).toBeTruthy();
    expect(screen.getByText("$30.00 · Pay later")).toBeTruthy();
    expect(screen.getByText(/10:30 AM \(America\/Toronto\)/)).toBeTruthy();
  });
  it("omits note for price 0", () => {
    render(<Confirmation booking={{ ...booking, price: "0.00" }} bookingType="free" />);
    expect(screen.getByText("Free")).toBeTruthy();
  });
});

