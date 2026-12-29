import type { PublicService } from "../api/publicApi";
import { formatPrice } from "../lib/format";
import { ImageWithFallback } from "./ImageWithFallback";

interface Props {
  service: PublicService;
  onSelect?: (service: PublicService) => void;
}

export function ServiceCard({ service, onSelect }: Props) {
  return (
    <article className="flex w-full flex-col overflow-hidden rounded-lg border border-gray-200 bg-white shadow-sm">
      <ImageWithFallback src={service.image_url} alt={service.name} className="h-40 w-full object-cover" />
      <div className="flex flex-1 flex-col gap-2 p-4">
        <h2 className="text-lg font-semibold">{service.name}</h2>
        <p className="text-sm text-gray-600">{service.description}</p>
        <p className="text-sm">{service.durations.map((d) => `${d} min`).join(", ")}</p>
        <p className="font-medium">{formatPrice(service.price)}</p>
        <button
          type="button"
          className="mt-auto min-h-[44px] min-w-[44px] rounded bg-blue-600 px-4 text-white"
          onClick={() => onSelect?.(service)}
        >
          View times
        </button>
      </div>
    </article>
  );
}
