import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { listProviders } from "../../api/adminProviders";
import type { Provider } from "../../api/adminProviders";
import {
  DURATION_OPTIONS,
  createService,
  deactivateService,
  listServices,
  updateService,
} from "../../api/adminServices";
import type { DurationOption, Service, ServiceInput } from "../../api/adminServices";
import { ValidationError } from "../../api/client";

interface FormState {
  name: string;
  description: string;
  image_url: string;
  durations: DurationOption[];
  buffer_minutes: string;
  price: string;
  booking_type: "free" | "prepay";
  session_type: "in_person" | "online";
  meeting_link: string;
  location: string;
  payment_url: string;
  provider_id: string;
}

const EMPTY: FormState = {
  name: "",
  description: "",
  image_url: "",
  durations: [],
  buffer_minutes: "0",
  price: "0",
  booking_type: "free",
  session_type: "in_person",
  meeting_link: "",
  location: "",
  payment_url: "",
  provider_id: "",
};

function fromService(s: Service): FormState {
  return {
    name: s.name,
    description: s.description,
    image_url: s.image_url ?? "",
    durations: [...s.durations],
    buffer_minutes: String(s.buffer_minutes),
    price: String(s.price),
    booking_type: s.booking_type,
    session_type: s.session_type,
    meeting_link: s.meeting_link ?? "",
    location: s.location ?? "",
    payment_url: s.payment_url ?? "",
    provider_id: s.provider_id ?? "",
  };
}

function toInput(f: FormState): ServiceInput {
  const online = f.session_type === "online";
  const prepay = f.booking_type === "prepay";
  return {
    name: f.name.trim(),
    description: f.description.trim(),
    image_url: f.image_url.trim() || null,
    durations: [...f.durations].sort((a, b) => a - b),
    buffer_minutes: Number(f.buffer_minutes),
    price: Number(f.price),
    booking_type: f.booking_type,
    session_type: f.session_type,
    meeting_link: online ? f.meeting_link.trim() || null : null,
    location: online ? null : f.location.trim() || null,
    payment_url: prepay ? f.payment_url.trim() || null : null,
    provider_id: f.provider_id || null,
  };
}

const btn =
  "min-h-[44px] min-w-[44px] rounded-md px-4 py-2 text-sm font-medium disabled:opacity-50";
const input = "min-h-[44px] w-full rounded-md border px-3";

function FieldError({ message }: { message?: string }) {
  return message ? (
    <p role="alert" className="text-sm text-red-700">
      {message}
    </p>
  ) : null;
}

