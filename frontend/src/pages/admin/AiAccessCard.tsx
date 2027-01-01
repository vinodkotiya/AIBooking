import { useState } from "react";
import { API_BASE_URL, apiRequest } from "../../api/client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { ErrorAlert } from "@/components/ErrorAlert";

interface KeyStatus {
  has_key: boolean;
  key_prefix: string | null;
  created_at: string | null;
  api_key?: string;
}

/** Absolute URL of the AI booking API OpenAPI file. */
export function openApiUrl(): string {
  const base = API_BASE_URL.startsWith("http") ? API_BASE_URL : window.location.origin + API_BASE_URL;
  return `${base.replace(/\/$/, "")}/v1/openapi.json`;
}

/** Lets an admin get the OpenAPI link and manage the API key used by AI agents. Loads on demand. */
export default function AiAccessCard({ slug, chatUrl }: { slug: string; chatUrl: string }) {
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<KeyStatus | null>(null);
  const [newKey, setNewKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch {
      setError("Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  const load = () =>
    run(async () => {
      setOpen(true);
      setStatus(await apiRequest<KeyStatus>("/admin/api-key"));
    });
  const create = () =>
    run(async () => {
      const res = await apiRequest<KeyStatus>("/admin/api-key", { method: "POST" });
      setNewKey(res.api_key ?? null);
      setStatus(res);
    });
  const revoke = () =>
    run(async () => {
      await apiRequest<void>("/admin/api-key", { method: "DELETE" });
      setNewKey(null);
      setStatus({ has_key: false, key_prefix: null, created_at: null });
    });

  return (
    <Card>
      <CardHeader>
        <h2 className="text-lg font-semibold leading-none">AI booking access</h2>
        <CardDescription>
          Let AI assistants check availability and book for your customers.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {!open ? (
          <Button type="button" variant="outline" className="min-h-11" onClick={load} disabled={busy}>
            Show AI access
          </Button>
        ) : (
          <>
            <div className="text-sm">
              <p className="font-medium">Chat booking link</p>
              <a href={chatUrl} className="break-all text-primary underline" target="_blank" rel="noreferrer">
                {chatUrl}
              </a>
            </div>
            <div className="text-sm">
              <p className="font-medium">OpenAPI file</p>
              <code className="break-all">{openApiUrl()}</code>
            </div>
            <div className="text-sm">
              <p className="font-medium">Business handle (tenant_slug)</p>
              <code>{slug}</code>
            </div>
            <div className="text-sm">
              <p className="font-medium">API key</p>
              {status?.has_key ? (
                <p className="text-muted-foreground">
                  Active: <code>{status.key_prefix}…</code>
                </p>
              ) : (
                <p className="text-muted-foreground">None. Agents can use the handle instead.</p>
              )}
            </div>
            {newKey && (
              <div role="status" className="rounded-md border bg-muted p-3 text-sm">
                <p className="font-medium">Copy your key now. It is shown only once.</p>
                <code className="break-all">{newKey}</code>
              </div>
            )}
            <div className="flex flex-wrap gap-2">
              <Button type="button" className="min-h-11" onClick={create} disabled={busy}>
                {status?.has_key ? "Replace key" : "Create key"}
              </Button>
              {status?.has_key && (
                <Button type="button" variant="outline" className="min-h-11" onClick={revoke} disabled={busy}>
                  Revoke key
                </Button>
              )}
            </div>
          </>
        )}
        {error && <ErrorAlert message={error} />}
      </CardContent>
    </Card>
  );
}
