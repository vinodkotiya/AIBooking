import { useEffect, useState } from "react";
import { NotFoundError, RateLimitError } from "../../api/client";
import {
  getPublicService,
  getSlots,
  getTenant,
  type PublicService,
  type PublicTenant,
} from "../../api/publicApi";
import { ImageWithFallback } from "../../components/ImageWithFallback";
import { formatPrice, formatSlotTime } from "../../lib/format";

export interface SelectedSlot {
  service: PublicService;
  tenant: PublicTenant;
  duration: number;
  /** Slot start as returned by the API (ISO with offset). */
  startIso: string;
}

interface Props {
  slug: string;
  serviceId: string;
  onSelectSlot?: (selection: SelectedSlot) => void;
  onBack?: () => void;
  /** Optional message shown above the slot picker (e.g. after a 409). */
  notice?: string | null;
}

type Load =
  | { kind: "loading" }
  | { kind: "not-found" }
  | { kind: "error" }
  | { kind: "ready"; tenant: PublicTenant; service: PublicService };

type SlotState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "error" }
  | { kind: "rate-limited" }
  | { kind: "ready"; timezone: string; slots: string[] };

function todayIso(): string {
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

const SESSION_LABEL = { in_person: "In person", online: "Online" } as const;

export function ServiceDetail({ slug, serviceId, onSelectSlot, onBack, notice }: Props) {
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const [duration, setDuration] = useState<number | null>(null);
  const [date, setDate] = useState<string>(todayIso());
  const [slotState, setSlotState] = useState<SlotState>({ kind: "idle" });

  useEffect(() => {
    const ctrl = new AbortController();
    setLoad({ kind: "loading" });
    Promise.all([getTenant(slug, ctrl.signal), getPublicService(slug, serviceId, ctrl.signal)])
      .then(([tenant, service]) => {
        setLoad({ kind: "ready", tenant, service });
        setDuration(service.durations[0] ?? null);
      })
      .catch((e: unknown) => {
        if (ctrl.signal.aborted) return;
        setLoad({ kind: e instanceof NotFoundError ? "not-found" : "error" });
      });
    return () => ctrl.abort();
  }, [slug, serviceId]);

  useEffect(() => {
    if (load.kind !== "ready" || duration === null || !date) {
      setSlotState({ kind: "idle" });
      return;
    }
    const ctrl = new AbortController();
    setSlotState({ kind: "loading" });
    getSlots(slug, serviceId, date, duration, ctrl.signal)
      .then((r) => setSlotState({ kind: "ready", timezone: r.timezone, slots: r.slots }))
      .catch((e: unknown) => {
        if (!ctrl.signal.aborted)
          setSlotState({ kind: e instanceof RateLimitError ? "rate-limited" : "error" });
      });
    return () => ctrl.abort();
  }, [load.kind, slug, serviceId, date, duration]);

  if (load.kind === "loading") return <p role="status" className="mx-auto w-full max-w-screen-sm p-4">Loading…</p>;
  if (load.kind === "not-found") return <p role="alert" className="mx-auto w-full max-w-screen-sm p-4">Tenant not found</p>;
  if (load.kind === "error") return <p role="alert" className="mx-auto w-full max-w-screen-sm p-4">Something went wrong. Please try again.</p>;

  const { tenant, service } = load;
  return (
    <main className="mx-auto w-full max-w-screen-md overflow-x-hidden p-4">
      {onBack && (
        <button type="button" className="mb-3 min-h-[44px] min-w-[44px] px-2 text-blue-700" onClick={onBack}>
          ← Back
        </button>
      )}
      {notice && (
        <p role="alert" className="mb-3 rounded border border-amber-400 bg-amber-50 p-2 text-amber-900">
          {notice}
        </p>
      )}
      <ImageWithFallback src={service.image_url} alt={service.name} className="h-48 w-full rounded-lg object-cover" />
      <h1 className="mt-3 text-2xl font-bold">{service.name}</h1>
      <p className="mt-1 text-gray-700">{service.description}</p>
      <p className="mt-2 text-sm">{SESSION_LABEL[service.session_type]}</p>
      <p className="text-sm">{service.durations.map((d) => `${d} min`).join(", ")}</p>
      <p className="font-medium">{formatPrice(service.price)}</p>

      <fieldset className="mt-4">
        <legend className="mb-1 font-medium">Duration</legend>
        <div className="flex flex-wrap gap-2">
          {service.durations.map((d) => (
            <button
              key={d}
              type="button"
              aria-pressed={duration === d}
              className={`min-h-[44px] min-w-[44px] rounded border px-3 ${
                duration === d ? "border-blue-600 bg-blue-600 text-white" : "border-gray-300 bg-white"
              }`}
              onClick={() => setDuration(d)}
            >
              {d} min
            </button>
          ))}
        </div>
      </fieldset>

      <div className="mt-4">
        <label htmlFor="booking-date" className="mb-1 block font-medium">
          Date
        </label>
        <input
          id="booking-date"
          type="date"
          value={date}
          min={todayIso()}
          onChange={(e) => setDate(e.target.value)}
          className="min-h-[44px] w-full rounded border border-gray-300 px-3 sm:w-auto"
        />
      </div>

      <section className="mt-4" aria-live="polite">
        {slotState.kind === "loading" && <p role="status">Loading times…</p>}
        {slotState.kind === "error" && <p role="alert">Could not load times. Please try again.</p>}
        {slotState.kind === "rate-limited" && (
          <p role="alert">Too many requests. Please wait a moment and try again.</p>
        )}
        {slotState.kind === "ready" && slotState.slots.length === 0 && (
          <p>No times are available for this date.</p>
        )}
        {slotState.kind === "ready" && slotState.slots.length > 0 && duration !== null && (
          <>
            <p className="mb-2 text-sm text-gray-600">Times shown in {slotState.timezone}</p>
            <ul className="grid grid-cols-3 gap-2 sm:grid-cols-4">
              {slotState.slots.map((iso) => (
                <li key={iso}>
                  <button
                    type="button"
                    className="min-h-[44px] min-w-[44px] w-full rounded border border-blue-600 px-2 text-blue-700"
                    onClick={() => onSelectSlot?.({ service, tenant, duration, startIso: iso })}
                  >
                    {formatSlotTime(iso, slotState.timezone)}
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
    </main>
  );
}
