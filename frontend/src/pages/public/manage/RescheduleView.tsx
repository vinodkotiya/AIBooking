import { useMemo } from "react";
import { Button } from "@/components/ui/button";
import { ErrorAlert } from "@/components/ErrorAlert";
import { getManageDates, getManageSlots, type ManageDetails } from "@/api/manageApi";
import { SlotPicker, type SlotFetchers } from "../steps/SlotPicker";
import { formatWhen } from "./formatWhen";

interface Props {
  token: string;
  details: ManageDetails;
  /** Chosen new start (UTC ISO from the slot list), or null while picking. */
  chosen: string | null;
  busy: boolean;
  notice: string | null;
  /** Changing the key remounts the picker so slots reload. */
  reloadKey: number;
  onChoose: (startIso: string) => void;
  onBackToPicker: () => void;
  onConfirm: () => void;
  onCancel: () => void;
}

export function RescheduleView({
  token,
  details,
  chosen,
  busy,
  notice,
  reloadKey,
  onChoose,
  onBackToPicker,
  onConfirm,
  onCancel,
}: Props) {
  const fetchers = useMemo<SlotFetchers>(
    () => ({
      dates: (from, days, signal) => getManageDates(token, from, days, signal),
      slots: (date, signal) => getManageSlots(token, date, signal),
    }),
    [token],
  );
  const tz = details.timezone;

  if (chosen) {
    return (
      <div>
        <h2 className="text-lg font-semibold">Confirm new time</h2>
        <dl className="mt-3 grid gap-2 text-sm">
          <div>
            <dt className="text-muted-foreground">Current time</dt>
            <dd className="line-through">{formatWhen(details.start_datetime, tz, details.timezone_abbr)}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">New time</dt>
            <dd className="font-medium">{formatWhen(chosen, tz, details.timezone_abbr)}</dd>
          </div>
        </dl>
        {notice && <ErrorAlert className="mt-3" message={notice} />}
        <div className="mt-4 flex flex-col gap-2 sm:flex-row">
          <Button type="button" className="min-h-11" disabled={busy} onClick={onConfirm}>
            {busy ? "Rescheduling…" : "Confirm reschedule"}
          </Button>
          <Button type="button" variant="outline" className="min-h-11" disabled={busy} onClick={onBackToPicker}>
            Choose another time
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div>
      <h2 className="text-lg font-semibold">Choose a new time</h2>
      <p className="mt-1 text-sm text-muted-foreground">
        Current time: {formatWhen(details.start_datetime, tz, details.timezone_abbr)}
      </p>
      {notice && <ErrorAlert className="mt-3" message={notice} />}
      <SlotPicker
        key={reloadKey}
        fetchers={fetchers}
        timezone={tz}
        slug={details.tenant.slug}
        serviceId=""
        duration={details.duration_minutes}
        onSelect={(iso) => onChoose(iso)}
      />
      <Button type="button" variant="ghost" className="mt-4 min-h-11" onClick={onCancel}>
        Back
      </Button>
    </div>
  );
}

export default RescheduleView;
