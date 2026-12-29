import type { BookingResponse } from "../../api/publicApi";
import { renderConfirmation } from "../../lib/confirmation";

interface Props {
  booking: BookingResponse;
}

export function Confirmation({ booking }: Props) {
  const v = renderConfirmation(booking);
  return (
    <main className="mx-auto w-full max-w-screen-sm overflow-x-hidden p-4">
      <h1 className="text-2xl font-bold">
        {v.status === "confirmed" ? "Booking confirmed" : "Booking received"}
      </h1>
      <dl className="mt-4 space-y-2">
        <div>
          <dt className="text-sm text-gray-600">Service</dt>
          <dd>{v.serviceName}</dd>
        </div>
        <div>
          <dt className="text-sm text-gray-600">Date</dt>
          <dd>{v.date}</dd>
        </div>
        <div>
          <dt className="text-sm text-gray-600">Time</dt>
          <dd>
            {v.time} ({v.timezone})
          </dd>
        </div>
        <div>
          <dt className="text-sm text-gray-600">Duration</dt>
          <dd>{v.durationLabel}</dd>
        </div>
        <div>
          <dt className="text-sm text-gray-600">Status</dt>
          <dd>{v.status}</dd>
        </div>
        {v.meetingLink && (
          <div>
            <dt className="text-sm text-gray-600">Meeting link</dt>
            <dd>
              <a
                href={v.meetingLink}
                className="inline-flex min-h-[44px] min-w-[44px] items-center break-all text-blue-700 underline"
              >
                {v.meetingLink}
              </a>
            </dd>
          </div>
        )}
        {v.location && (
          <div>
            <dt className="text-sm text-gray-600">Location</dt>
            <dd>{v.location}</dd>
          </div>
        )}
      </dl>
    </main>
  );
}
