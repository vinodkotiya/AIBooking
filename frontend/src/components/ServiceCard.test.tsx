import { cleanup, render } from "@testing-library/react";
import fc from "fast-check";
import { afterEach, describe, expect, it } from "vitest";
import type { DurationOption, PublicService } from "../api/publicApi";
import { ServiceCard } from "./ServiceCard";

afterEach(cleanup);

const durationsArb = fc.uniqueArray(fc.constantFrom<DurationOption>(15, 30, 45, 60), {
  minLength: 1,
  maxLength: 4,
});

const textArb = fc.stringMatching(/^[A-Za-z0-9]+( [A-Za-z0-9]+)*$/);

const priceArb = fc.oneof(
  fc.constant(0),
  fc.integer({ min: 1, max: 1_000_000 }).map((c) => c / 100),
);

const serviceArb: fc.Arbitrary<PublicService> = fc.record({
  id: fc.uuid(),
  name: textArb,
  description: textArb,
  image_url: fc.constant(null),
  durations: durationsArb,
  price: priceArb,
  session_type: fc.constantFrom("in_person" as const, "online" as const),
});

describe("ServiceCard", () => {
  // Feature: multi-tenant-booking-mvp, Property 3: Service card rendering
  // **Validates: Requirements 2.2, 2.3**
  it("Property 3: renders name, description, durations and price; 'Free' iff price is 0", () => {
    fc.assert(
      fc.property(serviceArb, (service) => {
        const { container, unmount } = render(<ServiceCard service={service} />);
        try {
          const text = container.textContent ?? "";
          expect(container.querySelector("h2")?.textContent).toBe(service.name);
          expect(text).toContain(service.description);
          for (const d of service.durations) expect(text).toContain(`${d} min`);

          const priceText = container.querySelector("p.font-medium")?.textContent ?? "";
          if (service.price === 0) {
            expect(priceText).toBe("Free");
          } else {
            expect(priceText).not.toBe("Free");
            expect(priceText).toBe(Number(service.price).toFixed(2));
          }
        } finally {
          unmount();
          cleanup();
        }
      }),
      { numRuns: 100 },
    );
  });

  it("shows Free for a zero price example", () => {
    const { container } = render(
      <ServiceCard
        service={{
          id: "1",
          name: "Massage",
          description: "Relaxing",
          durations: [30, 60],
          price: 0,
          session_type: "online",
        }}
      />,
    );
    expect(container.textContent).toContain("Free");
    expect(container.textContent).toContain("30 min, 60 min");
  });
});