export default function Services() {
  const [services, setServices] = useState<Service[]>([]);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [s, p] = await Promise.all([listServices(), listProviders()]);
      setServices(s);
      setProviders(p);
      setError(null);
    } catch {
      setError("Could not load services.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  function set<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  function toggleDuration(d: DurationOption) {
    setForm((f) => ({
      ...f,
      durations: f.durations.includes(d) ? f.durations.filter((x) => x !== d) : [...f.durations, d],
    }));
  }

  function reset() {
    setEditingId(null);
    setForm(EMPTY);
    setFieldErrors({});
  }

  function startEdit(s: Service) {
    setEditingId(s.id);
    setForm(fromService(s));
    setFieldErrors({});
    setError(null);
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setFieldErrors({});
    setError(null);
    try {
      const body = toInput(form);
      if (editingId) await updateService(editingId, body);
      else await createService(body);
      reset();
      await load();
    } catch (err) {
      if (err instanceof ValidationError) {
        const fe = { ...err.fieldErrors };
        if (Object.keys(fe).length === 0) fe.form = "Invalid service details";
        setFieldErrors(fe);
      } else {
        setError("Could not save service.");
      }
    } finally {
      setBusy(false);
    }
  }

  async function onDeactivate(s: Service) {
    setBusy(true);
    setError(null);
    try {
      await deactivateService(s.id);
      if (editingId === s.id) reset();
      await load();
    } catch {
      setError("Could not deactivate service.");
    } finally {
      setBusy(false);
    }
  }

  const online = form.session_type === "online";
  const prepay = form.booking_type === "prepay";

  return (
    <div className="mx-auto w-full max-w-screen-sm space-y-4 overflow-x-hidden p-4">
      <h1 className="text-xl font-semibold">Services</h1>

      {error && (
        <p role="alert" className="rounded-md bg-red-50 p-3 text-sm text-red-700">
          {error}
        </p>
      )}

      <form onSubmit={onSubmit} className="space-y-3 rounded-md border p-3" noValidate>
        <h2 className="font-medium">{editingId ? "Edit service" : "Add service"}</h2>
        <FieldError message={fieldErrors.form} />

        <div>
          <label htmlFor="svc-name" className="block text-sm">Name</label>
          <input id="svc-name" className={input} value={form.name}
            onChange={(e) => set("name", e.target.value)} />
          <FieldError message={fieldErrors.name} />
        </div>

        <div>
          <label htmlFor="svc-desc" className="block text-sm">Description</label>
          <textarea id="svc-desc" className="min-h-[88px] w-full rounded-md border px-3 py-2"
            value={form.description} onChange={(e) => set("description", e.target.value)} />
          <FieldError message={fieldErrors.description} />
        </div>

        <div>
          <label htmlFor="svc-image" className="block text-sm">Image URL (optional)</label>
          <input id="svc-image" className={input} value={form.image_url}
            onChange={(e) => set("image_url", e.target.value)} />
          <FieldError message={fieldErrors.image_url} />
        </div>

        <fieldset>
          <legend className="text-sm">Duration options (minutes)</legend>
          <div className="flex flex-wrap gap-2">
            {DURATION_OPTIONS.map((d) => (
              <label key={d}
                className="flex min-h-[44px] min-w-[44px] items-center gap-2 rounded-md border px-3">
                <input type="checkbox" checked={form.durations.includes(d)}
                  onChange={() => toggleDuration(d)} />
                {d}
              </label>
            ))}
          </div>
          <FieldError message={fieldErrors.durations} />
        </fieldset>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="svc-price" className="block text-sm">Price</label>
            <input id="svc-price" type="number" min="0" step="0.01" inputMode="decimal"
              className={input} value={form.price} onChange={(e) => set("price", e.target.value)} />
            <FieldError message={fieldErrors.price} />
          </div>
          <div>
            <label htmlFor="svc-buffer" className="block text-sm">Buffer (minutes)</label>
            <input id="svc-buffer" type="number" min="0" step="1" inputMode="numeric"
              className={input} value={form.buffer_minutes}
              onChange={(e) => set("buffer_minutes", e.target.value)} />
            <FieldError message={fieldErrors.buffer_minutes} />
          </div>
        </div>

        <div>
          <label htmlFor="svc-booking-type" className="block text-sm">Booking type</label>
          <select id="svc-booking-type" className={input} value={form.booking_type}
            onChange={(e) => set("booking_type", e.target.value as FormState["booking_type"])}>
            <option value="free">Free</option>
            <option value="prepay">Prepay</option>
          </select>
          <FieldError message={fieldErrors.booking_type} />
        </div>

        {prepay && (
          <div>
            <label htmlFor="svc-payment" className="block text-sm">Payment URL (https)</label>
            <input id="svc-payment" type="url" className={input} value={form.payment_url}
              onChange={(e) => set("payment_url", e.target.value)} />
            <FieldError message={fieldErrors.payment_url} />
          </div>
        )}

        <div>
          <label htmlFor="svc-session-type" className="block text-sm">Session type</label>
          <select id="svc-session-type" className={input} value={form.session_type}
            onChange={(e) => set("session_type", e.target.value as FormState["session_type"])}>
            <option value="in_person">In person</option>
            <option value="online">Online</option>
          </select>
          <FieldError message={fieldErrors.session_type} />
        </div>

        {online ? (
          <div>
            <label htmlFor="svc-meeting" className="block text-sm">Meeting link</label>
            <input id="svc-meeting" type="url" className={input} value={form.meeting_link}
              onChange={(e) => set("meeting_link", e.target.value)} />
            <FieldError message={fieldErrors.meeting_link} />
          </div>
        ) : (
          <div>
            <label htmlFor="svc-location" className="block text-sm">Location</label>
            <input id="svc-location" className={input} value={form.location}
              onChange={(e) => set("location", e.target.value)} />
            <FieldError message={fieldErrors.location} />
          </div>
        )}

        <div>
          <label htmlFor="svc-provider" className="block text-sm">Provider (optional)</label>
          <select id="svc-provider" className={input} value={form.provider_id}
            onChange={(e) => set("provider_id", e.target.value)}>
            <option value="">None</option>
            {providers.map((p) => (
              <option key={p.id} value={p.id}>{p.name}</option>
            ))}
          </select>
          <FieldError message={fieldErrors.provider_id} />
        </div>

        <div className="flex gap-2">
          <button type="submit" disabled={busy} className={`${btn} bg-blue-600 text-white`}>
            {editingId ? "Save" : "Add"}
          </button>
          {editingId && (
            <button type="button" onClick={reset} className={`${btn} border`}>Cancel</button>
          )}
        </div>
      </form>

      {loading ? (
        <p role="status">Loading…</p>
      ) : services.length === 0 ? (
        <p className="text-sm text-gray-600">No services yet.</p>
      ) : (
        <ul className="space-y-2">
          {services.map((s) => (
            <li key={s.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-md border p-3">
              <span className="min-w-0 break-words">
                <span className="font-medium">{s.name}</span>
                <span className="block text-sm text-gray-600">
                  {s.durations.join(", ")} min{s.active ? "" : " · Inactive"}
                </span>
              </span>
              <span className="flex gap-2">
                <button type="button" onClick={() => startEdit(s)}
                  aria-label={`Edit ${s.name}`} className={`${btn} border`}>
                  Edit
                </button>
                {s.active && (
                  <button type="button" onClick={() => void onDeactivate(s)} disabled={busy}
                    aria-label={`Deactivate ${s.name}`}
                    className={`${btn} border border-red-600 text-red-700`}>
                    Deactivate
                  </button>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
