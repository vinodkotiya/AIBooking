import { useState, type FormEvent } from "react";
import { RateLimitError } from "../../api/client";
import { requestManageLinks } from "../../api/manageApi";
import { ErrorAlert } from "@/components/ErrorAlert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

interface Props {
  slug: string;
}

export default function LookupBox({ slug }: Props) {
  const [email, setEmail] = useState("");
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (pending) return;
    const value = email.trim();
    setSentTo(null);
    setError(null);
    if (!EMAIL_RE.test(value)) {
      setFieldError("Enter a valid email address.");
      return;
    }
    setFieldError(null);
    setPending(true);
    try {
      await requestManageLinks(slug, value);
      setSentTo(value);
    } catch (err) {
      setError(
        err instanceof RateLimitError
          ? "Too many requests. Please wait a few minutes and try again."
          : "Something went wrong. Please try again.",
      );
    } finally {
      setPending(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Already have a booking?</CardTitle>
        <p className="text-sm text-muted-foreground">
          Enter your email to view, cancel or reschedule.
        </p>
      </CardHeader>
      <CardContent>
        <form onSubmit={onSubmit} noValidate className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="lookup-email">Email</Label>
            <Input
              id="lookup-email"
              type="email"
              autoComplete="email"
              className="min-h-11"
              value={email}
              onChange={(ev) => setEmail(ev.target.value)}
              aria-invalid={fieldError ? true : undefined}
              aria-describedby={fieldError ? "lookup-email-error" : undefined}
            />
            {fieldError && (
              <p id="lookup-email-error" className="text-sm text-destructive">
                {fieldError}
              </p>
            )}
          </div>
          <Button type="submit" className="min-h-11 w-full sm:w-auto" disabled={pending}>
            View booking
          </Button>
        </form>
        {sentTo && (
          <p role="status" className="mt-3 text-sm">
            If you have upcoming bookings, we've emailed the links to {sentTo}.
          </p>
        )}
        {error && <ErrorAlert message={error} className="mt-3" />}
      </CardContent>
    </Card>
  );
}
