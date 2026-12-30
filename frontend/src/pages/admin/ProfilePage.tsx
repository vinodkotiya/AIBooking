import { useEffect, useMemo, useState, type FormEvent } from "react";
import { ValidationError, apiRequest } from "../../api/client";

interface TenantDoc {
  id: string;
  name: string;
  tenant_slug: string;
  timezone: string;
}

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

const inputClass = "min-h-[44px] w-full rounded border px-3 py-2";

export default function ProfilePage() {
  const [tenant, setTenant] = useState<TenantDoc | null>(null);
  const [name, setName] = useState("");
  const [timezone, setTimezone] = useState("");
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
      })
      .catch(() => {
        if (!controller.signal.aborted) setLoadError("Could not load your profile.");
      });
    return () => controller.abort();
  }, []);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setSaved(false);
    setError(null);
    setFieldErrors({});
    try {
      const updated = await apiRequest<TenantDoc>("/admin/tenant", {
        method: "PUT",
        body: { name, timezone },
      });
      setTenant((prev) => ({ ...(prev as TenantDoc), ...updated }));
      setSaved(true);
    } catch (err) {
      if (err instanceof ValidationError) setFieldErrors(err.fieldErrors);
      setError("Could not save your changes. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  if (loadError) return <p role="alert" className="p-2">{loadError}</p>;
  if (!tenant) return <p role="status" className="p-2">Loading…</p>;

  const link = `${publicOrigin()}/book/${tenant.tenant_slug}`;

  return (
    <form onSubmit={onSubmit} className="mx-auto flex w-full max-w-lg flex-col gap-4 p-2">
      <h1 className="text-xl font-semibold">Profile</h1>

      <div className="flex flex-col gap-1">
        <label htmlFor="profile-name" className="text-sm font-medium">Business name</label>
        <input
          id="profile-name"
          className={inputClass}
          value={name}
          required
          maxLength={100}
          onChange={(e) => setName(e.target.value)}
        />
        {fieldErrors.name && <p role="alert" className="text-sm text-red-700">{fieldErrors.name}</p>}
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor="profile-timezone" className="text-sm font-medium">Time zone</label>
        <input
          id="profile-timezone"
          className={inputClass}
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
        {fieldErrors.timezone && <p role="alert" className="text-sm text-red-700">{fieldErrors.timezone}</p>}
      </div>

      <div className="flex flex-col gap-1">
        <span className="text-sm font-medium">Public booking link</span>
        <a href={link} className="inline-flex min-h-[44px] items-center break-all text-blue-700 underline">
          {link}
        </a>
      </div>

      <button
        type="submit"
        disabled={saving}
        className="min-h-[44px] rounded bg-blue-600 px-4 text-white disabled:opacity-60"
      >
        {saving ? "Saving…" : "Save"}
      </button>
      {saved && <p role="status" className="text-green-700">Saved</p>}
      {error && <p role="alert" className="text-red-700">{error}</p>}
    </form>
  );
}
