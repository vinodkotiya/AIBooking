import { useEffect, useState, type ReactNode } from "react";
import { AppHeader } from "@/components/AppHeader";
import { ErrorAlert } from "@/components/ErrorAlert";
import { LoadingState } from "@/components/LoadingState";
import { StepIndicator } from "@/components/StepIndicator";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { TenantScope } from "@/theme";
import { NotFoundError } from "../../api/client";
import {
  getTenant,
  listProviderServices,
  listPublicProviders,
  type BookingResponse,
  type DurationPrice,
  type PublicProvider,
  type PublicService,
  type PublicTenant,
} from "../../api/publicApi";
import { BookingForm } from "./BookingForm";
import LookupBox from "./LookupBox";
import { withArticle } from "@/lib/providerLabel";
import { initialStep, resolveFlow, type Step } from "./lib/flow";
import { redirectToPaymentIfNeeded } from "./paymentRedirect";
import { Confirmation } from "./steps/Confirmation";
import { DurationPicker } from "./steps/DurationPicker";
import { ProviderHeader } from "./steps/ProviderHeader";
import { ProviderList } from "./steps/ProviderList";
import { ServiceCard, ServiceList } from "./steps/ServiceList";
import { SlotPicker } from "./steps/SlotPicker";

export const CONFLICT_MESSAGE = "That time was just taken. Please choose another time.";
export const EMPTY_MESSAGE = "No bookings are currently available.";

type Load =
  | { kind: "loading" }
  | { kind: "not-found" }
  | { kind: "error" }
  | { kind: "ready"; tenant: PublicTenant; providers: PublicProvider[] };

type Services =
  | { kind: "loading" }
  | { kind: "error" }
  | { kind: "ready"; services: PublicService[] };

function BackButton({ onClick }: { onClick: () => void }) {
  return (
    <Button type="button" variant="ghost" className="mb-3 min-h-11 min-w-11 px-2" onClick={onClick}>
      ← Back
    </Button>
  );
}

/** Header title: optional tenant logo (hidden on load error) before the business name. */
export function HeaderTitle({ name, logoUrl }: { name: string; logoUrl?: string | null }) {
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const showLogo = !!logoUrl && failedUrl !== logoUrl;
  return (
    <span className="flex min-w-0 items-center gap-2">
      {showLogo && (
        <img
          src={logoUrl}
          alt={name}
          className="h-8 sm:h-10 w-auto object-contain"
          onError={() => setFailedUrl(logoUrl)}
        />
      )}
      <span className="block truncate text-lg font-semibold">{name}</span>
    </span>
  );
}

/** Tenant-themed page shell: header, step indicator and a centered card. */
function Shell({
  theme,
  title,
  logoUrl,
  step,
  steps,
  bare = false,
  wide = false,
  lookupSlug,
  children,
}: {
  theme?: unknown;
  title?: string;
  logoUrl?: string | null;
  step?: Step;
  steps?: Step[];
  /** Render children without the card (they bring their own container). */
  bare?: boolean;
  /** Wider container for the 2-column card lists. */
  wide?: boolean;
  /** When set, renders the "Already have a booking?" box under the card. */
  lookupSlug?: string;
  children: ReactNode;
}) {
  return (
    <TenantScope theme={theme} className="min-h-screen bg-muted/40 text-foreground">
      <AppHeader title={title && <HeaderTitle name={title} logoUrl={logoUrl} />} />
      <div
        className={`mx-auto w-full max-w-md overflow-x-hidden p-4 ${wide ? "sm:max-w-2xl" : "sm:max-w-lg"}`}
      >
        {step && steps && <StepIndicator current={step} steps={steps} className="mb-3" />}
        {bare ? (
          children
        ) : (
          <Card className="w-full gap-0 p-4">
            <main>{children}</main>
          </Card>
        )}
        {lookupSlug && <LookupBox slug={lookupSlug} />}
      </div>
    </TenantScope>
  );
}

const heading = "mb-3 text-xl font-bold";

