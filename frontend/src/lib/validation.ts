export interface BookingFormInput {
  name: string;
  email: string;
  phone: string;
}

export type BookingFormErrors = Partial<Record<keyof BookingFormInput, string>>;

const EMAIL_RE = /^[^\s@]+@[^\s@.]+(\.[^\s@.]+)+$/;

/** Returns a map of field errors; an empty object means the form is valid. */
export function validateBookingForm(input: BookingFormInput): BookingFormErrors {
  const errors: BookingFormErrors = {};
  if (input.name.trim() === "") errors.name = "Name is required";
  if (!EMAIL_RE.test(input.email.trim())) errors.email = "Enter a valid email address";
  if (input.phone.trim() === "") errors.phone = "Phone is required";
  return errors;
}
