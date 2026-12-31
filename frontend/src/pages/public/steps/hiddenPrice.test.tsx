import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { PublicService } from "../../../api/publicApi";
import { durationRowLabel } from "./DurationPicker";
import { ServiceCard } from "./ServiceList";

const svc = (duration_prices: PublicService["duration_prices"]): PublicService =>
  ({ id: "s1", name: "Cut", booking_type: "free", duration_prices }) as PublicService;

describe("hidden price display", () => {
  it("duration row shows Price on request without pay later note", () => {
    expect(durationRowLabel({ duration_minutes: 45, price: null, hide_price: true }, "CAD", "free")).toBe(
      "45 min · Price on request",
    );
    expect(durationRowLabel({ duration_minutes: 45, price: "30.00", hide_price: true }, "CAD", "free")).toBe(
      "45 min · Price on request",
    );
  });

  it("visible duration rows are unchanged", () => {
    expect(durationRowLabel({ duration_minutes: 45, price: "30.00" }, "CAD", "free")).toContain("Pay later");
    expect(durationRowLabel({ duration_minutes: 45, price: "30.00" }, "CAD", "prepay")).not.toContain("Pay later");
  });

  it("service card shows Price on request when all hidden", () => {
    render(<ServiceCard service={svc([{ duration_minutes: 30, price: null, hide_price: true }])} currency="CAD" />);
    expect(screen.getByText("Price on request")).toBeInTheDocument();
  });

  it("service card shows From for several visible options", () => {
    render(
      <ServiceCard
        service={svc([
          { duration_minutes: 30, price: "20.00" },
          { duration_minutes: 60, price: "40.00" },
        ])}
        currency="CAD"
      />,
    );
    expect(screen.getByText(/^From /)).toBeInTheDocument();
  });

  it("service card shows chip for single visible option", () => {
    render(<ServiceCard service={svc([{ duration_minutes: 30, price: "20.00" }])} currency="CAD" />);
    expect(screen.getByText(/^30 min · /)).toBeInTheDocument();
  });
});
