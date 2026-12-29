import { useState } from "react";
import type { BookingResponse } from "../../api/publicApi";
import { BookingForm } from "./BookingForm";
import { Confirmation } from "./Confirmation";
import { redirectToPaymentIfNeeded } from "./paymentRedirect";
import { ServiceDetail, type SelectedSlot } from "./ServiceDetail";
import { ServiceList } from "./ServiceList";

export const CONFLICT_MESSAGE = "That time was just taken. Please choose another time.";

type Step =
  | { kind: "list" }
  | { kind: "detail"; serviceId: string; notice: string | null; attempt: number }
  | { kind: "form"; selection: SelectedSlot }
  | { kind: "done"; booking: BookingResponse };

export function PublicBookingFlow({ slug }: { slug: string }) {
  const [step, setStep] = useState<Step>({ kind: "list" });

  switch (step.kind) {
    case "list":
      return (
        <ServiceList
          slug={slug}
          onSelectService={(service) =>
            setStep({ kind: "detail", serviceId: service.id, notice: null, attempt: 0 })
          }
        />
      );
    case "detail":
      return (
        <ServiceDetail
          // Changing the key remounts the picker, which refetches slots.
          key={`${step.serviceId}:${step.attempt}`}
          slug={slug}
          serviceId={step.serviceId}
          notice={step.notice}
          onBack={() => setStep({ kind: "list" })}
          onSelectSlot={(selection) => setStep({ kind: "form", selection })}
        />
      );
    case "form": {
      const { selection } = step;
      return (
        <BookingForm
          slug={slug}
          selection={selection}
          onBack={() =>
            setStep({ kind: "detail", serviceId: selection.service.id, notice: null, attempt: 0 })
          }
          onConflict={() =>
            setStep((prev) => ({
              kind: "detail",
              serviceId: selection.service.id,
              notice: CONFLICT_MESSAGE,
              attempt: prev.kind === "detail" ? prev.attempt + 1 : 1,
            }))
          }
          onBooked={(booking) => {
            if (!redirectToPaymentIfNeeded(booking)) setStep({ kind: "done", booking });
          }}
        />
      );
    }
    case "done":
      return <Confirmation booking={step.booking} />;
  }
}
