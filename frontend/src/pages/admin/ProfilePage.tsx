import { useEffect, useMemo, useState, type FormEvent } from "react";
import { ValidationError, apiRequest } from "../../api/client";
import { CURRENCY_OPTIONS, DEFAULT_CURRENCY } from "../../lib/currencies";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ErrorAlert } from "@/components/ErrorAlert";
import AiAccessCard from "./AiAccessCard";
import { DEFAULT_PROVIDER_LABEL, pluralize, withArticle } from "@/lib/providerLabel";
import { resetProviderLabelCache } from "@/lib/useProviderLabel";
import { TenantScope, ThemePicker, resolveTenantTheme, type TenantTheme } from "@/theme";

interface TenantDoc {
  id: string;
  name: string;
  tenant_slug: string;
  timezone: string;
  currency?: string;
  theme?: unknown;
  provider_label?: string | null;
  logo_url?: string | null;
  notification_email?: string | null;
  business_phone?: string | null;
  business_email?: string | null;
  cancellation_cutoff_hours?: number | null;
}

const DEFAULT_CUTOFF_HOURS = 24;

const LABEL_EXAMPLES = ["Consultant", "Massage therapist", "Psychic reader"];

const PUBLIC_ORIGIN = "https://booking.onekarma.ai";

export function publicOrigin(): string {
  const { origin, hostname } = window.location;
  return hostname === "localhost" || hostname === "127.0.0.1" ? PUBLIC_ORIGIN : origin;
}

function timezoneOptions(): string[] {
  const intl = Intl as unknown as { supportedValuesOf?: (k: string) => string[] };
  try {
    return intl.supportedValuesOf ? intl.supportedValuesOf("timeZone") : [];
  } catch {
    return [];
  }
}

const selectClass =
  "flex min-h-[44px] w-full rounded-md border border-input bg-transparent px-3 py-2 text-base shadow-xs outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 md:text-sm";

