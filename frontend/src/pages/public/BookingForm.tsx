import { useState, type FormEvent } from "react";
import { ConflictError, RateLimitError, ValidationError } from "../../api/client";
import {
  createBooking,
  type BookingResponse,
  type PublicProvider,
  type PublicService,
  type PublicTenant,
} from "../../api/publicApi";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { formatSlotTime } from "../../lib/format";
import { validateBookingForm, type BookingFormErrors } from "../../lib/validation";

export interface SelectedSlot {
  provider: PublicProvider;
  service: PublicService;
  tenant: PublicTenant;
  duration: number;
  /** Slot start as returned by the API (ISO with offset). */
  startIso: string;
}

interface Props {
  slug: string;
  selection: SelectedSlot;
  /** Called with the 201 body. */
  onBooked: (booking: BookingResponse) => void;
  /** Called on 409 so the parent can return to slot selection and refetch. */
  onConflict: () => void;
  onBack?: () => void;
}

const BACKEND_FIELD: Record<string, keyof BookingFormErrors> = {
  customer_name: "name",
  customer_email: "email",
  customer_phone: "phone",
};

export function BookingForm({ slug, selection, onBooked, onConflict, onBack }: Props) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [errors, setErrors] = useState<BookingFormErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (submitting) return;
    setFormError(null);
    const found = validateBookingForm({ name, email, phone });
    setErrors(found);
    if (Object.keys(found).length > 0) return;

    setSubmitting(true);
    try {
      const booking = await createBooking(slug, {
        provider_id: selection.provider.id,
        service_id: selection.service.id,
        start_datetime: selection.startIso,
        duration: selection.duration,
        customer_name: name.trim(),
        customer_email: email.trim(),
        customer_phone: phone.trim(),
      });
      onBooked(booking);
    } catch (err) {
      if (err instanceof ConflictError) {
        onConflict();
      } else if (err instanceof ValidationError) {
        const mapped: BookingFormErrors = {};
        for (const [k, msg] of Object.entries(err.fieldErrors)) {
          const field = BACKEND_FIELD[k];
          if (field) mapped[field] = msg;
        }
        if (Object.keys(mapped).length > 0) setErrors(mapped);
        else setFormError("Please check your details and try again.");
      } else if (err instanceof RateLimitError) {
        setFormError("Too many requests. Please wait a moment and try again.");
      } else {
        setFormError("Something went wrong. Please try again.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  const tz = selection.tenant.timezone;
  const fields = [
    { id: "bf-name", label: "Name", key: "name", type: "text", autoComplete: "name", value: name, set: setName },
    { id: "bf-email", label: "Email", key: "email", type: "email", autoComplete: "email", value: email, set: setEmail },
    { id: "bf-phone", label: "Phone", key: "phone", type: "tel", autoComplete: "tel", value: phone, set: setPhone },
  ] as const;
  return (
    <main className="mx-auto w-full max-w-screen-sm overflow-x-hidden p-4">
      {onBack && (
        <Button type="button" variant="ghost" className="mb-3 min-h-11 min-w-11 px-2" onClick={onBack}>
          ← Back
        </Button>
      )}
      <h1 className="text-2xl font-bold">{selection.service.name}</h1>
      <p className="mt-1 text-muted-foreground">with {selection.provider.name}</p>
      <p className="mt-1 text-muted-foreground">
        {formatSlotTime(selection.startIso, tz)} ({tz}), {selection.duration} min
      </p>

      <form className="mt-4 space-y-4" onSubmit={handleSubmit} noValidate>
        {fields.map((f) => {
          const err = errors[f.key];
          return (
            <div key={f.id} className="space-y-2">
              <Label htmlFor={f.id}>{f.label}</Label>
              <Input
                id={f.id}
                type={f.type}
                className="min-h-11"
                value={f.value}
                autoComplete={f.autoComplete}
                aria-invalid={!!err}
                aria-describedby={err ? `${f.id}-err` : undefined}
                onChange={(e) => f.set(e.target.value)}
              />
              {err && (
                <p id={`${f.id}-err`} role="alert" className="text-sm text-destructive">
                  {err}
                </p>
              )}
            </div>
          );
        })}
        {formError && (
          <p role="alert" className="text-sm text-destructive">
            {formError}
          </p>
        )}
        <Button type="submit" disabled={submitting} className="min-h-11 min-w-11 w-full">
          {submitting ? "Booking…" : "Book"}
        </Button>
      </form>
    </main>
  );
}
