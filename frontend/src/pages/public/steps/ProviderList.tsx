import { Clock, Users } from "lucide-react";
import { bookingCountLabel } from "../lib/bookingCount";
import type { PublicProvider } from "../../../api/publicApi";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DescriptionDisclosure } from "@/components/DescriptionDisclosure";
import { initials } from "../lib/dates";
import { formatAvailability } from "../lib/availability";

interface Props {
  providers: PublicProvider[];
  onSelect: (provider: PublicProvider) => void;
  timezone?: string;
}

export function ProviderList({ providers, onSelect, timezone }: Props) {
  return (
    <div className="w-full">
      {timezone && <p className="mb-2 text-xs text-muted-foreground">Times in {timezone}</p>}
      <ul className="grid w-full grid-cols-1 gap-3 sm:grid-cols-2">
        {providers.map((p) => (
          <li key={p.id}>
            <Card className="gap-1 p-3 transition-colors hover:bg-accent/50">
              <div className="flex items-start gap-3">
                <button
                  type="button"
                  aria-label={p.name}
                  onClick={() => onSelect(p)}
                  className="flex min-h-11 min-w-0 flex-1 items-start gap-3 rounded-md text-left outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
                >
                  <Avatar className="size-10 shrink-0">
                    {p.image_url && <AvatarImage src={p.image_url} alt="" />}
                    <AvatarFallback aria-hidden="true" className="font-semibold text-muted-foreground">
                      {initials(p.name)}
                    </AvatarFallback>
                  </Avatar>
                  <span className="min-w-0">
                    <span className="block font-semibold">{p.name}</span>
                    {formatAvailability(p.availability ?? []).map((line) => (
                      <span
                        key={line}
                        className="flex items-center gap-1 text-xs text-muted-foreground"
                      >
                        <Clock className="size-3 shrink-0" aria-hidden="true" />
                        {line}
                      </span>
                    ))}
                    {bookingCountLabel(p.booking_count) && (
                      <span className="flex items-center gap-1 text-xs text-muted-foreground">
                        <Users className="size-3 shrink-0" aria-hidden="true" />
                        {bookingCountLabel(p.booking_count)}
                      </span>
                    )}
                  </span>
                </button>
                <Button
                  type="button"
                  size="sm"
                  className="min-h-11 min-w-11 shrink-0"
                  aria-label={`Select ${p.name}`}
                  onClick={() => onSelect(p)}
                >
                  Select
                </Button>
              </div>
              <DescriptionDisclosure text={p.description} />
            </Card>
          </li>
        ))}
      </ul>
    </div>
  );
}
