import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { rangeDates, todayInZone, weekdaySummary } from "../lib/dates";
import { SlotPicker } from "./SlotPicker";

const today = todayInZone("UTC");
const [d0, d1, d2] = rangeDates(today, 3);
const later = rangeDates(today, 29)[28];

function json(status: number, body?: unknown): Response {
  return new Response(body === undefined ? "" : JSON.stringify(body), { status });
}

interface Opts {
  dates?: (from: string) => string[];
  datesStatus?: () => number;
}

function mockFetch(opts: Opts = {}) {
  const fn = vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(String(input), "http://localhost");
    if (url.pathname.endsWith("/available-dates")) {
      const status = opts.datesStatus?.() ?? 200;
      if (status !== 200) return json(status, { detail: "err" });
      const from = url.searchParams.get("from")!;
      return json(200, { timezone: "UTC", dates: opts.dates ? opts.dates(from) : [d1, d2] });
    }
    const date = url.searchParams.get("date")!;
    return json(200, {
      timezone: "UTC",
      date,
      duration: 30,
      slots: [`${date}T10:00:00+00:00`],
    });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

const calls = (fn: ReturnType<typeof mockFetch>, part: string) =>
  fn.mock.calls.map(([u]) => new URL(String(u), "http://localhost")).filter((u) => u.pathname.endsWith(part));

function renderPicker(onSelect = vi.fn()) {
  render(<SlotPicker timezone="UTC" slug="acme" serviceId="svc1" duration={30} onSelect={onSelect} />);
  return onSelect;
}

describe("SlotPicker", () => {
  beforeEach(() => vi.unstubAllGlobals());
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("auto-selects the earliest available date, loads its slots and shows the summary line", async () => {
    const fn = mockFetch();
    renderPicker();
    expect(await screen.findByText(/Times shown in UTC/)).toBeInTheDocument();
    expect(calls(fn, "/slots")[0].searchParams.get("date")).toBe(d1);
    const first = document.querySelector(`[data-date="${d1}"]`)!;
    expect(first.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByText(`Available on: ${weekdaySummary([d1, d2]).join(", ")}`)).toBeInTheDocument();
    expect(calls(fn, "/available-dates")[0].searchParams.get("days")).toBe("28");
  });

  it("does not load slots for a disabled date but loads them for an enabled one", async () => {
    const fn = mockFetch();
    renderPicker();
    await screen.findByText(/Times shown in UTC/);
    expect(calls(fn, "/slots")).toHaveLength(1);
    fireEvent.click(document.querySelector(`[data-date="${d0}"]`)!);
    expect(calls(fn, "/slots")).toHaveLength(1);
    fireEvent.click(document.querySelector(`[data-date="${d2}"]`)!);
    await waitFor(() => expect(calls(fn, "/slots")).toHaveLength(2));
    expect(calls(fn, "/slots")[1].searchParams.get("date")).toBe(d2);
  });

  it("calls onSelect with the slot start and timezone", async () => {
    mockFetch();
    const onSelect = renderPicker();
    fireEvent.click(await screen.findByRole("button", { name: /10:00/ }));
    expect(onSelect).toHaveBeenCalledWith(`${d1}T10:00:00+00:00`, "UTC");
  });

  it("shows the empty message when there are no available dates", async () => {
    const fn = mockFetch({ dates: () => [] });
    renderPicker();
    expect(await screen.findByText("No available dates in the next 4 weeks")).toBeInTheDocument();
    expect(screen.queryByText(/Available on:/)).toBeNull();
    expect(calls(fn, "/slots")).toHaveLength(0);
  });

  it("shows an error with a retry action that reloads the dates", async () => {
    let fail = true;
    const fn = mockFetch({ datesStatus: () => (fail ? 500 : 200) });
    renderPicker();
    expect(await screen.findByText("Could not load dates. Please try again.")).toBeInTheDocument();
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText(/Available on:/)).toBeInTheDocument();
    expect(calls(fn, "/available-dates")).toHaveLength(2);
  });

  it("Later dates fetches the next 28 days and Earlier dates returns", async () => {
    const fn = mockFetch({ dates: (from) => (from === today ? [d1] : [from]) });
    renderPicker();
    await screen.findByText(/Available on:/);
    expect(screen.queryByRole("button", { name: "Earlier dates" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Later dates" }));
    await waitFor(() => expect(calls(fn, "/available-dates")[1].searchParams.get("from")).toBe(later));
    expect(await screen.findByRole("button", { name: "Earlier dates" })).toBeInTheDocument();
    await waitFor(() =>
      expect(document.querySelector(`[data-date="${later}"]`)?.getAttribute("aria-pressed")).toBe("true"),
    );
    fireEvent.click(screen.getByRole("button", { name: "Earlier dates" }));
    await waitFor(() =>
      expect(document.querySelector(`[data-date="${d1}"]`)?.getAttribute("aria-pressed")).toBe("true"),
    );
    expect(screen.queryByRole("button", { name: "Earlier dates" })).toBeNull();
  });
});
