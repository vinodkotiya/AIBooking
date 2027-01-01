import { useEffect, useState } from "react";
import { RateLimitError } from "../../../api/client";
import { getAvailableDates, getSlots } from "../../../api/publicApi";
import type { AvailableDatesResponse, SlotsResponse } from "../../../api/publicApi";
import { Button } from "@/components/ui/button";
import { ErrorAlert } from "@/components/ErrorAlert";
import { LoadingState } from "@/components/LoadingState";
import { formatSlotTime } from "../../../lib/format";
import { rangeDates, todayInZone, weekdaySummary } from "../lib/dates";
import DateStrip from "./DateStrip";

/** Data sources for the picker; defaults to the public booking API. */
export interface SlotFetchers {
  dates: (from: string, days: number, signal?: AbortSignal) => Promise<AvailableDatesResponse>;
  slots: (date: string, signal?: AbortSignal) => Promise<SlotsResponse>;
}

interface Props {
  fetchers?: SlotFetchers;
  timezone?: string;
  slug: string;
  serviceId: string;
  duration: number;
  onSelect: (startIso: string, timezone: string) => void;
}

const WINDOW_DAYS = 28;

type DatesState =
  | { kind: "loading" }
  | { kind: "error" }
  | { kind: "rate-limited" }
  | { kind: "ready"; dates: string[] };

type SlotState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "error" }
  | { kind: "rate-limited" }
  | { kind: "ready"; timezone: string; slots: string[] };

/** Date strip of available dates plus the slot list for the selected date. */
export function SlotPicker({ timezone, slug, serviceId, duration, onSelect, fetchers }: Props) {
  const zone = timezone || Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  const today = todayInZone(zone);
  const [offset, setOffset] = useState(0);
  const [reload, setReload] = useState(0);
  const [datesState, setDatesState] = useState<DatesState>({ kind: "loading" });
  const [date, setDate] = useState<string | null>(null);
  const [slotReload, setSlotReload] = useState(0);
  const [state, setState] = useState<SlotState>({ kind: "idle" });

  const from = rangeDates(today, offset + 1)[offset];

  useEffect(() => {
    const ctrl = new AbortController();
    setDatesState({ kind: "loading" });
    setDate(null);
    (fetchers
      ? fetchers.dates(from, WINDOW_DAYS, ctrl.signal)
      : getAvailableDates(slug, serviceId, duration, from, WINDOW_DAYS, ctrl.signal)
    )
      .then((r) => {
        setDatesState({ kind: "ready", dates: r.dates });
        setDate(r.dates.length > 0 ? r.dates[0] : null);
      })
      .catch((e: unknown) => {
        if (!ctrl.signal.aborted)
          setDatesState({ kind: e instanceof RateLimitError ? "rate-limited" : "error" });
      });
    return () => ctrl.abort();
  }, [slug, serviceId, duration, from, reload, fetchers]);

  useEffect(() => {
    if (!date) {
      setState({ kind: "idle" });
      return;
    }
    const ctrl = new AbortController();
    setState({ kind: "loading" });
    (fetchers ? fetchers.slots(date, ctrl.signal) : getSlots(slug, serviceId, date, duration, ctrl.signal))
      .then((r) => setState({ kind: "ready", timezone: r.timezone, slots: r.slots }))
      .catch((e: unknown) => {
        if (!ctrl.signal.aborted)
          setState({ kind: e instanceof RateLimitError ? "rate-limited" : "error" });
      });
    return () => ctrl.abort();
  }, [slug, serviceId, date, duration, slotReload, fetchers]);

  const btn = "min-h-[44px] min-w-[44px]";

  return (
    <div>
      <div className="mt-4">
        {datesState.kind === "loading" && <LoadingState label="Loading dates…" />}
        {datesState.kind === "error" && (
          <ErrorAlert
            message="Could not load dates. Please try again."
            retryLabel="Retry"
            onRetry={() => setReload((n) => n + 1)}
          />
        )}
        {datesState.kind === "rate-limited" && (
          <ErrorAlert
            message="Too many requests. Please wait a moment and try again."
            retryLabel="Retry"
            onRetry={() => setReload((n) => n + 1)}
          />
        )}
        {datesState.kind === "ready" && (
          <>
            {datesState.dates.length === 0 ? (
              <p className="text-muted-foreground">No available dates in the next 4 weeks</p>
            ) : (
              <>
                <p className="mb-2 text-sm text-muted-foreground">
                  Available on: {weekdaySummary(datesState.dates).join(", ")}
                </p>
                <DateStrip
                  from={from}
                  count={WINDOW_DAYS}
                  available={datesState.dates}
                  selected={date}
                  onSelect={setDate}
                />
              </>
            )}
          </>
        )}
        {(datesState.kind === "ready" || offset > 0) && datesState.kind !== "loading" && (
          <div className="mt-3 flex gap-2">
            {offset > 0 && (
              <Button
                type="button"
                variant="outline"
                className={btn}
                onClick={() => setOffset((o) => Math.max(0, o - WINDOW_DAYS))}
              >
                Earlier dates
              </Button>
            )}
            {datesState.kind === "ready" && (
              <Button
                type="button"
                variant="outline"
                className={btn}
                onClick={() => setOffset((o) => o + WINDOW_DAYS)}
              >
                Later dates
              </Button>
            )}
          </div>
        )}
      </div>

      <section className="mt-4" aria-live="polite">
        {state.kind === "loading" && <LoadingState label="Loading times…" />}
        {state.kind === "error" && (
          <ErrorAlert
            message="Could not load times. Please try again."
            retryLabel="Retry"
            onRetry={() => setSlotReload((n) => n + 1)}
          />
        )}
        {state.kind === "rate-limited" && (
          <ErrorAlert message="Too many requests. Please wait a moment and try again." />
        )}
        {state.kind === "ready" && state.slots.length === 0 && (
          <p className="text-muted-foreground">No times are available for this date.</p>
        )}
        {state.kind === "ready" && state.slots.length > 0 && (
          <>
            <p className="mb-2 text-sm text-muted-foreground">Times shown in {state.timezone}</p>
            <ul className="grid grid-cols-3 gap-2 sm:grid-cols-4">
              {state.slots.map((iso) => (
                <li key={iso}>
                  <Button
                    type="button"
                    variant="outline"
                    className="min-h-[44px] min-w-[44px] w-full px-2"
                    onClick={() => onSelect(iso, state.timezone)}
                  >
                    {formatSlotTime(iso, state.timezone)}
                  </Button>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
    </div>
  );
}
