import { useState } from "react";
import { Link } from "react-router-dom";
import type { BookingResponse } from "../../../api/publicApi";
import { icsDownloadUrl, type CalendarLinks } from "@/api/manageApi";
import { CalendarButtons } from "@/components/CalendarButtons";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { renderConfirmation } from "../../../lib/confirmation";
import { formatPrice, PAY_LATER_NOTE } from "../../../lib/format";

interface Props {
  booking: BookingResponse;
  bookingType?: "free" | "prepay";
  logoUrl?: string | null;
  businessName?: string;
  manageToken?: string | null;
  calendarLinks?: CalendarLinks | null;
  customerEmail?: string | null;
  onBookAnother?: () => void;
}

export function Confirmation({
  booking,
  bookingType,
  logoUrl,
  businessName,
  manageToken,
  calendarLinks,
  customerEmail,
  onBookAnother,
}: Props) {
  const [logoFailed, setLogoFailed] = useState(false);
  const v = renderConfirmation(booking);
  const payLater = bookingType === "free" && booking.price !== null && Number(booking.price) > 0;
  const rows: [string, string][] = [
    ["Provider", booking.provider_name],
    ["Service", v.serviceName],
    ["Duration", v.durationLabel],
    ["Price", formatPrice(booking.price, booking.currency) + (payLater ? ` · ${PAY_LATER_NOTE}` : "")],
    ["Currency", booking.currency],
    ["Start", `${v.date}, ${v.time} (${v.timezone})`],
  ];
  return (
    <Card className="w-full">
      <CardHeader>
        {logoUrl && !logoFailed && (
          <img
            src={logoUrl}
            alt={businessName ?? ""}
            className="max-h-8 w-auto self-start object-contain"
            onError={() => setLogoFailed(true)}
          />
        )}
        <CardTitle className="text-2xl font-bold">
          <h1>{v.status === "confirmed" ? "Booking confirmed" : "Booking received"}</h1>
        </CardTitle>
      </CardHeader>
      <CardContent>
        <dl className="space-y-3">
          {rows.map(([k, val]) => (
            <div key={k}>
              <dt className="text-sm text-muted-foreground">{k}</dt>
              <dd>{val}</dd>
            </div>
          ))}
          {v.meetingLink && (
            <div>
              <dt className="text-sm text-muted-foreground">Meeting link</dt>
              <dd>
                <a
                  href={v.meetingLink}
                  className="inline-flex min-h-11 items-center break-all text-primary underline"
                >
                  {v.meetingLink}
                </a>
              </dd>
            </div>
          )}
          {v.location && (
            <div>
              <dt className="text-sm text-muted-foreground">Location</dt>
              <dd>{v.location}</dd>
            </div>
          )}
        </dl>
        {booking.pay_later_url && (
          <Button asChild variant="outline" className="mt-4 min-h-11">
            <a href={booking.pay_later_url} target="_blank" rel="noopener noreferrer">
              Pay online now (optional)
            </a>
          </Button>
        )}
        {customerEmail && (
          <p className="mt-4 text-sm text-muted-foreground">
            A confirmation email has been sent to {customerEmail}
          </p>
        )}
        {calendarLinks && manageToken && (
          <div className="mt-4 space-y-3">
            <CalendarButtons links={calendarLinks} icsHref={icsDownloadUrl(manageToken)} />
          </div>
        )}
        {manageToken && (
          <Button asChild variant="outline" className="mt-3 min-h-11">
            <Link to={`/manage/${manageToken}`}>Cancel or reschedule</Link>
          </Button>
        )}
        {onBookAnother && (
          <div className="mt-4">
            <Button type="button" className="min-h-11" onClick={onBookAnother}>
              Book another appointment
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
