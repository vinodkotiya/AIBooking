import { useCallback, useEffect, useState } from "react";
import { cancelBooking, confirmBooking, listBookings, remindBooking } from "../../api/adminBookings";
import type { AdminBooking, BookingStatus } from "../../api/adminBookings";
import { listProviders } from "../../api/adminProviders";
import type { Provider } from "../../api/adminProviders";
import { ConflictError, RateLimitError } from "../../api/client";
import { statusBadgeClass, toBookingRow } from "../../lib/bookingRow";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { LoadingState } from "@/components/LoadingState";
import { ErrorAlert } from "@/components/ErrorAlert";

const SELECT_CLASS =
  "h-11 w-full rounded-md border border-input bg-transparent px-3 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 sm:w-auto";

function useIsDesktop(): boolean {
  const query = "(min-width: 768px)";
  const get = () => (typeof window.matchMedia === "function" ? window.matchMedia(query).matches : true);
  const [matches, setMatches] = useState(get);
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const mql = window.matchMedia(query);
    const onChange = () => setMatches(mql.matches);
    onChange();
    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, []);
  return matches;
}

const ACTION_BTN = "min-h-11 min-w-11 bg-transparent";
const DESTRUCTIVE = "border-destructive text-destructive hover:bg-destructive/10 hover:text-destructive";

export const ALREADY_CANCELLED_MESSAGE = "Booking is already cancelled";

type Filter = "all" | BookingStatus;
const FILTERS: Filter[] = ["all", "confirmed", "pending", "cancelled"];

