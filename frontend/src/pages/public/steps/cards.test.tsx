import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { PublicProvider, PublicService } from "../../../api/publicApi";
import { ProviderList } from "./ProviderList";
import { ServiceCard } from "./ServiceList";

const provider = (over: Partial<PublicProvider> = {}): PublicProvider => ({
  id: "p1",
  name: "Ann Lee",
  description: "Line one\nLine two",
  image_url: null,
  availability: [{ days: [0, 1], start: "11:00", end: "17:00" }],
  ...over,
});

const service = (over: Partial<PublicService> = {}): PublicService => ({
  id: "s1",
  name: "Massage",
  description: "Relaxing",
  duration_prices: [{ duration_minutes: 30, price: "40.00" }],
  booking_type: "prepay",
  session_type: "in_person",
  ...over,
});

describe("ProviderList cards", () => {
  it("shows initials fallback when there is no photo", () => {
    render(<ProviderList providers={[provider()]} onSelect={() => {}} />);
    expect(screen.getByText("AL")).toBeTruthy();
  });

  it("shows availability lines", () => {
    render(<ProviderList providers={[provider()]} onSelect={() => {}} />);
    expect(screen.getByText("Mon, Tue 11 AM–5 PM")).toBeTruthy();
  });

  it("shows No set hours when availability is empty", () => {
    render(<ProviderList providers={[provider({ availability: [] })]} onSelect={() => {}} />);
    expect(screen.getByText("No set hours")).toBeTruthy();
  });

  it("collapses the description by default and expands with pre-line content", () => {
    render(<ProviderList providers={[provider()]} onSelect={() => {}} />);
    expect(screen.queryByText(/Line one/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "More" }));
    const content = screen.getByText(/Line one/);
    expect(content.textContent).toBe("Line one\nLine two");
    expect(content.className).toContain("whitespace-pre-line");
  });

  it("renders no disclosure for an empty description", () => {
    render(<ProviderList providers={[provider({ description: "" })]} onSelect={() => {}} />);
    expect(screen.queryByRole("button", { name: "More" })).toBeNull();
  });

  it("Select button calls onSelect", () => {
    const onSelect = vi.fn();
    const p = provider();
    render(<ProviderList providers={[p]} onSelect={onSelect} />);
    fireEvent.click(screen.getByRole("button", { name: "Select Ann Lee" }));
    expect(onSelect).toHaveBeenCalledWith(p);
  });
});

describe("ServiceCard", () => {
  it("shows a price chip for a single duration option", () => {
    render(<ServiceCard service={service()} currency="USD" onSelect={() => {}} />);
    expect(screen.getByText("30 min · $40.00")).toBeTruthy();
  });

  it("shows From for several duration options", () => {
    const s = service({
      duration_prices: [
        { duration_minutes: 30, price: "40.00" },
        { duration_minutes: 60, price: "70.00" },
      ],
    });
    render(<ServiceCard service={s} currency="USD" onSelect={() => {}} />);
    expect(screen.getByText("From $40.00")).toBeTruthy();
  });

  it("Select button calls onSelect", () => {
    const onSelect = vi.fn();
    const s = service();
    render(<ServiceCard service={s} currency="USD" onSelect={onSelect} />);
    fireEvent.click(screen.getByRole("button", { name: "Select Massage" }));
    expect(onSelect).toHaveBeenCalledWith(s);
  });

  it("has no Select button without onSelect", () => {
    render(<ServiceCard service={service()} currency="USD" />);
    expect(screen.queryByRole("button", { name: "Select Massage" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Massage" })).toBeNull();
  });
});
