import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { AppHeader } from "@/components/AppHeader";
import { CalendarButtons } from "@/components/CalendarButtons";
import { ErrorAlert } from "@/components/ErrorAlert";
import { LoadingState } from "@/components/LoadingState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { TenantScope } from "@/theme";
import { ConflictError, NotFoundError, RateLimitError } from "@/api/client";
import {
  cancelManage,
  getManage,
  icsDownloadUrl,
  rescheduleManage,
  type ManageDetails,
} from "@/api/manageApi";
import { formatPrice } from "@/lib/format";
import { HeaderTitle } from "@/components/HeaderTitle";
import { CancelDialog } from "./CancelDialog";
import { formatClock, formatDate } from "./formatWhen";
import { actionOpens, viewModel } from "./manageView";
import { RescheduleView } from "./RescheduleView";

type PageState =
  | "loading"
  | "not-found"
  | "error"
  | "details"
  | "cancel-confirm"
  | "cancelled"
  | "reschedule"
  | "reschedule-confirm"
  | "rescheduled";

const GENERIC_ERROR = "Something went wrong. Please try again.";
const RATE_LIMIT_ERROR = "Too many requests. Please wait a few minutes and try again.";
const TAKEN = "That time was just taken. Please choose another time.";

function useNoIndex() {
  useEffect(() => {
    const meta = document.createElement("meta");
    meta.name = "robots";
    meta.content = "noindex";
    document.head.appendChild(meta);
    return () => {
      meta.remove();
    };
  }, []);
}

function startDownload(url: string) {
  const a = document.createElement("a");
  a.href = url;
  a.download = "";
  a.rel = "noopener noreferrer";
  document.body.appendChild(a);
  a.click();
  a.remove();
}

function statusLabel(status: ManageDetails["status"]): string {
  return status === "pending" ? "Pending payment" : status === "cancelled" ? "Cancelled" : "Confirmed";
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5 py-2 sm:flex-row sm:gap-4">
      <dt className="text-sm text-muted-foreground sm:w-32 sm:shrink-0">{label}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </div>
  );
}

function DetailsCard({ d }: { d: ManageDetails }) {
  const tz = d.timezone;
  return (
    <div>
      <div className="flex items-center justify-between gap-2">
        <h1 className="text-xl font-bold">{d.service_name}</h1>
        <Badge variant={d.status === "cancelled" ? "destructive" : "secondary"}>{statusLabel(d.status)}</Badge>
      </div>
      <dl className="mt-2 divide-y">
        <Row label="Date">{formatDate(d.start_datetime, tz)}</Row>
        <Row label="Time">
          {formatClock(d.start_datetime, tz)} – {formatClock(d.end_datetime, tz)} ({d.timezone_abbr})
        </Row>
        <Row label={d.tenant.provider_label || "Provider"}>{d.provider_name}</Row>
        <Row label="Location">
          {d.session_type === "online" ? (
            d.meeting_link ? (
              <a className="underline" href={d.meeting_link} target="_blank" rel="noopener noreferrer">
                Join online
              </a>
            ) : (
              "Online"
            )
          ) : (
            <>
              {d.location ?? "In person"}
              {d.map_url && (
                <>
                  {" "}
                  <a className="underline" href={d.map_url} target="_blank" rel="noopener noreferrer">
                    Map
                  </a>
                </>
              )}
            </>
          )}
        </Row>
        {d.price !== null && !d.hide_price && <Row label="Price">{formatPrice(d.price, d.currency)}</Row>}
        <Row label="Booking ID">{d.booking_ref}</Row>
        <Row label="Name">{d.customer_name}</Row>
        <Row label="Email">{d.customer_email_masked}</Row>
      </dl>
    </div>
  );
}

