import { createElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import fc from "fast-check";
import ProviderDetail, { providerUpdateBody } from "./ProviderDetail";
import type { Provider, WeeklyWindow } from "../../api/adminProviders";

const nullableText = fc.option(fc.string({ maxLength: 40 }), { nil: null });
const windowArb: fc.Arbitrary<WeeklyWindow> = fc.record({
  weekday: fc.integer({ min: 0, max: 6 }),
  start: fc.constant("09:00"),
  end: fc.constant("17:00"),
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Feature: logo-hideprice-paylink, Property 13: Weekly-hours save preserves contact details", () => {
  /** **Validates: Requirements 7.5** */
  it("providerUpdateBody(provider, {weekly_hours}) keeps contact_email/contact_phone", () => {
    fc.assert(
      fc.property(
        nullableText,
        nullableText,
        fc.array(windowArb, { maxLength: 10 }),
        fc.array(windowArb, { maxLength: 10 }),
        fc.string({ minLength: 1, maxLength: 20 }),
        (email, phone, oldHours, newHours, name) => {
          const provider = {
            id: "p1",
            name,
            description: "",
            buffer_minutes: 0,
            weekly_hours: oldHours,
            active: true,
            contact_email: email,
            contact_phone: phone,
          } as unknown as Provider;
          const body = providerUpdateBody(provider, { weekly_hours: newHours });
          expect(body.contact_email).toBe(email);
          expect(body.contact_phone).toBe(phone);
          expect(body.weekly_hours).toEqual(newHours);
        },
      ),
      { numRuns: 100 },
    );
  });
});

describe("ProviderDetail contact inputs", () => {
  it("renders email/tel inputs with autocomplete and private helper text", async () => {
    const provider = {
      id: "p1", name: "Dr Ann", description: "", buffer_minutes: 0, weekly_hours: [], active: true,
      contact_email: "a@b.co", contact_phone: "555",
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        new Response(
          JSON.stringify(
            url.includes("/admin/providers/p1") ? provider : url.includes("/admin/tenant") ? { currency: "CAD", timezone: "UTC" } : [],
          ),
          { status: 200 },
        ),
      ),
    );
    render(
      createElement(
        MemoryRouter,
        { initialEntries: ["/admin/providers/p1"] },
        createElement(
          Routes,
          null,
          createElement(Route, { path: "/admin/providers/:providerId", element: createElement(ProviderDetail) }),
        ),
      ),
    );
    const email = await screen.findByLabelText("Contact email");
    const phone = screen.getByLabelText("Contact phone");
    expect(email).toHaveAttribute("type", "email");
    expect(email).toHaveAttribute("autocomplete", "email");
    expect(email).toHaveValue("a@b.co");
    expect(phone).toHaveAttribute("type", "tel");
    expect(phone).toHaveAttribute("autocomplete", "tel");
    expect(phone).toHaveValue("555");
    expect(screen.getAllByText("Private — not shown to customers")).toHaveLength(2);
  });
});
