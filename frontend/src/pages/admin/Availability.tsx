import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  createAvailability,
  deleteAvailability,
  listAvailability,
  saveWeeklyHours,
} from "../../api/adminAvailability";
import type {
  AvailabilityEntry,
  EntryType,
  ResourceKind,
  WeeklyWindow,
} from "../../api/adminAvailability";
import { listProviders } from "../../api/adminProviders";
import { listServices } from "../../api/adminServices";
import { apiRequest, ValidationError } from "../../api/client";

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const btn = "min-h-[44px] min-w-[44px] rounded border px-3 text-sm";
const input = "min-h-[44px] rounded border px-2 text-sm";

interface Resource {
  key: string;
  kind: ResourceKind;
  id: string;
  name: string;
  weekly_hours: WeeklyWindow[];
}

const hhmm = (t: string) => (t ?? "").slice(0, 5);

export default function Availability() {
  const [resources, setResources] = useState<Resource[]>([]);
  const [entries, setEntries] = useState<AvailabilityEntry[]>([]);
  const [timezone, setTimezone] = useState("");
  const [selectedKey, setSelectedKey] = useState("");
  const [windows, setWindows] = useState<WeeklyWindow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [eDate, setEDate] = useState("");
  const [eStart, setEStart] = useState("");
  const [eEnd, setEEnd] = useState("");
  const [eType, setEType] = useState<EntryType>("blocked");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [services, providers, ents, tenant] = await Promise.all([
        listServices(),
        listProviders(),
        listAvailability(),
        apiRequest<{ timezone: string }>("/admin/tenant").catch(() => null),
      ]);
      const res: Resource[] = [
        ...services.map((s) => ({
          key: `service:${s.id}`,
          kind: "service" as const,
          id: s.id,
          name: `Service: ${s.name}`,
          weekly_hours: ((s as { weekly_hours?: WeeklyWindow[] }).weekly_hours ?? []).map(norm),
        })),
        ...providers.map((p) => ({
          key: `provider:${p.id}`,
          kind: "provider" as const,
          id: p.id,
          name: `Provider: ${p.name}`,
          weekly_hours: (p.weekly_hours ?? []).map(norm),
        })),
      ];
      setResources(res);
      setEntries(ents);
      setTimezone(tenant?.timezone ?? "");
      setError(null);
    } catch {
      setError("Could not load availability.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  function norm(w: WeeklyWindow): WeeklyWindow {
    return { weekday: w.weekday, start: hhmm(w.start), end: hhmm(w.end) };
  }

  function select(key: string) {
    setSelectedKey(key);
    setMessage(null);
    setWindows(resources.find((r) => r.key === key)?.weekly_hours ?? []);
  }

  function updateWindow(i: number, patch: Partial<WeeklyWindow>) {
    setWindows((ws) => ws.map((w, idx) => (idx === i ? { ...w, ...patch } : w)));
  }

  function errText(e: unknown, fallback: string) {
    if (e instanceof ValidationError) {
      const msgs = Object.values(e.fieldErrors);
      return msgs.length ? msgs.join("; ") : "Invalid input (end time must be after start time).";
    }
    return fallback;
  }

  async function onSaveHours() {
    const r = resources.find((x) => x.key === selectedKey);
    if (!r) return;
    if (windows.some((w) => !w.start || !w.end || w.end <= w.start)) {
      setError("End time must be later than start time.");
      return;
    }
    setBusy(true);
    try {
      await saveWeeklyHours(r.kind, r.id, windows);
      setResources((rs) => rs.map((x) => (x.key === r.key ? { ...x, weekly_hours: windows } : x)));
      setError(null);
      setMessage("Weekly hours saved.");
    } catch (e) {
      setError(errText(e, "Could not save weekly hours."));
    } finally {
      setBusy(false);
    }
  }

  async function onAddEntry(e: FormEvent) {
    e.preventDefault();
    const r = resources.find((x) => x.key === selectedKey);
    if (!r) {
      setError("Select a service or provider first.");
      return;
    }
    if (!eDate || !eStart || !eEnd || eEnd <= eStart) {
      setError("Enter a date and a start time earlier than the end time.");
      return;
    }
    setBusy(true);
    try {
      const created = await createAvailability({
        ...(r.kind === "service" ? { service_id: r.id } : { provider_id: r.id }),
        date: eDate,
        start_time: eStart,
        end_time: eEnd,
        type: eType,
      });
      setEntries((es) => [...es, created]);
      setError(null);
      setEDate("");
      setEStart("");
      setEEnd("");
    } catch (err) {
      setError(errText(err, "Could not add entry."));
    } finally {
      setBusy(false);
    }
  }

  async function onDelete(id: string) {
    setBusy(true);
    try {
      await deleteAvailability(id);
      setEntries((es) => es.filter((x) => x.id !== id));
      setError(null);
    } catch {
      setError("Could not delete entry.");
    } finally {
      setBusy(false);
    }
  }

  const nameOf = (en: AvailabilityEntry) =>
    resources.find((r) => r.id === (en.service_id ?? en.provider_id))?.name ?? "Unknown";
  const tzLabel = timezone ? `Times are in ${timezone}` : "Times are in the tenant timezone";

  if (loading) return <p role="status" className="p-4">Loading…</p>;

  return (
    <div className="mx-auto w-full max-w-screen-sm space-y-6 overflow-x-hidden p-4">
      <h1 className="text-xl font-semibold">Availability</h1>
      <p className="text-sm text-gray-600" data-testid="availability-timezone">
        {tzLabel}
      </p>
      {error && (
        <p role="alert" className="rounded-md bg-red-50 p-3 text-sm text-red-700">
          {error}
        </p>
      )}
      {message && (
        <p role="status" className="text-sm text-green-700">
          {message}
        </p>
      )}

      <label className="block text-sm">
        Service or provider
        <select
          className={`${input} mt-1 w-full`}
          value={selectedKey}
          onChange={(e) => select(e.target.value)}
        >
          <option value="">Select…</option>
          {resources.map((r) => (
            <option key={r.key} value={r.key}>
              {r.name}
            </option>
          ))}
        </select>
      </label>

      {selectedKey && (
        <section aria-labelledby="weekly-h" className="space-y-2">
          <h2 id="weekly-h" className="font-medium">
            Weekly hours
          </h2>
          {windows.length === 0 && <p className="text-sm text-gray-600">No weekly hours.</p>}
          <ul className="space-y-2">
            {windows.map((w, i) => (
              <li key={i} className="flex flex-wrap items-center gap-2">
                <select
                  aria-label="Weekday"
                  className={input}
                  value={w.weekday}
                  onChange={(e) => updateWindow(i, { weekday: Number(e.target.value) })}
                >
                  {WEEKDAYS.map((d, n) => (
                    <option key={d} value={n}>
                      {d}
                    </option>
                  ))}
                </select>
                <input
                  type="time"
                  aria-label="Start time"
                  className={input}
                  value={w.start}
                  onChange={(e) => updateWindow(i, { start: e.target.value })}
                />
                <input
                  type="time"
                  aria-label="End time"
                  className={input}
                  value={w.end}
                  onChange={(e) => updateWindow(i, { end: e.target.value })}
                />
                <button
                  type="button"
                  className={btn}
                  onClick={() => setWindows((ws) => ws.filter((_, idx) => idx !== i))}
                >
                  Remove
                </button>
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              className={btn}
              onClick={() =>
                setWindows((ws) => [...ws, { weekday: 0, start: "09:00", end: "17:00" }])
              }
            >
              Add window
            </button>
            <button
              type="button"
              className={`${btn} bg-blue-600 text-white`}
              disabled={busy}
              onClick={() => void onSaveHours()}
            >
              Save weekly hours
            </button>
          </div>
        </section>
      )}

      <section aria-labelledby="entries-h" className="space-y-2">
        <h2 id="entries-h" className="font-medium">
          Blocked and available periods
        </h2>
        <form onSubmit={(e) => void onAddEntry(e)} className="flex flex-wrap items-end gap-2">
          <label className="text-sm">
            Date
            <input
              type="date"
              className={`${input} block`}
              value={eDate}
              onChange={(e) => setEDate(e.target.value)}
            />
          </label>
          <label className="text-sm">
            Start
            <input
              type="time"
              className={`${input} block`}
              value={eStart}
              onChange={(e) => setEStart(e.target.value)}
            />
          </label>
          <label className="text-sm">
            End
            <input
              type="time"
              className={`${input} block`}
              value={eEnd}
              onChange={(e) => setEEnd(e.target.value)}
            />
          </label>
          <label className="text-sm">
            Type
            <select
              className={`${input} block`}
              value={eType}
              onChange={(e) => setEType(e.target.value as EntryType)}
            >
              <option value="blocked">Blocked</option>
              <option value="available">Available</option>
            </select>
          </label>
          <button type="submit" className={`${btn} bg-blue-600 text-white`} disabled={busy}>
            Add entry
          </button>
        </form>
        {entries.length === 0 && <p className="text-sm text-gray-600">No entries.</p>}
        <ul className="space-y-2">
          {entries.map((en) => (
            <li key={en.id} className="flex flex-wrap items-center justify-between gap-2 rounded border p-2">
              <span className="min-w-0 break-words text-sm">
                {nameOf(en)}: {en.type}, {en.date} {hhmm(en.start_time)}–{hhmm(en.end_time)}
              </span>
              <button
                type="button"
                className={btn}
                disabled={busy}
                onClick={() => void onDelete(en.id)}
              >
                Delete
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
