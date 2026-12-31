import type { PublicProvider } from "../../../api/publicApi";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { initials } from "../lib/dates";

/** Provider photo (or initials fallback, also on image load error) beside the name. */
export function ProviderHeader({ provider }: { provider: PublicProvider }) {
  return (
    <div className="mb-4 flex items-center gap-3" data-testid="provider-header">
      <Avatar className="size-12">
        {provider.image_url && <AvatarImage src={provider.image_url} alt={provider.name} />}
        <AvatarFallback
          aria-hidden="true"
          data-testid="provider-initials"
          className="font-semibold text-muted-foreground"
        >
          {initials(provider.name)}
        </AvatarFallback>
      </Avatar>
      <span className="font-medium">{provider.name}</span>
    </div>
  );
}
