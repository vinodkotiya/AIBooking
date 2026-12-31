// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { BookingResponse } from "../../../api/publicApi";
import { PAY_LATER_NOTE } from "../../../lib/format";
import { Confirmation } from "./Confirmation";

afterEach(cleanup);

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

describe("Confirmation logo, price on request, pay-later link", () => {
  it("shows Price on request and no Pay later note for null price", () => {
    const { container } = render(<Confirmation booking={{ ...booking, price: null }} bookingType="free" />);
    expect(container.textContent).toContain("Price on request");
    expect(container.textContent).not.toContain(PAY_LATER_NOTE);
  });

  it("renders the logo and hides it on error", () => {
    render(<Confirmation booking={booking} logoUrl="https://x.test/l.png" businessName="Acme" />);
    const img = screen.getByAltText("Acme");
    expect(img.getAttribute("src")).toBe("https://x.test/l.png");
    expect(img.className).toContain("max-h-8");
    expect(img.className).toContain("object-contain");
    fireEvent.error(img);
    expect(screen.queryByAltText("Acme")).toBeNull();
  });

  it("renders no logo without logoUrl", () => {
    const { container } = render(<Confirmation booking={booking} />);
    expect(container.querySelector("img")).toBeNull();
  });

  it("renders the pay-later link with safe attributes", () => {
    render(<Confirmation booking={{ ...booking, pay_later_url: "https://pay.test/x" }} bookingType="free" />);
    const a = screen.getByText("Pay online now (optional)").closest("a")!;
    expect(a.getAttribute("href")).toBe("https://pay.test/x");
    expect(a.getAttribute("target")).toBe("_blank");
    expect(a.getAttribute("rel")).toBe("noopener noreferrer");
  });

  it("omits the pay-later link when pay_later_url is absent", () => {
    render(<Confirmation booking={booking} bookingType="free" />);
    expect(screen.queryByText("Pay online now (optional)")).toBeNull();
  });
});
