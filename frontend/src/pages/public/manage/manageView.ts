import type { ManageDetails, ManageReason } from "@/api/manageApi";

export type ManageAction = "cancel" | "reschedule" | "ics";

export interface ManageViewModel {
  showCalendar: boolean;
  showReschedule: boolean;
  showCancel: boolean;
  /** Set only while neither change is possible. */
  reasonText: string | null;
  contactLine: string | null;
}

export function reasonText(reason: ManageReason | null, cutoffHours: number): string | null {
  switch (reason) {
    case "cancelled":
      return "This booking was cancelled.";
    case "past":
      return "This booking has already started or passed.";
    case "cutoff":
      return `Online changes close ${cutoffHours} hours before the start.`;
    case "unavailable":
      return "This booking can't be rescheduled online.";
    default:
      return null;
  }
}

export function contactLine(tenant: {
  name: string;
  business_phone: string | null;
  business_email: string | null;
}): string | null {
  const parts = [tenant.business_phone, tenant.business_email].filter(
    (v): v is string => typeof v === "string" && v.trim() !== "",
  );
  if (parts.length === 0) return null;
  return `Contact ${tenant.name} at ${parts.join(" / ")}`;
}

export function viewModel(details: ManageDetails): ManageViewModel {
  const none = !details.can_cancel && !details.can_reschedule;
  return {
    showCalendar: details.status !== "cancelled" && !!details.calendar_links,
    showReschedule: details.can_reschedule,
    showCancel: details.can_cancel,
    reasonText: none ? reasonText(details.reason, details.cutoff_hours) : null,
    contactLine: none ? contactLine(details.tenant) : null,
  };
}

/** Which view a `?action=` query value should open once details are loaded. */
export function actionOpens(
  action: string | null | undefined,
  details: ManageDetails,
): ManageAction | null {
  if (action === "cancel") return details.can_cancel ? "cancel" : null;
  if (action === "reschedule") return details.can_reschedule ? "reschedule" : null;
  if (action === "ics") return "ics";
  return null;
}