export default function ManagePage() {
  const { token = "" } = useParams<{ token: string }>();
  const [params] = useSearchParams();
  const action = params.get("action");
  useNoIndex();

  const [state, setState] = useState<PageState>("loading");
  const [details, setDetails] = useState<ManageDetails | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [loadTry, setLoadTry] = useState(0);
  const handledAction = useRef(false);

  useEffect(() => {
    const ctrl = new AbortController();
    setState("loading");
    getManage(token, ctrl.signal)
      .then((d) => {
        setDetails(d);
        setState("details");
      })
      .catch((e: unknown) => {
        if (ctrl.signal.aborted) return;
        setState(e instanceof NotFoundError ? "not-found" : "error");
      });
    return () => ctrl.abort();
  }, [token, loadTry]);

  // Handle ?action= once, after the details have loaded.
  useEffect(() => {
    if (handledAction.current || !details || state !== "details") return;
    handledAction.current = true;
    const open = actionOpens(action, details);
    if (open === "cancel") setState("cancel-confirm");
    else if (open === "reschedule") setState("reschedule");
    else if (open === "ics") startDownload(icsDownloadUrl(token));
  }, [action, details, state, token]);

  const doCancel = useCallback(async () => {
    setBusy(true);
    setNotice(null);
    try {
      const d = await cancelManage(token);
      setDetails(d);
      setState("cancelled");
    } catch (e) {
      setNotice(
        e instanceof ConflictError
          ? e.message || "This booking can't be cancelled."
          : e instanceof RateLimitError
            ? RATE_LIMIT_ERROR
            : GENERIC_ERROR,
      );
    } finally {
      setBusy(false);
    }
  }, [token]);

  const doReschedule = useCallback(async () => {
    if (!chosen) return;
    setBusy(true);
    setNotice(null);
    try {
      const d = await rescheduleManage(token, chosen);
      setDetails(d);
      setState("rescheduled");
    } catch (e) {
      if (e instanceof ConflictError) {
        setNotice(TAKEN);
        setChosen(null);
        setReloadKey((n) => n + 1);
        setState("reschedule");
      } else {
        setNotice(e instanceof RateLimitError ? RATE_LIMIT_ERROR : GENERIC_ERROR);
      }
    } finally {
      setBusy(false);
    }
  }, [token, chosen]);

  const theme = details?.tenant.theme;
  const title = details?.tenant.name;

  let body: React.ReactNode;
  if (state === "loading") {
    body = <LoadingState label="Loading your booking…" />;
  } else if (state === "not-found") {
    body = (
      <p role="alert" className="py-4">
        This booking link is not valid or has expired.
      </p>
    );
  } else if (state === "error" || !details) {
    body = <ErrorAlert message={GENERIC_ERROR} retryLabel="Try again" onRetry={() => setLoadTry((n) => n + 1)} />;
  } else if (state === "cancelled") {
    body = (
      <div>
        <h1 className="text-xl font-bold">Your booking was cancelled</h1>
        <p className="mt-2 text-muted-foreground">
          {details.service_name} on {formatDate(details.start_datetime, details.timezone)} at{" "}
          {formatClock(details.start_datetime, details.timezone)} is cancelled.
        </p>
        <Button asChild className="mt-4 min-h-11">
          <Link to={details.book_again_path || `/book/${details.tenant.slug}`}>Book again</Link>
        </Button>
      </div>
    );
  } else if (state === "rescheduled") {
    body = (
      <div>
        <h1 className="text-xl font-bold">Your booking was rescheduled</h1>
        <p className="mt-2">
          New time: {formatDate(details.start_datetime, details.timezone)},{" "}
          {formatClock(details.start_datetime, details.timezone)} – {formatClock(details.end_datetime, details.timezone)} (
          {details.timezone_abbr})
        </p>
        <Button type="button" className="mt-4 min-h-11" onClick={() => setState("details")}>
          View booking
        </Button>
      </div>
    );
  } else if (state === "reschedule" || state === "reschedule-confirm") {
    body = (
      <RescheduleView
        token={token}
        details={details}
        chosen={state === "reschedule-confirm" ? chosen : null}
        busy={busy}
        notice={notice}
        reloadKey={reloadKey}
        onChoose={(iso) => {
          setNotice(null);
          setChosen(iso);
          setState("reschedule-confirm");
        }}
        onBackToPicker={() => {
          setNotice(null);
          setChosen(null);
          setState("reschedule");
        }}
        onConfirm={doReschedule}
        onCancel={() => {
          setNotice(null);
          setChosen(null);
          setState("details");
        }}
      />
    );
  } else {
    const vm = viewModel(details);
    body = (
      <div>
        <DetailsCard d={details} />
        {details.payment_url && details.status === "pending" && (
          <Button asChild className="mt-4 min-h-11 w-full sm:w-auto">
            <a href={details.payment_url} rel="noopener noreferrer">
              Pay now
            </a>
          </Button>
        )}
        {vm.showCalendar && details.calendar_links && (
          <section className="mt-4">
            <h2 className="mb-2 font-medium">Add to calendar</h2>
            <CalendarButtons links={details.calendar_links} icsHref={icsDownloadUrl(token)} />
          </section>
        )}
        {(vm.showReschedule || vm.showCancel) && (
          <div className="mt-4 flex flex-col gap-2 sm:flex-row">
            {vm.showReschedule && (
              <Button type="button" className="min-h-11" onClick={() => setState("reschedule")}>
                Reschedule
              </Button>
            )}
            {vm.showCancel && (
              <Button
                type="button"
                variant="outline"
                className="min-h-11"
                onClick={() => {
                  setNotice(null);
                  setState("cancel-confirm");
                }}
              >
                Cancel booking
              </Button>
            )}
          </div>
        )}
        {vm.reasonText && <p className="mt-4 text-sm text-muted-foreground">{vm.reasonText}</p>}
        {vm.contactLine && <p className="mt-1 text-sm">{vm.contactLine}</p>}
        {details.status === "cancelled" && (
          <Button asChild variant="outline" className="mt-4 min-h-11">
            <Link to={details.book_again_path || `/book/${details.tenant.slug}`}>Book again</Link>
          </Button>
        )}
      </div>
    );
  }

  return (
    <TenantScope theme={theme} className="min-h-screen bg-muted/40 text-foreground">
      <AppHeader title={title ? <HeaderTitle name={title} logoUrl={details?.tenant.logo_url} /> : undefined} />
      <div className="mx-auto w-full max-w-md overflow-x-hidden p-4 sm:max-w-lg">
        <Card className="w-full gap-0 p-4">
          <main>{body}</main>
        </Card>
      </div>
      {details && (
        <CancelDialog
          open={state === "cancel-confirm"}
          busy={busy}
          error={state === "cancel-confirm" ? notice : null}
          summary={`${details.service_name} on ${formatDate(details.start_datetime, details.timezone)} at ${formatClock(details.start_datetime, details.timezone)}.`}
          onConfirm={doCancel}
          onClose={() => {
            setNotice(null);
            setState("details");
          }}
        />
      )}
    </TenantScope>
  );
}

export { ManagePage };