export function PublicBookingFlow({ slug }: { slug: string }) {
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const [step, setStep] = useState<Step>("provider");
  const [provider, setProvider] = useState<PublicProvider | null>(null);
  const [service, setService] = useState<PublicService | null>(null);
  const [durationPrice, setDurationPrice] = useState<DurationPrice | null>(null);
  const [startIso, setStartIso] = useState<string | null>(null);
  const [booking, setBooking] = useState<BookingResponse | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [services, setServices] = useState<Services>({ kind: "loading" });

  useEffect(() => {
    const ctrl = new AbortController();
    setLoad({ kind: "loading" });
    Promise.all([getTenant(slug, ctrl.signal), listPublicProviders(slug, ctrl.signal)])
      .then(([tenant, providers]) => {
        setLoad({ kind: "ready", tenant, providers });
        const first = initialStep(providers);
        setStep(first);
        setProvider(providers.length === 1 ? providers[0] : null);
      })
      .catch((e: unknown) => {
        if (ctrl.signal.aborted) return;
        setLoad({ kind: e instanceof NotFoundError ? "not-found" : "error" });
      });
    return () => ctrl.abort();
  }, [slug]);

  const providerId = provider?.id ?? null;
  useEffect(() => {
    if (step !== "service" || providerId === null) return;
    const ctrl = new AbortController();
    setServices({ kind: "loading" });
    listProviderServices(slug, providerId, ctrl.signal)
      .then((list) => {
        if (ctrl.signal.aborted) return;
        setServices({ kind: "ready", services: list });
        if (list.length === 1) {
          setService(list[0]);
          setStep("duration");
        }
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setServices({ kind: "error" });
      });
    return () => ctrl.abort();
  }, [slug, step, providerId]);

  if (load.kind === "loading")
    return (
      <Shell>
        <LoadingState />
      </Shell>
    );
  if (load.kind === "not-found")
    return (
      <Shell>
        <ErrorAlert message="Tenant not found" />
      </Shell>
    );
  if (load.kind === "error")
    return (
      <Shell>
        <ErrorAlert message="Something went wrong. Please try again." />
      </Shell>
    );

  const { tenant, providers } = load;
  const serviceCount = services.kind === "ready" ? services.services.length : null;
  const flow = resolveFlow({ providerCount: providers.length, serviceCount });
  const steps = flow.steps;
  const shell = { theme: tenant.theme, title: tenant.name, logoUrl: tenant.logo_url, steps };
  const lookup = { lookupSlug: slug };
  const bookAnother = () => {
    setProvider(providers.length === 1 ? providers[0] : null);
    setService(null);
    setDurationPrice(null);
    setStartIso(null);
    setBooking(null);
    setNotice(null);
    setServices({ kind: "loading" });
    setStep(initialStep(providers));
  };

  if (step === "empty" || providers.length === 0) {
    return (
      <Shell {...shell}>
        <p role="status">{EMPTY_MESSAGE}</p>
      </Shell>
    );
  }

  const bookingType = service?.booking_type ?? "free";

  switch (step) {
    case "provider":
      return (
        <Shell {...shell} {...lookup} step={step} wide>
          <h1 className={heading}>{`Choose ${withArticle(tenant.provider_label ?? "Provider")}`}</h1>
          <ProviderList
            providers={providers}
            timezone={tenant.timezone}
            onSelect={(p) => {
              setProvider(p);
              setServices({ kind: "loading" });
              setStep("service");
            }}
          />
        </Shell>
      );
    case "service":
      return (
        <Shell {...shell} {...lookup} step={step} wide>
          {providers.length > 1 && <BackButton onClick={() => setStep("provider")} />}
          {provider && <ProviderHeader provider={provider} />}
          <h1 className={heading}>Choose a service</h1>
          {services.kind === "loading" && <LoadingState />}
          {services.kind === "error" && <ErrorAlert message="Something went wrong. Please try again." />}
          {services.kind === "ready" && services.services.length === 0 && (
            <p role="status">{EMPTY_MESSAGE}</p>
          )}
          {services.kind === "ready" && services.services.length > 0 && (
            <ServiceList
              services={services.services}
              currency={tenant.currency}
              onSelect={(s) => {
                setService(s);
                setStep("duration");
              }}
            />
          )}
        </Shell>
      );
    case "duration":
      if (!service) return null;
      return (
        <Shell {...shell} {...lookup} step={step}>
          {flow.backFromDuration && (
            <BackButton
              onClick={() => {
                if (flow.backFromDuration === "provider") {
                  setService(null);
                  setProvider(null);
                  setServices({ kind: "loading" });
                }
                setStep(flow.backFromDuration as Step);
              }}
            />
          )}
          {provider && <ProviderHeader provider={provider} />}
          <ServiceCard service={service} currency={tenant.currency} />
          <h2 className="mb-2 font-medium">Choose a duration</h2>
          <DurationPicker
            durationPrices={service.duration_prices}
            currency={tenant.currency}
            bookingType={bookingType}
            onSelect={(dp) => {
              setDurationPrice(dp);
              setNotice(null);
              setStep("slot");
            }}
          />
        </Shell>
      );
    case "slot":
      if (!service || !durationPrice) return null;
      return (
        <Shell {...shell} {...lookup} step={step}>
          <BackButton onClick={() => setStep("duration")} />
          {provider && <ProviderHeader provider={provider} />}
          <h1 className="text-xl font-bold">{service.name}</h1>
          <p className="mt-1 text-muted-foreground">{durationPrice.duration_minutes} min</p>
          {notice && <ErrorAlert className="mt-3" message={notice} />}
          <SlotPicker
            // Changing the key remounts the picker, which refetches slots.
            key={`${service.id}:${durationPrice.duration_minutes}:${attempt}`}
            slug={slug}
            timezone={tenant.timezone}
            serviceId={service.id}
            duration={durationPrice.duration_minutes}
            onSelect={(iso) => {
              setStartIso(iso);
              setNotice(null);
              setStep("details");
            }}
          />
        </Shell>
      );
    case "details":
      if (!provider || !service || !durationPrice || !startIso) return null;
      return (
        <Shell {...shell} step={step} bare>
          <BookingForm
            slug={slug}
            selection={{
              provider,
              service,
              tenant,
              duration: durationPrice.duration_minutes,
              startIso,
            }}
            onBack={() => setStep("slot")}
            onConflict={() => {
              setNotice(CONFLICT_MESSAGE);
              setAttempt((n) => n + 1);
              setStep("slot");
            }}
            onBooked={(b) => {
              if (redirectToPaymentIfNeeded(b)) return;
              setBooking(b);
              setStep("confirmation");
            }}
          />
        </Shell>
      );
    case "confirmation":
      if (!booking) return null;
      return (
        <Shell {...shell} bare>
          <Confirmation
            booking={booking}
            bookingType={bookingType}
            logoUrl={tenant.logo_url}
            businessName={tenant.name}
            manageToken={booking.manage_token}
            calendarLinks={booking.calendar_links}
            customerEmail={booking.customer_email}
            onBookAnother={bookAnother}
          />
        </Shell>
      );
  }
  return null;
}
