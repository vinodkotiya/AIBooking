import { afterEach, describe, expect, it, vi } from "vitest";
import { confirmBooking } from "./adminBookings";
import { ConflictError } from "./client";

afterEach(() => vi.unstubAllGlobals());

describe("confirmBooking", () => {
  it("POSTs to the confirm endpoint and returns the booking", async () => {
    const booking = { id: "b/1", status: "confirmed" };
    const f = vi.fn(async () => new Response(JSON.stringify(booking), { status: 200 }));
    vi.stubGlobal("fetch", f);
    const res = await confirmBooking("b/1");
    expect(res).toEqual(booking);
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toContain("/admin/bookings/b%2F1/confirm");
    expect(init.method).toBe("POST");
  });

  it("exposes the 409 detail message", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ detail: "Booking is cancelled" }), { status: 409 })),
    );
    const err = await confirmBooking("x").catch((e) => e);
    expect(err).toBeInstanceOf(ConflictError);
    expect((err as ConflictError).detail).toBe("Booking is cancelled");
  });
});
