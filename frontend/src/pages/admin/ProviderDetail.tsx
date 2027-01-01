import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import {
  createAvailability,
  deleteAvailability,
  listAvailability,
} from "../../api/adminAvailability";
import type { AvailabilityEntry, EntryType } from "../../api/adminAvailability";
import {
  activateProvider,
  deactivateProvider,
  getProvider,
  updateProvider,
} from "../../api/adminProviders";
import type { Provider, ProviderInput, WeeklyWindow } from "../../api/adminProviders";
import {
  DURATION_OPTIONS,
  activateService,
  createService,
  deactivateService,
  listServices,
  updateService,
} from "../../api/adminServices";
import type {
  BookingType,
  DurationOption,
  Service,
  ServiceInput,
} from "../../api/adminServices";
import { ValidationError } from "../../api/client";
import { getTenant } from "../../api/adminTenant";
import { DEFAULT_CURRENCY, bookingTypeLabel, formatPrice } from "../../lib/format";
import { ErrorAlert } from "@/components/ErrorAlert";
import { LoadingState } from "@/components/LoadingState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const btn = "min-h-[44px] min-w-[44px]";
const input = "min-h-[44px]";
const selectCls =
  "min-h-[44px] w-full rounded-md border border-input bg-transparent px-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 dark:bg-input/30 dark:[&>option]:bg-background";
const tabContent = "data-[state=inactive]:hidden";
const hhmm = (t: string) => (t ?? "").slice(0, 5);

export interface PriceRow {
  duration_minutes: DurationOption;
  price: string;
  hide_price: boolean;
}

export interface ServiceFormState {
  name: string;
  description: string;
  image_url: string;
  session_type: "in_person" | "online";
  meeting_link: string;
  location: string;
  booking_type: BookingType;
  payment_url: string;
  rows: PriceRow[];
}

export const EMPTY_SERVICE_FORM: ServiceFormState = {
  name: "",
  description: "",
  image_url: "",
  session_type: "in_person",
  meeting_link: "",
  location: "",
  booking_type: "free",
  payment_url: "",
  rows: [{ duration_minutes: 30, price: "0", hide_price: false }],
};

/** Next unused duration option, or null when all six are in use. */
export function nextDuration(rows: PriceRow[]): DurationOption | null {
  return DURATION_OPTIONS.find((d) => !rows.some((r) => r.duration_minutes === d)) ?? null;
}

/** Full PUT body for a provider, preserving contact fields unless overridden. */
export function providerUpdateBody(
  provider: Provider,
  overrides: Partial<ProviderInput> = {},
): ProviderInput {
  return {
    name: provider.name,
    image_url: provider.image_url ?? null,
    description: provider.description ?? "",
    buffer_minutes: provider.buffer_minutes ?? 0,
    weekly_hours: provider.weekly_hours ?? [],
    contact_email: provider.contact_email ?? null,
    contact_phone: provider.contact_phone ?? null,
    ...overrides,
  };
}

function errText(e: unknown, fallback: string): string {
  if (e instanceof ValidationError) {
    const msgs = Object.values(e.fieldErrors);
    return msgs.length ? msgs.join("; ") : "Invalid input.";
  }
  return fallback;
}

function toServiceInput(providerId: string, f: ServiceFormState): ServiceInput {
  const online = f.session_type === "online";
  return {
    provider_id: providerId,
    name: f.name.trim(),
    description: f.description.trim(),
    image_url: f.image_url.trim() || null,
    session_type: f.session_type,
    meeting_link: online ? f.meeting_link.trim() || null : null,
    location: online ? null : f.location.trim() || null,
    booking_type: f.booking_type,
    payment_url: f.payment_url.trim() || null,
    duration_prices: [...f.rows]
      .sort((a, b) => a.duration_minutes - b.duration_minutes)
      .map((r) => ({
        duration_minutes: r.duration_minutes,
        price: r.price.trim(),
        hide_price: r.hide_price,
      })),
  };
}

