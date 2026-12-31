import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import fc from "fast-check";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PublicProvider, PublicService } from "../../../api/publicApi";
import { ProviderList } from "./ProviderList";
import { ServiceList } from "./ServiceList";

afterEach(cleanup);

const nameArb = fc.stringMatching(/^[A-Za-z]{3,12}$/);
const descArb = fc.stringMatching(/^[A-Za-z]{1,10}( [A-Za-z]{1,10}){0,5}$/);

describe("Feature: booking-cards-availability, Property 12: Disclosure toggle never selects", () => {
  it("provider card toggle flips aria-expanded and never selects", () => {
    fc.assert(
      fc.property(nameArb, descArb, (name, description) => {
        const onSelect = vi.fn();
        const provider: PublicProvider = { id: "p1", name, description, image_url: null, availability: [] };
        render(<ProviderList providers={[provider]} onSelect={onSelect} />);
        const toggle = screen.getByRole("button", { name: "More" });
        expect(toggle.getAttribute("aria-expanded")).toBe("false");
        fireEvent.click(toggle);
        expect(screen.getByRole("button", { name: "Less" }).getAttribute("aria-expanded")).toBe("true");
        fireEvent.click(screen.getByRole("button", { name: "Less" }));
        expect(screen.getByRole("button", { name: "More" }).getAttribute("aria-expanded")).toBe("false");
        expect(onSelect).not.toHaveBeenCalled();
        cleanup();
      }),
      { numRuns: 100 },
    );
  });

  it("service card toggle flips aria-expanded and never selects", () => {
    fc.assert(
      fc.property(nameArb, descArb, (name, description) => {
        const onSelect = vi.fn();
        const service: PublicService = {
          id: "s1",
          name,
          description,
          duration_prices: [],
          booking_type: "free",
          session_type: "in_person",
        };
        render(<ServiceList services={[service]} onSelect={onSelect} />);
        const toggle = screen.getByRole("button", { name: "More" });
        expect(toggle.getAttribute("aria-expanded")).toBe("false");
        fireEvent.click(toggle);
        expect(screen.getByRole("button", { name: "Less" }).getAttribute("aria-expanded")).toBe("true");
        fireEvent.click(screen.getByRole("button", { name: "Less" }));
        expect(screen.getByRole("button", { name: "More" }).getAttribute("aria-expanded")).toBe("false");
        expect(onSelect).not.toHaveBeenCalled();
        cleanup();
      }),
      { numRuns: 100 },
    );
  });
});