export default function Bookings() {
  const [filter, setFilter] = useState<Filter>("all");
  const [bookings, setBookings] = useState<AdminBooking[]>([]);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [providerId, setProviderId] = useState("");
  const [timezone, setTimezone] = useState("UTC");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // `keepError` leaves an error set by a row action visible after the reload.
  const load = useCallback(async (f: Filter, pid: string, keepError = false) => {
    setLoading(true);
    try {
      const res = await listBookings(f === "all" ? undefined : f, undefined, pid || undefined);
      setBookings(res.bookings);
      setTimezone(res.timezone);
      if (!keepError) setError(null);
    } catch {
      setError("Could not load bookings.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(filter, providerId);
  }, [load, filter, providerId]);

  useEffect(() => {
    listProviders()
      .then(setProviders)
      .catch(() => setProviders([]));
  }, []);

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
    await load(filter, providerId, true);
  }

  async function onRemind(id: string) {
    setBusy(true);
    setError(null);
    let reload = false;
    try {
      await remindBooking(id);
      toast.success("Reminder sent");
    } catch (err) {
      if (err instanceof RateLimitError) {
        setError(err.detail || "A reminder was sent recently. Try again in a minute.");
      } else if (err instanceof ConflictError) {
        setError(err.detail || "Cancelled bookings cannot be reminded");
        reload = true;
      } else {
        setError("Could not send reminder.");
      }
    } finally {
      setBusy(false);
    }
    if (reload) await load(filter, providerId, true);
  }

  async function onConfirm(id: string) {
    if (!window.confirm("Mark this booking as paid and confirmed?")) return;
    setBusy(true);
    setError(null);
    try {
      await confirmBooking(id);
      toast.success("Booking confirmed");
    } catch (err) {
      setError(
        err instanceof ConflictError
          ? err.detail || "Booking cannot be confirmed."
          : "Could not confirm booking.",
      );
    } finally {
      setBusy(false);
    }
    await load(filter, providerId, true);
  }

  const rows = bookings.map((b) => toBookingRow(b, timezone));
  const isDesktop = useIsDesktop();

  const confirmButton = (r: (typeof rows)[number]) =>
    r.status === "pending" && (
      <Button
        type="button"
        variant="outline"
        disabled={busy}
        onClick={() => void onConfirm(r.id)}
        aria-label={`Confirm payment for ${r.customerName}`}
        className={ACTION_BTN}
      >
        Confirm payment
      </Button>
    );

  const remindButton = (r: (typeof rows)[number]) =>
    (r.status === "pending" || r.status === "confirmed") && (
      <Button
        type="button"
        variant="outline"
        disabled={busy}
        onClick={() => void onRemind(r.id)}
        aria-label={`Send reminder for ${r.customerName}`}
        className={ACTION_BTN}
      >
        Remind
      </Button>
    );

  const cancelButton = (r: (typeof rows)[number]) =>
    r.status !== "cancelled" && (
      <Button
        type="button"
        variant="outline"
        disabled={busy}
        onClick={() => void onCancel(r.id)}
        aria-label={`Cancel booking for ${r.customerName}`}
        className={`${ACTION_BTN} ${DESTRUCTIVE}`}
      >
        Cancel
      </Button>
    );

  return (
    <div className="mx-auto w-full max-w-screen-lg space-y-4 overflow-x-hidden p-4">
      <h1 className="text-xl font-semibold">Bookings</h1>

      <div className="flex flex-wrap gap-4">
        <div className="space-y-1">
          <Label htmlFor="status-filter">Status</Label>
          <select
            id="status-filter"
            value={filter}
            onChange={(e) => setFilter(e.target.value as Filter)}
            className={SELECT_CLASS}
          >
            {FILTERS.map((f) => (
              <option key={f} value={f}>
                {f === "all" ? "All" : f.charAt(0).toUpperCase() + f.slice(1)}
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="provider-filter">Provider</Label>
          <select
            id="provider-filter"
            value={providerId}
            onChange={(e) => setProviderId(e.target.value)}
            className={SELECT_CLASS}
          >
            <option value="">All providers</option>
            {providers.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </div>
      </div>

      {error && <ErrorAlert message={error} />}

      {loading ? (
        <LoadingState />
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">No bookings found.</p>
      ) : isDesktop ? (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Provider</TableHead>
              <TableHead>Service</TableHead>
              <TableHead>Duration</TableHead>
              <TableHead>Price</TableHead>
              <TableHead>Customer</TableHead>
              <TableHead>Email</TableHead>
              <TableHead>Phone</TableHead>
              <TableHead>Start ({timezone})</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>
                <span className="sr-only">Actions</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((r) => (
              <TableRow key={r.id} className="align-top">
                <TableCell>{r.providerName}</TableCell>
                <TableCell>
                  {r.serviceName}
                  {r.bookingType && <span className="block text-xs text-muted-foreground">{r.bookingType}</span>}
                </TableCell>
                <TableCell>{r.duration}</TableCell>
                <TableCell>{r.price}</TableCell>
                <TableCell>{r.customerName}</TableCell>
                <TableCell className="break-all">{r.email}</TableCell>
                <TableCell>{r.phone}</TableCell>
                <TableCell>{r.startTime}</TableCell>
                <TableCell>
                  <Badge variant="outline" className={statusBadgeClass(r.status)}>{r.status}</Badge>
                </TableCell>
                <TableCell>
                  <div className="flex flex-wrap gap-2">{confirmButton(r)}{remindButton(r)}{cancelButton(r)}</div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      ) : (
        <ul className="space-y-3">
          {rows.map((r) => (
            <li key={r.id}>
              <Card>
                <CardContent className="space-y-1 text-sm">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="font-medium">{r.serviceName}</p>
                      {r.bookingType && <p className="text-xs text-muted-foreground">{r.bookingType}</p>}
                    </div>
                    <Badge variant="outline" className={statusBadgeClass(r.status)}>{r.status}</Badge>
                  </div>
                  <p>{r.providerName}</p>
                  <p>
                    {r.duration} · {r.price}
                  </p>
                  <p>{r.customerName}</p>
                  <p className="break-all">{r.email}</p>
                  <p>{r.phone}</p>
                  <p className="text-muted-foreground">{r.startTime}</p>
                  <div className="flex flex-wrap gap-2 pt-2">{confirmButton(r)}{remindButton(r)}{cancelButton(r)}</div>
                </CardContent>
              </Card>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}