export default function ProfilePage() {
  const [tenant, setTenant] = useState<TenantDoc | null>(null);
  const [name, setName] = useState("");
  const [timezone, setTimezone] = useState("");
  const [currency, setCurrency] = useState(DEFAULT_CURRENCY);
  const [providerLabel, setProviderLabel] = useState(DEFAULT_PROVIDER_LABEL);
  const [theme, setTheme] = useState<TenantTheme>("neutral");
  const [logoUrl, setLogoUrl] = useState("");
  const [notificationEmail, setNotificationEmail] = useState("");
  const [businessPhone, setBusinessPhone] = useState("");
  const [businessEmail, setBusinessEmail] = useState("");
  const [cutoffHours, setCutoffHours] = useState(String(DEFAULT_CUTOFF_HOURS));
  const [logoFailed, setLogoFailed] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const zones = useMemo(timezoneOptions, []);

  useEffect(() => {
    const controller = new AbortController();
    apiRequest<TenantDoc>("/admin/tenant", { signal: controller.signal })
      .then((t) => {
        setTenant(t);
        setName(t.name ?? "");
        setTimezone(t.timezone ?? "");
        setCurrency(t.currency ?? DEFAULT_CURRENCY);
        setProviderLabel(t.provider_label?.trim() || DEFAULT_PROVIDER_LABEL);
        setTheme(resolveTenantTheme(t.theme));
        setLogoUrl(t.logo_url ?? "");
        setNotificationEmail(t.notification_email ?? "");
        setBusinessPhone(t.business_phone ?? "");
        setBusinessEmail(t.business_email ?? "");
        setCutoffHours(String(t.cancellation_cutoff_hours ?? DEFAULT_CUTOFF_HOURS));
      })
      .catch(() => {
        if (!controller.signal.aborted) setLoadError("Could not load your profile.");
      });
    return () => controller.abort();
  }, []);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setSaved(false);
    setError(null);
    const cutoffText = cutoffHours.trim();
    const cutoff = Number(cutoffText);
    if (cutoffText === "" || !Number.isInteger(cutoff) || cutoff < 0 || cutoff > 720) {
      setFieldErrors({ cancellation_cutoff_hours: "Enter a whole number from 0 to 720." });
      return;
    }
    setSaving(true);
    setFieldErrors({});
    try {
      const updated = await apiRequest<TenantDoc>("/admin/tenant", {
        method: "PUT",
        body: { name, timezone, currency, theme, provider_label: providerLabel.trim(), logo_url: logoUrl.trim(),
          notification_email: notificationEmail.trim(),
          business_phone: businessPhone.trim(),
          business_email: businessEmail.trim(),
          cancellation_cutoff_hours: cutoff,
        },
      });
      setTenant((prev) => ({ ...(prev as TenantDoc), ...updated }));
      resetProviderLabelCache();
      setSaved(true);
      toast.success("Saved");
    } catch (err) {
      if (err instanceof ValidationError) setFieldErrors(err.fieldErrors);
      setError("Could not save your changes. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  if (loadError) return <ErrorAlert message={loadError} className="m-2" />;
  if (!tenant) return <p role="status" className="p-2">Loading…</p>;

  const link = `${publicOrigin()}/book/${tenant.tenant_slug}`;
  const chatLink = `${publicOrigin()}/chat/${tenant.tenant_slug}`;

  return (
    <form onSubmit={onSubmit} className="mx-auto flex w-full max-w-lg flex-col gap-4 p-2">
      <Card>
        <CardHeader>
          <h1 className="text-xl font-semibold leading-none">Profile</h1>
          <CardDescription>Your business details and booking page look.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="profile-name">Business name</Label>
            <Input
              id="profile-name"
              className="min-h-11"
              value={name}
              required
              maxLength={100}
              onChange={(e) => setName(e.target.value)}
            />
            {fieldErrors.name && <p role="alert" className="text-sm text-destructive">{fieldErrors.name}</p>}
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="profile-notification-email">Notification email (optional)</Label>
            <Input
              id="profile-notification-email"
              type="email"
              autoComplete="email"
              className="min-h-11"
              value={notificationEmail}
              maxLength={254}
              aria-describedby="profile-notification-email-help"
              onChange={(e) => setNotificationEmail(e.target.value)}
            />
            <p id="profile-notification-email-help" className="text-sm text-muted-foreground">
              Booking emails go to this address. If empty, they go to all admins.
            </p>
            {fieldErrors.notification_email && (
              <p role="alert" className="text-sm text-destructive">{fieldErrors.notification_email}</p>
            )}
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="profile-business-phone">Business phone</Label>
            <Input
              id="profile-business-phone"
              type="tel"
              autoComplete="tel"
              className="min-h-11"
              value={businessPhone}
              maxLength={30}
              aria-describedby="profile-business-contact-help"
              onChange={(e) => setBusinessPhone(e.target.value)}
            />
            {fieldErrors.business_phone && (
              <p role="alert" className="text-sm text-destructive">{fieldErrors.business_phone}</p>
            )}
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="profile-business-email">Business email</Label>
            <Input
              id="profile-business-email"
              type="email"
              autoComplete="email"
              className="min-h-11"
              value={businessEmail}
              maxLength={254}
              aria-describedby="profile-business-contact-help"
              onChange={(e) => setBusinessEmail(e.target.value)}
            />
            <p id="profile-business-contact-help" className="text-sm text-muted-foreground">
              Shown in booking emails and on the customer's manage page.
            </p>
            {fieldErrors.business_email && (
              <p role="alert" className="text-sm text-destructive">{fieldErrors.business_email}</p>
            )}
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="profile-cutoff-hours">Cancellation / reschedule cutoff (hours)</Label>
            <Input
              id="profile-cutoff-hours"
              type="number"
              inputMode="numeric"
              min={0}
              max={720}
              step={1}
              className="min-h-11"
              value={cutoffHours}
              aria-describedby="profile-cutoff-hours-help"
              onChange={(e) => setCutoffHours(e.target.value)}
            />
            <p id="profile-cutoff-hours-help" className="text-sm text-muted-foreground">
              Customers can cancel or reschedule online until this many hours before the start. Default 24.
            </p>
            {fieldErrors.cancellation_cutoff_hours && (
              <p role="alert" className="text-sm text-destructive">{fieldErrors.cancellation_cutoff_hours}</p>
            )}
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="profile-logo-url">Business logo URL</Label>
            <Input
              id="profile-logo-url"
              type="url"
              className="min-h-11"
              value={logoUrl}
              placeholder="https://…"
              maxLength={500}
              onChange={(e) => {
                setLogoUrl(e.target.value);
                setLogoFailed(false);
              }}
            />
            {logoUrl.trim() &&
              (logoFailed ? (
                <p className="text-sm text-muted-foreground">Logo could not be loaded</p>
              ) : (
                <img
                  src={logoUrl.trim()}
                  alt="Logo preview"
                  className="h-10 w-auto self-start object-contain"
                  onError={() => setLogoFailed(true)}
                />
              ))}
            {fieldErrors.logo_url && <p role="alert" className="text-sm text-destructive">{fieldErrors.logo_url}</p>}
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="profile-timezone">Time zone</Label>
            <Input
              id="profile-timezone"
              className="min-h-11"
              value={timezone}
              required
              list="profile-timezones"
              onChange={(e) => setTimezone(e.target.value)}
            />
            <datalist id="profile-timezones">
              {zones.map((z) => (
                <option key={z} value={z} />
              ))}
            </datalist>
            {fieldErrors.timezone && <p role="alert" className="text-sm text-destructive">{fieldErrors.timezone}</p>}
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="profile-currency">Currency</Label>
            <select
              id="profile-currency"
              className={selectClass}
              value={currency}
              onChange={(e) => setCurrency(e.target.value)}
            >
              {CURRENCY_OPTIONS.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
            {fieldErrors.currency && <p role="alert" className="text-sm text-destructive">{fieldErrors.currency}</p>}
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="profile-provider-label">Provider label</Label>
            <Input
              id="profile-provider-label"
              className="min-h-11"
              value={providerLabel}
              maxLength={30}
              onChange={(e) => setProviderLabel(e.target.value)}
            />
            <p className="text-sm text-muted-foreground">
              What you call the people clients book with. For example:
            </p>
            <div className="flex flex-wrap gap-2">
              {LABEL_EXAMPLES.map((ex) => (
                <Button key={ex} type="button" variant="outline" size="sm" className="min-h-11" onClick={() => setProviderLabel(ex)}>
                  {ex}
                </Button>
              ))}
            </div>
            <p className="text-sm text-muted-foreground" data-testid="provider-label-preview">
              Clients will see: &ldquo;Choose {withArticle(providerLabel)}&rdquo; and &ldquo;{pluralize(providerLabel)}&rdquo;
            </p>
            {fieldErrors.provider_label && <p role="alert" className="text-sm text-destructive">{fieldErrors.provider_label}</p>}
          </div>

          <div className="flex flex-col gap-1.5">
            <span className="text-sm font-medium">Public booking link</span>
            <a href={link} className="inline-flex min-h-11 items-center break-all text-primary underline">
              {link}
            </a>
          </div>

          <div className="flex flex-col gap-1.5">
            <span className="text-sm font-medium">Chat booking link (AI assistant)</span>
            <a href={chatLink} className="inline-flex min-h-11 items-center break-all text-primary underline">
              {chatLink}
            </a>
            <Button
              type="button"
              variant="outline"
              className="min-h-11 self-start"
              onClick={() => {
                void navigator.clipboard?.writeText(chatLink).then(() => toast.success("Chat link copied"));
              }}
            >
              Copy chat link
            </Button>
          </div>

          <div className="flex flex-col gap-1.5">
            <span className="text-sm font-medium">Booking page theme</span>
            <ThemePicker value={theme} onChange={setTheme} />
          </div>

          <TenantScope theme={theme} className="rounded-lg border bg-background p-4 text-foreground">
            <p className="mb-2 text-xs text-muted-foreground">Preview</p>
            <div className="flex flex-col gap-3 rounded-lg border bg-card p-4 text-card-foreground">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">Sample service</span>
                <Badge>CAD 40</Badge>
              </div>
              <div className="flex flex-wrap gap-2">
                {["9:00", "9:30", "10:00"].map((s, i) => (
                  <span
                    key={s}
                    className={
                      i === 0
                        ? "rounded-full bg-primary px-3 py-1 text-sm text-primary-foreground"
                        : "rounded-full border px-3 py-1 text-sm"
                    }
                  >
                    {s}
                  </span>
                ))}
              </div>
              <Button type="button" tabIndex={-1} aria-hidden="true" className="min-h-11">
                Book now
              </Button>
            </div>
          </TenantScope>
        </CardContent>
        <CardFooter className="flex flex-col items-stretch gap-3">
          <Button type="submit" disabled={saving} className="min-h-11">
            {saving ? "Saving…" : "Save"}
          </Button>
          {saved && <p role="status" className="text-sm text-muted-foreground">Saved</p>}
          {error && <ErrorAlert message={error} />}
        </CardFooter>
      </Card>
      <AiAccessCard slug={tenant.tenant_slug} chatUrl={chatLink} />
    </form>
  );
}