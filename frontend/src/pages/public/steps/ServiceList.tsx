import type { PublicService } from "../../../api/publicApi";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DescriptionDisclosure } from "@/components/DescriptionDisclosure";
import { bookingTypeLabel } from "../../../lib/format";
import { priceSummary } from "../lib/pricing";

interface CardProps {
  service: PublicService;
  currency?: string | null;
  onSelect?: (service: PublicService) => void;
}

export function ServiceCard({ service, currency, onSelect }: CardProps) {
  const summary = priceSummary(service.duration_prices ?? [], currency);
  const info = (
    <>
      {service.image_url && (
        <img src={service.image_url} alt={service.name} className="size-16 shrink-0 rounded-md object-cover" />
      )}
      <span className="min-w-0 space-y-1">
        <span className="block font-semibold">{service.name}</span>
        <span className="flex flex-wrap items-center gap-2">
          <Badge variant="secondary" className="h-auto whitespace-normal">
            {bookingTypeLabel(service.booking_type ?? "free")}
          </Badge>
          {summary && (
            <Badge variant="outline" className="h-auto whitespace-normal">
              {summary.kind === "chip"
                ? `${summary.durationMinutes} min · ${summary.price}`
                : summary.kind === "from"
                  ? `From ${summary.price}`
                  : "Price on request"}
            </Badge>
          )}
        </span>
      </span>
    </>
  );

  return (
    <Card className="p-0 transition-colors hover:bg-accent/50">
      <div className="flex items-start gap-3 p-4">
        {onSelect ? (
          <button
            type="button"
            aria-label={service.name}
            onClick={() => onSelect(service)}
            className="flex min-h-11 min-w-0 flex-1 items-start gap-3 rounded-md text-left outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
          >
            {info}
          </button>
        ) : (
          <div className="flex min-w-0 flex-1 items-start gap-3">{info}</div>
        )}
        {onSelect && (
          <Button
            type="button"
            className="min-h-11 min-w-11 shrink-0"
            aria-label={`Select ${service.name}`}
            onClick={() => onSelect(service)}
          >
            Select
          </Button>
        )}
      </div>
      <DescriptionDisclosure text={service.description} className="px-2 pb-2" />
    </Card>
  );
}

interface Props {
  services: PublicService[];
  currency?: string | null;
  onSelect: (service: PublicService) => void;
}

export function ServiceList({ services, currency, onSelect }: Props) {
  return (
    <ul className="grid w-full grid-cols-1 gap-3 sm:grid-cols-2">
      {services.map((s) => (
        <li key={s.id}>
          <ServiceCard service={s} currency={currency} onSelect={onSelect} />
        </li>
      ))}
    </ul>
  );
}