function fromService(s: Service): ServiceFormState {
  return {
    name: s.name,
    description: s.description ?? "",
    image_url: s.image_url ?? "",
    session_type: s.session_type,
    meeting_link: s.meeting_link ?? "",
    location: s.location ?? "",
    booking_type: s.booking_type,
    payment_url: s.payment_url ?? "",
    rows: s.duration_prices.map((d) => ({
      duration_minutes: d.duration_minutes,
      price: String(d.price),
      hide_price: d.hide_price ?? false,
    })),
  };
}

function ErrorBanner({ message }: { message: string | null }) {
  return message ? <ErrorAlert message={message} /> : null;
}

export default function ProviderDetail() {
  const { providerId = "" } = useParams<{ providerId: string }>();
  const [provider, setProvider] = useState<Provider | null>(null);
  const [services, setServices] = useState<Service[]>([]);
  const [entries, setEntries] = useState<AvailabilityEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [currency, setCurrency] = useState(DEFAULT_CURRENCY);

  // details
  const [name, setName] = useState("");
  const [imageUrl, setImageUrl] = useState("");
  const [description, setDescription] = useState("");
  const [buffer, setBuffer] = useState("0");
  const [contactEmail, setContactEmail] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [displayOrder, setDisplayOrder] = useState("0");
  const [bookingCount, setBookingCount] = useState("0");
  const [loadedOrder, setLoadedOrder] = useState("0");
  const [loadedCount, setLoadedCount] = useState("0");
  const [detailsError, setDetailsError] = useState<string | null>(null);
  const [detailsMsg, setDetailsMsg] = useState<string | null>(null);

  // weekly hours
  const [windows, setWindows] = useState<WeeklyWindow[]>([]);
  const [hoursError, setHoursError] = useState<string | null>(null);
  const [hoursMsg, setHoursMsg] = useState<string | null>(null);

  // blocked periods
  const [eDate, setEDate] = useState("");
  const [eStart, setEStart] = useState("");
  const [eEnd, setEEnd] = useState("");
  const [eType, setEType] = useState<EntryType>("blocked");
  const [entryError, setEntryError] = useState<string | null>(null);

  // services
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setForm] = useState<ServiceFormState>(EMPTY_SERVICE_FORM);
  const [svcError, setSvcError] = useState<string | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);

  const applyProvider = useCallback((p: Provider) => {
    setProvider(p);
    setName(p.name);
    setImageUrl(p.image_url ?? "");
    setDescription(p.description ?? "");
    setBuffer(String(p.buffer_minutes ?? 0));
    setContactEmail(p.contact_email ?? "");
    setContactPhone(p.contact_phone ?? "");
    const o = String(p.display_order ?? 0);
    const n = String(p.booking_count ?? 0);
    setDisplayOrder(o);
    setLoadedOrder(o);
    setBookingCount(n);
    setLoadedCount(n);
    setWindows((p.weekly_hours ?? []).map((w) => ({ ...w, start: hhmm(w.start), end: hhmm(w.end) })));
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [p, s, a, t] = await Promise.all([
        getProvider(providerId),
        listServices(providerId),
        listAvailability(providerId),
        getTenant().catch(() => null),
      ]);
      setCurrency(t?.currency ?? DEFAULT_CURRENCY);
      applyProvider(p);
      setServices(s);
      setEntries(a);
      setLoadError(null);
    } catch {
      setLoadError("Could not load provider.");
    } finally {
      setLoading(false);
    }
  }, [providerId, applyProvider]);

  useEffect(() => {
    void load();
  }, [load]);

  async function reloadServices() {
    setServices(await listServices(providerId));
  }

  // ---- details ----
  async function onSaveDetails(e: FormEvent) {
    e.preventDefault();
    if (!provider) return;
    const overrides: Partial<ProviderInput> = {};
    const orderTxt = displayOrder.trim();
    const countTxt = bookingCount.trim();
    if (orderTxt !== loadedOrder) {
      const v = Number(orderTxt);
      if (orderTxt === "" || !Number.isInteger(v) || v < 0 || v > 9999) {
        setDetailsError("Display order must be a whole number from 0 to 9999.");
        return;
      }
      overrides.display_order = v;
    }
    if (countTxt !== loadedCount) {
      const v = Number(countTxt);
      if (countTxt === "" || !Number.isInteger(v) || v < 0) {
        setDetailsError("Booking count must be a whole number, 0 or more.");
        return;
      }
      overrides.booking_count = v;
    }
    setBusy(true);
    setDetailsMsg(null);
    try {
      const saved = await updateProvider(
        provider.id,
        providerUpdateBody(provider, {
          name: name.trim(),
          image_url: imageUrl.trim() || null,
          description: description.trim(),
          buffer_minutes: Number(buffer),
          contact_email: contactEmail.trim() || null,
          contact_phone: contactPhone.trim() || null,
          ...overrides,
        }),
      );
      setProvider((p) => (p ? { ...p, ...saved } : saved));
      const o = String(saved.display_order ?? overrides.display_order ?? orderTxt);
      const n = String(saved.booking_count ?? overrides.booking_count ?? countTxt);
      setDisplayOrder(o);
      setLoadedOrder(o);
      setBookingCount(n);
      setLoadedCount(n);
      setDetailsError(null);
      setDetailsMsg("Details saved.");
    } catch (err) {
      setDetailsError(errText(err, "Could not save details."));
    } finally {
      setBusy(false);
    }
  }

  async function onToggleProvider() {
    if (!provider) return;
    setBusy(true);
    try {
      const saved = provider.active
        ? await deactivateProvider(provider.id)
        : await activateProvider(provider.id);
      setProvider((p) => (p ? { ...p, ...saved, active: !p.active } : saved));
      setStatusError(null);
    } catch {
      setStatusError(`Could not ${provider.active ? "deactivate" : "activate"} provider.`);
    } finally {
      setBusy(false);
    }
  }

  // ---- weekly hours ----
  function updateWindow(i: number, patch: Partial<WeeklyWindow>) {
    setWindows((ws) => ws.map((w, idx) => (idx === i ? { ...w, ...patch } : w)));
  }

  async function onSaveHours() {
    if (!provider) return;
    if (windows.some((w) => !w.start || !w.end || w.end <= w.start)) {
      setHoursError("End time must be later than start time.");
      return;
    }
    setBusy(true);
    setHoursMsg(null);
    try {
      const saved = await updateProvider(
        provider.id,
        providerUpdateBody(provider, { weekly_hours: windows }),
      );
      setProvider((p) => (p ? { ...p, ...saved, weekly_hours: windows } : saved));
      setHoursError(null);
      setHoursMsg("Weekly hours saved.");
    } catch (err) {
      setHoursError(errText(err, "Could not save weekly hours."));
    } finally {
      setBusy(false);
    }
  }

  // ---- blocked periods ----
  async function onAddEntry(e: FormEvent) {
    e.preventDefault();
    if (!eDate || !eStart || !eEnd || eEnd <= eStart) {
      setEntryError("Enter a date and a start time earlier than the end time.");
      return;
    }
    setBusy(true);
    try {
      const created = await createAvailability({
        provider_id: providerId,
        date: eDate,
        start_time: eStart,
        end_time: eEnd,
        type: eType,
      });
      setEntries((es) => [...es, created]);
      setEntryError(null);
      setEDate("");
      setEStart("");
      setEEnd("");
    } catch (err) {
      setEntryError(errText(err, "Could not add entry."));
    } finally {
      setBusy(false);
    }
  }

  async function onDeleteEntry(id: string) {
    setBusy(true);
    try {
      await deleteAvailability(id);
      setEntries((es) => es.filter((x) => x.id !== id));
      setEntryError(null);
    } catch {
      setEntryError("Could not delete entry.");
    } finally {
      setBusy(false);
    }
  }

  // ---- services ----
  function setF<K extends keyof ServiceFormState>(key: K, value: ServiceFormState[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  function updateRow(i: number, patch: Partial<PriceRow>) {
    setForm((f) => ({
      ...f,
      rows: f.rows.map((r, idx) => (idx === i ? { ...r, ...patch } : r)),
    }));
  }

  function addRow() {
    const d = nextDuration(form.rows);
    if (d === null) return;
    setForm((f) => ({ ...f, rows: [...f.rows, { duration_minutes: d, price: "0", hide_price: false }] }));
  }

  function removeRow(i: number) {
    setForm((f) => ({ ...f, rows: f.rows.filter((_, idx) => idx !== i) }));
  }

  function resetForm() {
    setEditingId(null);
    setForm(EMPTY_SERVICE_FORM);
    setSvcError(null);
  }

  async function onSubmitService(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setSvcError(null);
    try {
      const body = toServiceInput(providerId, form);
      if (editingId) await updateService(editingId, body);
      else await createService(body);
      resetForm();
      await reloadServices();
    } catch (err) {
      // keep the form input as entered
      setSvcError(errText(err, "Could not save service."));
    } finally {
      setBusy(false);
    }
  }

  async function onToggleService(s: Service) {
    setBusy(true);
    try {
      if (s.active) await deactivateService(s.id);
      else await activateService(s.id);
      setListError(null);
      await reloadServices();
    } catch {
      setListError(`Could not ${s.active ? "deactivate" : "activate"} service.`);
    } finally {
      setBusy(false);
    }
  }


  if (loading) return <LoadingState className="p-4" />;
  if (loadError || !provider) {
    return (
      <div className="space-y-3 p-4">
        <ErrorBanner message={loadError ?? "Provider not found."} />
        <Link
          to="/admin/providers"
          className="inline-flex min-h-[44px] items-center text-sm text-primary underline underline-offset-4"
        >
          Back to providers
        </Link>
      </div>
    );
  }

  const online = form.session_type === "online";

  return (
    <div className="mx-auto w-full space-y-4 overflow-x-hidden p-4">
      <Link
        to="/admin/providers"
        className="inline-flex min-h-[44px] items-center text-sm text-primary underline underline-offset-4"
      >
        ← Providers
      </Link>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="min-w-0 break-words text-xl font-semibold">
          {provider.name}
          {provider.active ? "" : " (Inactive)"}
        </h1>
        <Button
          type="button"
          variant="outline"
          className={btn}
          disabled={busy}
          onClick={() => void onToggleProvider()}
        >
          {provider.active ? "Deactivate provider" : "Activate provider"}
        </Button>
      </div>
      <ErrorBanner message={statusError} />

      <Tabs defaultValue="details" className="gap-4">
        <TabsList className="h-auto w-full flex-wrap justify-start">
          <TabsTrigger value="details" className="min-h-[44px]">Details</TabsTrigger>
          <TabsTrigger value="hours" className="min-h-[44px]">Weekly hours</TabsTrigger>
          <TabsTrigger value="blocked" className="min-h-[44px]">Blocked periods</TabsTrigger>
          <TabsTrigger value="services" className="min-h-[44px]">Services</TabsTrigger>
        </TabsList>

        {/* Details and buffer */}
        <TabsContent value="details" forceMount className={tabContent}>
          <Card>
            <CardContent>
              <form onSubmit={(e) => void onSaveDetails(e)} className="space-y-3" noValidate>
                <h2 className="font-medium">Details</h2>
                <ErrorBanner message={detailsError} />
                <div className="space-y-1.5">
                  <Label htmlFor="pd-name">Name</Label>
                  <Input id="pd-name" className={input} value={name} onChange={(e) => setName(e.target.value)} />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="pd-image">Image URL (optional)</Label>
                  <Input id="pd-image" className={input} value={imageUrl} onChange={(e) => setImageUrl(e.target.value)} />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="pd-desc">Description</Label>
                  <Textarea
                    id="pd-desc"
                    className="min-h-[88px]"
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="pd-buffer">Buffer (minutes)</Label>
                  <Input
                    id="pd-buffer"
                    type="number"
                    min="0"
                    step="1"
                    inputMode="numeric"
                    className={input}
                    value={buffer}
                    onChange={(e) => setBuffer(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="pd-email">Contact email</Label>
                  <Input
                    id="pd-email"
                    type="email"
                    autoComplete="email"
                    className={input}
                    value={contactEmail}
                    onChange={(e) => setContactEmail(e.target.value)}
                  />
                  <p className="text-xs text-muted-foreground">Private — not shown to customers</p>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="pd-phone">Contact phone</Label>
                  <Input
                    id="pd-phone"
                    type="tel"
                    autoComplete="tel"
                    className={input}
                    value={contactPhone}
                    onChange={(e) => setContactPhone(e.target.value)}
                  />
                  <p className="text-xs text-muted-foreground">Private — not shown to customers</p>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="pd-order">Display order</Label>
                  <Input
                    id="pd-order"
                    type="number"
                    min="0"
                    max="9999"
                    step="1"
                    inputMode="numeric"
                    className={`${input} min-h-11`}
                    value={displayOrder}
                    onChange={(e) => setDisplayOrder(e.target.value)}
                  />
                  <p className="text-xs text-muted-foreground">Lower numbers appear first on the booking page</p>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="pd-count">Booking count</Label>
                  <Input
                    id="pd-count"
                    type="number"
                    min="0"
                    step="1"
                    inputMode="numeric"
                    className={`${input} min-h-11`}
                    value={bookingCount}
                    onChange={(e) => setBookingCount(e.target.value)}
                  />
                  <p className="text-xs text-muted-foreground">Shown on the booking page to show popularity.</p>
                </div>
                <div className="flex items-center gap-3">
                  <Button type="submit" className={btn} disabled={busy}>Save details</Button>
                  {detailsMsg && <span role="status" className="text-sm text-green-700 dark:text-green-400">{detailsMsg}</span>}
                </div>
              </form>
            </CardContent>
          </Card>
        </TabsContent>

        {/* Weekly hours */}
        <TabsContent value="hours" forceMount className={tabContent}>
          <Card>
            <CardContent>
              <section aria-labelledby="pd-hours" className="space-y-3">
                <h2 id="pd-hours" className="font-medium">Weekly hours</h2>
                <ErrorBanner message={hoursError} />
                {windows.length === 0 && <p className="text-sm text-muted-foreground">No weekly hours.</p>}
                <ul className="space-y-2">
                  {windows.map((w, i) => (
                    <li key={i} className="flex flex-wrap items-center gap-2">
                      <select
                        aria-label="Weekday"
                        className={`${selectCls} w-auto`}
                        value={w.weekday}
                        onChange={(e) => updateWindow(i, { weekday: Number(e.target.value) })}
                      >
                        {WEEKDAYS.map((d, n) => (
                          <option key={d} value={n}>{d}</option>
                        ))}
                      </select>
                      <Input
                        type="time"
                        aria-label="Start time"
                        className={`${input} w-auto`}
                        value={w.start}
                        onChange={(e) => updateWindow(i, { start: e.target.value })}
                      />
                      <Input
                        type="time"
                        aria-label="End time"
                        className={`${input} w-auto`}
                        value={w.end}
                        onChange={(e) => updateWindow(i, { end: e.target.value })}
                      />
                      <Button
                        type="button"
                        variant="outline"
                        className={btn}
                        onClick={() => setWindows((ws) => ws.filter((_, idx) => idx !== i))}
                      >
                        Remove window
                      </Button>
                    </li>
                  ))}
                </ul>
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    className={btn}
                    onClick={() => setWindows((ws) => [...ws, { weekday: 0, start: "09:00", end: "17:00" }])}
                  >
                    Add window
                  </Button>
                  <Button type="button" className={btn} disabled={busy} onClick={() => void onSaveHours()}>
                    Save weekly hours
                  </Button>
                  {hoursMsg && <span role="status" className="text-sm text-green-700 dark:text-green-400">{hoursMsg}</span>}
                </div>
              </section>
            </CardContent>
          </Card>
        </TabsContent>

        {/* Blocked periods */}
        <TabsContent value="blocked" forceMount className={tabContent}>
          <Card>
            <CardContent>
              <section aria-labelledby="pd-blocked" className="space-y-3">
                <h2 id="pd-blocked" className="font-medium">Blocked periods</h2>
                <ErrorBanner message={entryError} />
                <form onSubmit={(e) => void onAddEntry(e)} className="flex flex-wrap items-end gap-2">
                  <div className="space-y-1.5">
                    <Label htmlFor="pd-e-date">Date</Label>
                    <Input id="pd-e-date" type="date" className={`${input} w-auto`}
                      value={eDate} onChange={(e) => setEDate(e.target.value)} />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="pd-e-start">Start</Label>
                    <Input id="pd-e-start" type="time" className={`${input} w-auto`}
                      value={eStart} onChange={(e) => setEStart(e.target.value)} />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="pd-e-end">End</Label>
                    <Input id="pd-e-end" type="time" className={`${input} w-auto`}
                      value={eEnd} onChange={(e) => setEEnd(e.target.value)} />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="pd-e-type">Type</Label>
                    <select id="pd-e-type" className={`${selectCls} w-auto`} value={eType}
                      onChange={(e) => setEType(e.target.value as EntryType)}>
                      <option value="blocked">Blocked</option>
                      <option value="available">Available</option>
                    </select>
                  </div>
                  <Button type="submit" className={btn} disabled={busy}>Add entry</Button>
                </form>
                {entries.length === 0 ? (
                  <p className="text-sm text-muted-foreground">No entries.</p>
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Type</TableHead>
                        <TableHead>Date</TableHead>
                        <TableHead>Time</TableHead>
                        <TableHead className="text-right">
                          <span className="sr-only">Actions</span>
                        </TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {entries.map((en) => (
                        <TableRow key={en.id}>
                          <TableCell>
                            <Badge variant={en.type === "blocked" ? "secondary" : "outline"}>{en.type}</Badge>
                          </TableCell>
                          <TableCell>{en.date}</TableCell>
                          <TableCell>{hhmm(en.start_time)}–{hhmm(en.end_time)}</TableCell>
                          <TableCell className="text-right">
                            <Button type="button" variant="outline" size="sm" className={btn} disabled={busy}
                              onClick={() => void onDeleteEntry(en.id)}>
                              Delete entry
                            </Button>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </section>
            </CardContent>
          </Card>
        </TabsContent>

        {/* Services */}
        <TabsContent value="services" forceMount className={tabContent}>
          <section aria-labelledby="pd-services" className="space-y-3">
            <h2 id="pd-services" className="font-medium">Services</h2>
            <ErrorBanner message={listError} />
            {services.length === 0 ? (
              <p className="text-sm text-muted-foreground">No services yet.</p>
            ) : (
              <ul className="space-y-2">
                {services.map((s) => (
                  <li key={s.id}>
                    <Card className="py-3">
                      <CardContent className="space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="min-w-0 break-words">
                            <span className="font-medium">{s.name}</span>
                            <span className="block text-sm text-muted-foreground">
                              {bookingTypeLabel(s.booking_type)}
                              {s.active ? "" : " · Inactive"}
                            </span>
                          </span>
                          <span className="flex gap-2">
                            <Button
                              type="button"
                              variant="outline"
                              className={btn}
                              aria-label={`Edit ${s.name}`}
                              onClick={() => {
                                setEditingId(s.id);
                                setForm(fromService(s));
                                setSvcError(null);
                              }}
                            >
                              Edit
                            </Button>
                            <Button
                              type="button"
                              variant="outline"
                              className={btn}
                              disabled={busy}
                              aria-label={`${s.active ? "Deactivate" : "Activate"} ${s.name}`}
                              onClick={() => void onToggleService(s)}
                            >
                              {s.active ? "Deactivate" : "Activate"}
                            </Button>
                          </span>
                        </div>
                        <ul className="text-sm text-muted-foreground">
                          {s.duration_prices.map((d) => (
                            <li key={d.duration_minutes}>
                              {d.duration_minutes} min · {formatPrice(d.price, currency)}
                            </li>
                          ))}
                        </ul>
                      </CardContent>
                    </Card>
                  </li>
                ))}
              </ul>
            )}

            <Card>
              <CardContent>
                <form onSubmit={(e) => void onSubmitService(e)} className="space-y-3" noValidate>
                  <h3 className="font-medium">{editingId ? "Edit service" : "Add service"}</h3>
                  <ErrorBanner message={svcError} />
                  <div className="space-y-1.5">
                    <Label htmlFor="svc-name">Service name</Label>
                    <Input id="svc-name" className={input} value={form.name} onChange={(e) => setF("name", e.target.value)} />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="svc-desc">Service description</Label>
                    <Textarea id="svc-desc" className="min-h-[88px]"
                      value={form.description} onChange={(e) => setF("description", e.target.value)} />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="svc-image">Service image URL (optional)</Label>
                    <Input id="svc-image" className={input} value={form.image_url}
                      onChange={(e) => setF("image_url", e.target.value)} />
                  </div>

                  <fieldset className="space-y-2">
                    <legend className="text-sm font-medium">Durations and prices</legend>
                    {form.rows.map((r, i) => (
                      <div
                        key={i}
                        className="grid grid-cols-[1fr_7rem] items-center gap-2 sm:grid-cols-[1fr_8rem_auto_auto]"
                        data-testid="price-row"
                      >
                        <select
                          aria-label={`Duration ${i + 1}`}
                          className={`${selectCls} w-full min-w-0`}
                          value={r.duration_minutes}
                          onChange={(e) => updateRow(i, { duration_minutes: Number(e.target.value) as DurationOption })}
                        >
                          {DURATION_OPTIONS.map((d) => (
                            <option key={d} value={d}>{d} min</option>
                          ))}
                        </select>
                        <Input
                          aria-label={`Price ${i + 1}`}
                          type="number"
                          min="0"
                          step="0.01"
                          inputMode="decimal"
                          className={`${input} w-full min-w-0`}
                          value={r.price}
                          onChange={(e) => updateRow(i, { price: e.target.value })}
                        />
                        <label className="col-span-2 flex min-h-11 items-center gap-2 text-sm sm:col-span-1">
                          <input
                            type="checkbox"
                            aria-label={`Hide price ${i + 1}`}
                            className="size-4"
                            checked={r.hide_price}
                            onChange={(e) => updateRow(i, { hide_price: e.target.checked })}
                          />
                          Hide price
                        </label>
                        <Button type="button" variant="outline" className={`${btn} col-span-2 sm:col-span-1`} aria-label={`Remove row ${i + 1}`}
                          onClick={() => removeRow(i)}>
                          Remove
                        </Button>
                      </div>
                    ))}
                    <Button type="button" variant="outline" className={btn} onClick={addRow}
                      disabled={nextDuration(form.rows) === null}>
                      Add duration
                    </Button>
                  </fieldset>

                  <div className="space-y-1.5">
                    <Label htmlFor="svc-booking-type">Booking type</Label>
                    <select id="svc-booking-type" className={selectCls} value={form.booking_type}
                      onChange={(e) => setF("booking_type", e.target.value as BookingType)}>
                      <option value="free">{bookingTypeLabel("free")}</option>
                      <option value="prepay">{bookingTypeLabel("prepay")}</option>
                    </select>
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="svc-payment">Payment redirect link (optional)</Label>
                    <Input id="svc-payment" type="url" className={input} value={form.payment_url}
                      aria-describedby="svc-payment-help"
                      onChange={(e) => setF("payment_url", e.target.value)} />
                    <p id="svc-payment-help" className="text-xs text-muted-foreground">
                      Required for Prepay. Optional for Pay later: customers see a "Pay online now" button.
                    </p>
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="svc-session-type">Session type</Label>
                    <select id="svc-session-type" className={selectCls} value={form.session_type}
                      onChange={(e) => setF("session_type", e.target.value as ServiceFormState["session_type"])}>
                      <option value="in_person">In person</option>
                      <option value="online">Online</option>
                    </select>
                  </div>
                  {online ? (
                    <div className="space-y-1.5">
                      <Label htmlFor="svc-meeting">Meeting link</Label>
                      <Input id="svc-meeting" type="url" className={input} value={form.meeting_link}
                        onChange={(e) => setF("meeting_link", e.target.value)} />
                    </div>
                  ) : (
                    <div className="space-y-1.5">
                      <Label htmlFor="svc-location">Location</Label>
                      <Input id="svc-location" className={input} value={form.location}
                        onChange={(e) => setF("location", e.target.value)} />
                    </div>
                  )}
                  <div className="flex gap-2">
                    <Button type="submit" className={btn} disabled={busy}>
                      {editingId ? "Save service" : "Add service"}
                    </Button>
                    {editingId && (
                      <Button type="button" variant="outline" className={btn} onClick={resetForm}>Cancel</Button>
                    )}
                  </div>
                </form>
              </CardContent>
            </Card>
          </section>
        </TabsContent>
      </Tabs>
    </div>
  );
}
