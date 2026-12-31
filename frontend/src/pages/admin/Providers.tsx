import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Link } from "react-router-dom";
import { createProvider, listProviders } from "../../api/adminProviders";
import type { Provider } from "../../api/adminProviders";
import { ValidationError } from "../../api/client";
import { ErrorAlert } from "@/components/ErrorAlert";
import { LoadingState } from "@/components/LoadingState";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { lower, pluralize } from "@/lib/providerLabel";
import { useProviderLabel } from "@/lib/useProviderLabel";

function initials(name: string): string {
  return (
    name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((w) => w[0]!.toUpperCase())
      .join("") || "?"
  );
}

export default function Providers() {
  const label = useProviderLabel();
  const [providers, setProviders] = useState<Provider[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [imageUrl, setImageUrl] = useState("");
  const [buffer, setBuffer] = useState("0");
  const [nameError, setNameError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setProviders(await listProviders());
      setError(null);
    } catch {
      setError("Could not load providers.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) {
      setNameError("Name is required");
      return;
    }
    setBusy(true);
    setNameError(null);
    setError(null);
    try {
      await createProvider({
        name: name.trim(),
        description: description.trim(),
        image_url: imageUrl.trim() || null,
        buffer_minutes: Number(buffer) || 0,
      });
      setName("");
      setDescription("");
      setImageUrl("");
      setBuffer("0");
      await load();
    } catch (err) {
      // Keep the entered values so the admin can retry.
      if (err instanceof ValidationError) {
        setNameError(err.fieldErrors.name ?? "Invalid provider details");
      } else {
        setError("Could not save provider.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="w-full min-w-0 space-y-4 overflow-x-hidden p-2 md:p-4">
      <h1 className="text-xl font-semibold">{pluralize(label)}</h1>
      {error && <ErrorAlert message={error} />}

      <div className="grid gap-4 md:grid-cols-[1fr_20rem] md:items-start">
        <div className="order-2 md:order-1">
          {loading ? (
            <LoadingState />
          ) : providers.length === 0 ? (
            <p className="text-sm text-muted-foreground">No {lower(pluralize(label))} yet.</p>
          ) : (
            <ul className="grid gap-3 sm:grid-cols-2">
              {providers.map((p) => {
                const count = p.service_count ?? 0;
                const bookingCount = p.booking_count ?? 0;
                return (
                  <li key={p.id}>
                    <Card className="h-full py-4">
                      <CardContent className="flex flex-wrap items-center gap-3 px-4">
                        <Avatar className="size-12">
                          {p.image_url && <AvatarImage src={p.image_url} alt="" />}
                          <AvatarFallback aria-hidden="true">{initials(p.name)}</AvatarFallback>
                        </Avatar>
                        <div className="min-w-0 flex-1">
                          <p className="break-words font-medium">{p.name}</p>
                          {(p.contact_email || p.contact_phone) && (
                            <p className="break-words text-xs text-muted-foreground">
                              {[p.contact_email, p.contact_phone].filter(Boolean).join(" · ")}
                            </p>
                          )}
                          <p className="text-sm text-muted-foreground">
                            {count} {count === 1 ? "service" : "services"}
                          </p>
                          <p className="text-xs text-muted-foreground">
                            {bookingCount} {bookingCount === 1 ? "booking" : "bookings"}
                          </p>
                        </div>
                        <Badge variant={p.active ? "default" : "secondary"}>
                          {p.active ? "Active" : "Inactive"}
                        </Badge>
                        <Button asChild variant="outline" className="min-h-11 min-w-11">
                          <Link to={`/admin/providers/${p.id}`} aria-label={`Open ${p.name}`}>
                            Open
                          </Link>
                        </Button>
                      </CardContent>
                    </Card>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <Card className="order-1 md:order-2">
          <CardHeader>
            <CardTitle>New {lower(label)}</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={onSubmit} className="space-y-3" noValidate>
              <div className="space-y-1">
                <Label htmlFor="provider-name">Name</Label>
                <Input
                  id="provider-name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  aria-invalid={nameError ? true : undefined}
                  className="min-h-11"
                />
                {nameError && (
                  <p role="alert" className="text-sm text-destructive">
                    {nameError}
                  </p>
                )}
              </div>
              <div className="space-y-1">
                <Label htmlFor="provider-description">Description</Label>
                <Textarea
                  id="provider-description"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  className="min-h-11"
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="provider-image">Image URL (optional)</Label>
                <Input
                  id="provider-image"
                  value={imageUrl}
                  onChange={(e) => setImageUrl(e.target.value)}
                  className="min-h-11"
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="provider-buffer">Buffer (minutes)</Label>
                <Input
                  id="provider-buffer"
                  type="number"
                  min={0}
                  value={buffer}
                  onChange={(e) => setBuffer(e.target.value)}
                  className="min-h-11"
                />
              </div>
              <Button type="submit" disabled={busy} className="min-h-11 min-w-11">
                Add {lower(label)}
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
