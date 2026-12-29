import { useState, type FormEvent } from "react";
import { ConflictError, RateLimitError, ValidationError } from "../../api/client";
import { createBooking, type BookingResponse } from "../../api/publicApi";
import { formatSlotTime } from "../../lib/format";
import { validateBookingForm, type BookingFormErrors } from "../../lib/validation";
import type { SelectedSlot } from "./ServiceDetail";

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

  const input = "min-h-[44px] w-full rounded border border-gray-300 px-3";
  const tz = selection.tenant.timezone;
  return (
    <main className="mx-auto w-full max-w-screen-sm overflow-x-hidden p-4">
      {onBack && (
        <button type="button" className="mb-3 min-h-[44px] min-w-[44px] px-2 text-blue-700" onClick={onBack}>
          ← Back
        </button>
      )}
      <h1 className="text-2xl font-bold">{selection.service.name}</h1>
      <p className="mt-1 text-gray-700">
        {formatSlotTime(selection.startIso, tz)} ({tz}), {selection.duration} min
      </p>

      <form className="mt-4 space-y-4" onSubmit={handleSubmit} noValidate>
        <div>
          <label htmlFor="bf-name" className="mb-1 block font-medium">Name</label>
          <input
            id="bf-name"
            className={input}
            value={name}
            autoComplete="name"
            aria-invalid={!!errors.name}
            aria-describedby={errors.name ? "bf-name-err" : undefined}
            onChange={(e) => setName(e.target.value)}
          />
          {errors.name && <p id="bf-name-err" role="alert" className="text-sm text-red-700">{errors.name}</p>}
        </div>
        <div>
          <label htmlFor="bf-email" className="mb-1 block font-medium">Email</label>
          <input
            id="bf-email"
            type="email"
            className={input}
            value={email}
            autoComplete="email"
            aria-invalid={!!errors.email}
            aria-describedby={errors.email ? "bf-email-err" : undefined}
            onChange={(e) => setEmail(e.target.value)}
          />
          {errors.email && <p id="bf-email-err" role="alert" className="text-sm text-red-700">{errors.email}</p>}
        </div>
        <div>
          <label htmlFor="bf-phone" className="mb-1 block font-medium">Phone</label>
          <input
            id="bf-phone"
            type="tel"
            className={input}
            value={phone}
            autoComplete="tel"
            aria-invalid={!!errors.phone}
            aria-describedby={errors.phone ? "bf-phone-err" : undefined}
            onChange={(e) => setPhone(e.target.value)}
          />
          {errors.phone && <p id="bf-phone-err" role="alert" className="text-sm text-red-700">{errors.phone}</p>}
        </div>
        {formError && <p role="alert" className="text-red-700">{formError}</p>}
        <button
          type="submit"
          disabled={submitting}
          className="min-h-[44px] min-w-[44px] w-full rounded bg-blue-600 px-4 text-white disabled:opacity-60"
        >
          {submitting ? "Booking…" : "Book"}
        </button>
      </form>
    </main>
  );
}
