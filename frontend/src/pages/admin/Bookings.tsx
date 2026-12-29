import { useCallback, useEffect, useState } from "react";
import { cancelBooking, listBookings } from "../../api/adminBookings";
import type { AdminBooking, BookingStatus } from "../../api/adminBookings";
import { ConflictError } from "../../api/client";
import { toBookingRow } from "../../lib/bookingRow";

export const ALREADY_CANCELLED_MESSAGE = "Booking is already cancelled";

type Filter = "all" | BookingStatus;
const FILTERS: Filter[] = ["all", "confirmed", "pending", "cancelled"];

export default function Bookings() {
  const [filter, setFilter] = useState<Filter>("all");
  const [bookings, setBookings] = useState<AdminBooking[]>([]);
  const [timezone, setTimezone] = useState("UTC");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (f: Filter) => {
    setLoading(true);
    try {
      const res = await listBookings(f === "all" ? undefined : f);
      setBookings(res.bookings);
      setTimezone(res.timezone);
      setError(null);
    } catch {
      setError("Could not load bookings.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(filter);
  }, [load, filter]);

  async function onCancel(id: string) {
    if (!window.confirm("Cancel this booking?")) return;
    setBusy(true);
    setError(null);
    try {
      await cancelBooking(id);
    } catch (err) {
      setError(err instanceof ConflictError ? ALREADY_CANCELLED_MESSAGE : "Could not cancel booking.");
    } finally {
      setBusy(false);
    }
    await load(filter);
  }

  const rows = bookings.map((b) => toBookingRow(b, timezone));

  return (
    <div className="mx-auto w-full max-w-screen-md space-y-4 overflow-x-hidden p-4">
      <h1 className="text-xl font-semibold">Bookings</h1>

      <div>
        <label htmlFor="status-filter" className="block text-sm">
          Status
        </label>
        <select
          id="status-filter"
          value={filter}
          onChange={(e) => setFilter(e.target.value as Filter)}
          className="min-h-[44px] w-full rounded-md border px-3 sm:w-auto"
        >
          {FILTERS.map((f) => (
            <option key={f} value={f}>
              {f === "all" ? "All" : f.charAt(0).toUpperCase() + f.slice(1)}
            </option>
          ))}
        </select>
      </div>

      {error && (
        <p role="alert" className="rounded-md bg-red-50 p-3 text-sm text-red-700">
          {error}
        </p>
      )}

      {loading ? (
        <p role="status">Loading…</p>
      ) : rows.length === 0 ? (
        <p className="text-sm text-gray-600">No bookings found.</p>
      ) : (
        <div className="w-full overflow-x-auto">
          <table className="block w-full text-left text-sm md:table">
            <thead className="hidden md:table-header-group">
              <tr className="border-b">
                <th className="p-2">Service</th>
                <th className="p-2">Customer</th>
                <th className="p-2">Email</th>
                <th className="p-2">Phone</th>
                <th className="p-2">Start ({timezone})</th>
                <th className="p-2">Status</th>
                <th className="p-2">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody className="block md:table-row-group">
              {rows.map((r) => (
                <tr key={r.id} className="mb-3 block rounded-md border p-2 align-top md:mb-0 md:table-row md:rounded-none md:border-0 md:border-b md:p-0">
                  <td data-label="Service" className="block p-1 before:mr-2 before:text-xs before:font-medium before:text-gray-500 before:content-[attr(data-label)] md:table-cell md:p-2 md:before:content-none">{r.serviceName}</td>
                  <td data-label="Customer" className="block p-1 before:mr-2 before:text-xs before:font-medium before:text-gray-500 before:content-[attr(data-label)] md:table-cell md:p-2 md:before:content-none">{r.customerName}</td>
                  <td data-label="Email" className="break-all block p-1 before:mr-2 before:text-xs before:font-medium before:text-gray-500 before:content-[attr(data-label)] md:table-cell md:p-2 md:before:content-none">{r.email}</td>
                  <td data-label="Phone" className="block p-1 before:mr-2 before:text-xs before:font-medium before:text-gray-500 before:content-[attr(data-label)] md:table-cell md:p-2 md:before:content-none">{r.phone}</td>
                  <td data-label="Start" className="block p-1 before:mr-2 before:text-xs before:font-medium before:text-gray-500 before:content-[attr(data-label)] md:table-cell md:p-2 md:before:content-none">{r.startTime}</td>
                  <td data-label="Status" className="block p-1 before:mr-2 before:text-xs before:font-medium before:text-gray-500 before:content-[attr(data-label)] md:table-cell md:p-2 md:before:content-none">{r.status}</td>
                  <td className="block p-1 md:table-cell md:p-2">
                    {r.status !== "cancelled" && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void onCancel(r.id)}
                        aria-label={`Cancel booking for ${r.customerName}`}
                        className="min-h-[44px] min-w-[44px] rounded-md border border-red-600 px-3 text-red-700 disabled:opacity-50"
                      >
                        Cancel
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
