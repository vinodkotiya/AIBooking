import { Button } from "@/components/ui/button";
import type { CalendarLinks } from "@/api/manageApi";

interface CalendarButtonsProps {
  links: CalendarLinks;
  /** Direct .ics download URL (e.g. icsDownloadUrl(token)); falls back to links.ics. */
  icsHref?: string;
}

export function CalendarButtons({ links, icsHref }: CalendarButtonsProps) {
  return (
    <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap" data-testid="calendar-buttons">
      <Button asChild variant="outline" className="min-h-11">
        <a href={links.google} target="_blank" rel="noopener noreferrer">
          Google Calendar
        </a>
      </Button>
      <Button asChild variant="outline" className="min-h-11">
        <a href={links.outlook} target="_blank" rel="noopener noreferrer">
          Outlook
        </a>
      </Button>
      <Button asChild variant="outline" className="min-h-11">
        <a href={icsHref ?? links.ics} download rel="noopener noreferrer">
          Apple / ICS
        </a>
      </Button>
    </div>
  );
}

export default CalendarButtons;
